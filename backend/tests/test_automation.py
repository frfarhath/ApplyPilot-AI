# \backend\tests\test_automation.py
from datetime import UTC, datetime, timedelta

from sqlalchemy import select

from app.core.database import SessionLocal
from app.models import Job, PipelineRun, PipelineStageRun
from app.services.automation import (
    begin_stage,
    finish_run,
    finish_stage,
    reap_stale,
    record_job_failure,
    start_run,
)


def test_scheduled_run_is_disabled_by_default():
    with SessionLocal() as db:
        result = start_run(db, "scheduled")
        assert result == {"status": "skipped", "reason": "disabled"}


def test_manual_run_lock_and_stage_history():
    with SessionLocal() as db:
        started = start_run(db, "manual")
        assert started["status"] == "started"

        second = start_run(db, "manual")
        assert second["status"] == "skipped"
        assert second["reason"] == "already_running"
        assert second["run_id"] == started["run_id"]

        stage = begin_stage(db, "discover", started["run_id"])
        result = finish_stage(
            db,
            stage.id,
            {"sources_total": 2, "sources_failed": 1},
        )
        assert result["status"] == "partial"
        assert result["has_more"] is False

        finished = finish_run(db, started["run_id"])
        assert finished["status"] == "partial"


def test_stage_lock_prevents_duplicate_active_stage():
    from app.core.errors import AppError

    with SessionLocal() as db:
        started = start_run(db, "manual")
        stage = begin_stage(db, "process", started["run_id"])
        try:
            begin_stage(db, "process", started["run_id"])
            assert False, "Expected the database stage lock to reject a duplicate."
        except AppError as exc:
            assert exc.status_code == 409
        finish_stage(db, stage.id, {"examined": 0, "failed": 0})


def test_expired_run_and_stage_leases_are_reaped():
    with SessionLocal() as db:
        now = datetime.now(UTC)
        run = PipelineRun(
            trigger="manual",
            status="running",
            active_slot=1,
            started_at=now - timedelta(hours=2),
            lease_expires_at=now - timedelta(minutes=1),
        )
        db.add(run)
        db.flush()
        stage = PipelineStageRun(
            run_id=run.id,
            stage="process",
            trigger="manual",
            status="running",
            lock_key="process",
            started_at=now - timedelta(hours=1),
            lease_expires_at=now - timedelta(minutes=1),
        )
        db.add(stage)
        db.commit()

        result = reap_stale(db, now)
        assert result == {"stages_abandoned": 1, "runs_abandoned": 1}
        db.refresh(run)
        db.refresh(stage)
        assert run.status == "abandoned"
        assert run.active_slot is None
        assert stage.status == "abandoned"
        assert stage.lock_key is None


def test_job_failure_persists_backoff_and_attempt_count():
    with SessionLocal() as db:
        job = Job(
            source="test",
            title="Backend Engineer",
            company="Example",
            description="Build APIs with Python and FastAPI.",
            status="raw",
        )
        db.add(job)
        db.commit()
        job_id = job.id

        record_job_failure(db, job_id, "process", RuntimeError("test failure"))
        refreshed = db.scalar(select(Job).where(Job.id == job_id))
        assert refreshed.pipeline_stage == "process"
        assert refreshed.pipeline_attempts == 1
        assert refreshed.pipeline_error.startswith("RuntimeError:")
        assert refreshed.pipeline_retry_after is not None
        assert refreshed.pipeline_failed_at is None


def test_stale_employer_email_becomes_uncertain_and_requires_explicit_resolution():
    from app.models import Application, AppStatus, EmailStatus
    from app.services.employer_email import resolve_uncertain_email
    from app.services.notifications import reconcile_stale_sending

    with SessionLocal() as db:
        job = Job(
            source="test",
            title="Backend Engineer",
            company="Example",
            description="Build APIs with Python and FastAPI.",
            status="matched",
        )
        db.add(job)
        db.flush()
        app = Application(
            job_id=job.id,
            status=AppStatus.PREPARED,
            email_status=EmailStatus.SENDING,
            email_sending_started_at=datetime.now(UTC) - timedelta(hours=1),
            email_message_id="<test-message@example.com>",
        )
        db.add(app)
        db.commit()
        app_id = app.id

        assert reconcile_stale_sending(db) == 1
        app = db.get(Application, app_id)
        assert app.email_status == EmailStatus.UNCERTAIN
        assert app.email_message_id == "<test-message@example.com>"

        resolved = resolve_uncertain_email(db, app, "retry")
        assert resolved.email_status == EmailStatus.FAILED
        assert resolved.email_sending_started_at is None


def test_pipeline_lifecycle_api_routes(client):
    started_response = client.post(
        "/api/v1/pipeline/runs/start",
        json={"trigger": "manual"},
    )
    assert started_response.status_code == 200
    started = started_response.json()
    assert started["status"] == "started"

    status = client.get("/api/v1/pipeline/status").json()
    assert status["active_run"]["id"] == started["run_id"]
    assert status["enabled"] is False

    finished_response = client.post(
        f"/api/v1/pipeline/runs/{started['run_id']}/finish"
    )
    assert finished_response.status_code == 200
    assert finished_response.json()["status"] == "success"

    history = client.get("/api/v1/pipeline/runs").json()
    assert history["items"][0]["id"] == started["run_id"]


def test_scheduled_interval_is_backend_authoritative():
    from app.services.automation import update_settings

    with SessionLocal() as db:
        update_settings(db, enabled=True, interval_minutes=360)
        first = start_run(db, "scheduled")
        assert first["status"] == "started"
        finish_run(db, first["run_id"])

        second = start_run(db, "scheduled")
        assert second["status"] == "skipped"
        assert second["reason"] == "not_due"


def test_max_attempts_block_poison_job_without_blocking_later_jobs():
    from app.services.automation import _stage_retry_filter

    with SessionLocal() as db:
        poison = Job(
            source="test", title="Poison job", company="A",
            description="A job that always fails.", status="raw",
        )
        later = Job(
            source="test", title="Later job", company="B",
            description="A valid later job.", status="raw",
        )
        db.add_all([poison, later])
        db.commit()
        poison_id = poison.id

        for attempt in range(3):
            record_job_failure(
                db, poison_id, "process", RuntimeError(f"failure {attempt + 1}")
            )

        eligible = db.scalars(
            select(Job).where(Job.status == "raw", _stage_retry_filter("process"))
        ).all()
        assert [job.id for job in eligible] == [later.id]
        blocked = db.get(Job, poison_id)
        assert blocked.pipeline_attempts == 3
        assert blocked.pipeline_failed_at is not None


def test_stage_call_cap_finishes_partial_instead_of_looping_forever(monkeypatch):
    from app.core.config import get_settings

    settings = get_settings()
    monkeypatch.setattr(settings, "automation_max_stage_calls_per_run", 1)

    with SessionLocal() as db:
        run = start_run(db, "manual")
        stage = begin_stage(db, "process", run["run_id"])
        finished_stage = finish_stage(
            db,
            stage.id,
            {"examined": 1, "processed": 1, "failed": 0, "has_more": True},
        )
        assert finished_stage["status"] == "partial"
        assert finished_stage["has_more"] is False

        finished_run = finish_run(db, run["run_id"])
        assert finished_run["status"] == "partial"


def test_history_retention_prunes_only_old_finished_records(monkeypatch):
    from app.core.config import get_settings
    from app.services.automation import prune_history

    settings = get_settings()
    monkeypatch.setattr(settings, "automation_history_retention_days", 90)
    with SessionLocal() as db:
        old = datetime.now(UTC) - timedelta(days=100)
        run = PipelineRun(
            trigger="manual",
            status="success",
            active_slot=None,
            started_at=old,
            finished_at=old,
            lease_expires_at=old,
        )
        db.add(run)
        db.flush()
        db.add(
            PipelineStageRun(
                run_id=run.id,
                stage="process",
                trigger="manual",
                status="success",
                lock_key=None,
                started_at=old,
                finished_at=old,
                lease_expires_at=old,
            )
        )
        db.commit()

        result = prune_history(db)
        assert result["runs_pruned"] == 1
        assert result["stage_runs_pruned"] == 1
