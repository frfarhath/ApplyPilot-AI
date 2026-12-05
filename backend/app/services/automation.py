# \backend\app\services\automation.py
"""Database-backed pipeline run coordination, leases, retries and status."""
from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import and_, delete, func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.errors import AppError
from app.models import (
    Application,
    Job,
    PipelineRun,
    PipelineSettings,
    PipelineStageRun,
    ReviewStatus,
)

STAGES = ("discover", "process", "match", "prepare", "notify")


def utcnow() -> datetime:
    return datetime.now(UTC)


def _as_utc(value: datetime | None) -> datetime | None:
    if value is None:
        return None
    return value.replace(tzinfo=UTC) if value.tzinfo is None else value.astimezone(UTC)


def _settings(db: Session) -> PipelineSettings:
    row = db.get(PipelineSettings, 1)
    if row is None:
        cfg = get_settings()
        row = PipelineSettings(
            id=1,
            enabled=False,
            interval_minutes=cfg.automation_default_interval_minutes,
        )
        db.add(row)
        db.flush()
    return row


def reap_stale(db: Session, now: datetime | None = None) -> dict[str, int]:
    """Release expired run and stage locks; never re-run a stage implicitly."""
    now = now or utcnow()
    stages = db.scalars(
        select(PipelineStageRun).where(
            PipelineStageRun.status == "running",
            PipelineStageRun.lease_expires_at <= now,
        )
    ).all()
    for stage in stages:
        stage.status = "abandoned"
        stage.lock_key = None
        stage.finished_at = now
        stage.error = stage.error or "Stage lease expired; execution outcome is unknown."
    runs = db.scalars(
        select(PipelineRun).where(
            PipelineRun.status == "running",
            PipelineRun.lease_expires_at <= now,
        )
    ).all()
    for run in runs:
        run.status = "abandoned"
        run.active_slot = None
        run.finished_at = now
        run.error = run.error or "Pipeline run lease expired."
    db.flush()
    return {"stages_abandoned": len(stages), "runs_abandoned": len(runs)}


def prune_history(db: Session, now: datetime | None = None) -> dict[str, int]:
    """Remove completed run history and orphan standalone stage history past retention."""
    now = now or utcnow()
    cutoff = now - timedelta(days=get_settings().automation_history_retention_days)
    old_run_ids = select(PipelineRun.id).where(
        PipelineRun.status != "running",
        PipelineRun.finished_at.is_not(None),
        PipelineRun.finished_at < cutoff,
    )
    stage_result = db.execute(
        delete(PipelineStageRun).where(
            or_(
                PipelineStageRun.run_id.in_(old_run_ids),
                and_(
                    PipelineStageRun.run_id.is_(None),
                    PipelineStageRun.finished_at.is_not(None),
                    PipelineStageRun.finished_at < cutoff,
                ),
            )
        )
    )
    run_result = db.execute(delete(PipelineRun).where(PipelineRun.id.in_(old_run_ids)))
    return {
        "stage_runs_pruned": stage_result.rowcount or 0,
        "runs_pruned": run_result.rowcount or 0,
    }


def start_run(db: Session, trigger: str = "manual") -> dict[str, Any]:
    if trigger not in ("scheduled", "manual"):
        raise AppError(422, "trigger must be 'scheduled' or 'manual'.")
    now = utcnow()
    reap_stale(db, now)
    prune_history(db, now)
    settings = _settings(db)

    if trigger == "scheduled":
        if not settings.enabled:
            db.commit()
            return {"status": "skipped", "reason": "disabled"}
        last = db.scalar(
            select(PipelineRun.started_at)
            .where(PipelineRun.trigger == "scheduled")
            .order_by(PipelineRun.started_at.desc())
            .limit(1)
        )
        if last is not None:
            last = _as_utc(last)
            elapsed = now - last
            due_after = max(
                0,
                settings.interval_minutes - get_settings().automation_interval_slack_minutes,
            )
            if elapsed < timedelta(minutes=due_after):
                db.commit()
                return {
                    "status": "skipped",
                    "reason": "not_due",
                    "next_run_at": (last + timedelta(minutes=settings.interval_minutes)).isoformat(),
                }

    active = db.scalar(
        select(PipelineRun).where(PipelineRun.status == "running", PipelineRun.active_slot == 1)
    )
    if active is not None:
        db.commit()
        return {"status": "skipped", "reason": "already_running", "run_id": active.id}

    run = PipelineRun(
        trigger=trigger,
        status="running",
        active_slot=1,
        started_at=now,
        lease_expires_at=now + timedelta(minutes=get_settings().automation_run_lease_minutes),
    )
    db.add(run)
    try:
        db.flush()
        db.commit()
    except IntegrityError:
        db.rollback()
        active = db.scalar(
            select(PipelineRun).where(PipelineRun.status == "running", PipelineRun.active_slot == 1)
        )
        return {
            "status": "skipped",
            "reason": "already_running",
            "run_id": active.id if active else None,
        }
    return {"status": "started", "run_id": run.id, "trigger": trigger}


def begin_stage(
    db: Session, stage: str, run_id: int | None = None
) -> PipelineStageRun:
    if stage not in STAGES:
        raise AppError(422, "Unknown pipeline stage.")
    now = utcnow()
    reap_stale(db, now)

    run = db.get(PipelineRun, run_id) if run_id is not None else None
    if run_id is not None and (run is None or run.status != "running"):
        raise AppError(409, "Pipeline run is not active.")

    if run is not None:
        count = db.scalar(
            select(func.count(PipelineStageRun.id)).where(
                PipelineStageRun.run_id == run.id,
                PipelineStageRun.stage == stage,
            )
        ) or 0
        if count >= get_settings().automation_max_stage_calls_per_run:
            raise AppError(409, f"Maximum calls reached for stage '{stage}'.")

    stage_run = PipelineStageRun(
        run_id=run.id if run else None,
        stage=stage,
        trigger=run.trigger if run else "manual",
        status="running",
        lock_key=stage,
        started_at=now,
        lease_expires_at=now + timedelta(minutes=get_settings().automation_stage_lease_minutes),
    )
    db.add(stage_run)
    if run is not None:
        run.lease_expires_at = now + timedelta(minutes=get_settings().automation_run_lease_minutes)
    try:
        db.flush()
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise AppError(409, f"Pipeline stage '{stage}' is already running.") from exc
    return stage_run


def finish_stage(
    db: Session,
    stage_run_id: int,
    counters: dict[str, Any] | None = None,
    error: str | None = None,
) -> dict[str, Any]:
    stage_run = db.get(PipelineStageRun, stage_run_id)
    if stage_run is None:
        raise AppError(404, "Pipeline stage run not found.")
    if stage_run.status != "running":
        return {
            "stage_run_id": stage_run.id,
            "status": stage_run.status,
            "has_more": stage_run.has_more,
        }

    counters = dict(counters or {})
    stage_status = _derive_stage_status(stage_run.stage, counters, error)
    has_more = bool(counters.get("has_more", False))
    if has_more and stage_run.run_id is not None:
        calls = db.scalar(
            select(func.count(PipelineStageRun.id)).where(
                PipelineStageRun.run_id == stage_run.run_id,
                PipelineStageRun.stage == stage_run.stage,
            )
        ) or 0
        if calls >= get_settings().automation_max_stage_calls_per_run:
            has_more = False
            counters["has_more"] = False
            counters["deferred_due_to_call_cap"] = True
            if stage_status == "success":
                stage_status = "partial"
            error = error or (
                f"Stage call limit reached; remaining {stage_run.stage} work "
                "will continue in a later pipeline run."
            )
    stage_run.status = stage_status
    stage_run.lock_key = None
    stage_run.finished_at = utcnow()
    stage_run.counters = counters
    stage_run.error = error
    stage_run.has_more = has_more
    if stage_run.run_id:
        run = db.get(PipelineRun, stage_run.run_id)
        if run and run.status == "running":
            run.lease_expires_at = utcnow() + timedelta(
                minutes=get_settings().automation_run_lease_minutes
            )
    db.commit()
    return {
        "stage_run_id": stage_run.id,
        "status": stage_status,
        "has_more": stage_run.has_more,
    }


def _derive_stage_status(stage: str, counters: dict[str, Any], error: str | None) -> str:
    if error:
        return "failed"
    if stage == "discover":
        total = int(counters.get("sources_total", 0) or 0)
        failed = int(counters.get("sources_failed", 0) or 0)
        if total > 0 and failed >= total:
            return "failed"
        if failed > 0:
            return "partial"
        return "success"
    if stage == "notify":
        attempted = int(counters.get("notification_emails_sent", 0) or 0) + int(
            counters.get("notification_emails_failed", 0) or 0
        )
        failed = int(counters.get("notification_emails_failed", 0) or 0)
        # Notification delivery is a secondary channel; in-app records remain
        # available even when email delivery is unavailable.
        if failed > 0:
            return "partial"
        return "success"
    examined = int(counters.get("examined", 0) or 0)
    failed = int(counters.get("failed", 0) or 0)
    if examined > 0 and failed >= examined:
        return "failed"
    if failed > 0:
        return "partial"
    return "success"


def finish_run(db: Session, run_id: int) -> dict[str, Any]:
    run = db.get(PipelineRun, run_id)
    if run is None:
        raise AppError(404, "Pipeline run not found.")
    if run.status != "running":
        return {"run_id": run.id, "status": run.status, "summary": run.summary or {}}

    active_stages = db.scalar(
        select(func.count(PipelineStageRun.id)).where(
            PipelineStageRun.run_id == run.id,
            PipelineStageRun.status == "running",
        )
    ) or 0
    if active_stages:
        raise AppError(409, "Cannot finish while pipeline stages are still running.")

    stages = db.scalars(
        select(PipelineStageRun).where(PipelineStageRun.run_id == run.id)
        .order_by(PipelineStageRun.id)
    ).all()
    if any(s.status == "failed" for s in stages):
        status = "failed"
    elif any(s.status in ("partial", "abandoned") for s in stages):
        status = "partial"
    else:
        status = "success"

    summary: dict[str, Any] = {}
    for stage in stages:
        entry = summary.setdefault(stage.stage, {"calls": 0, "counters": []})
        entry["calls"] += 1
        entry["counters"].append(stage.counters or {})
    run.status = status
    run.active_slot = None
    run.finished_at = utcnow()
    run.summary = summary
    if status != "success":
        run.error = "One or more pipeline stages did not complete successfully."
    db.commit()
    return {"run_id": run.id, "status": status, "summary": summary}


def update_settings(
    db: Session, enabled: bool | None = None, interval_minutes: int | None = None
) -> dict[str, Any]:
    row = _settings(db)
    if enabled is not None:
        row.enabled = enabled
    if interval_minutes is not None:
        if not 15 <= interval_minutes <= 10080:
            raise AppError(422, "interval_minutes must be between 15 and 10080.")
        row.interval_minutes = interval_minutes
    row.updated_at = utcnow()
    db.commit()
    return {"enabled": row.enabled, "interval_minutes": row.interval_minutes}


def get_status(db: Session) -> dict[str, Any]:
    now = utcnow()
    reap_stale(db, now)
    prune_history(db, now)
    settings = _settings(db)
    active = db.scalar(
        select(PipelineRun).where(PipelineRun.status == "running", PipelineRun.active_slot == 1)
    )
    last_run = db.scalar(
        select(PipelineRun).order_by(PipelineRun.started_at.desc()).limit(1)
    )
    last_success = db.scalar(
        select(PipelineRun)
        .where(PipelineRun.status == "success")
        .order_by(PipelineRun.finished_at.desc())
        .limit(1)
    )
    next_run = None
    overdue = False
    if settings.enabled:
        if last_run and last_run.trigger == "scheduled":
            next_run = _as_utc(last_run.started_at) + timedelta(minutes=settings.interval_minutes)
        elif last_run:
            scheduled = db.scalar(
                select(PipelineRun.started_at)
                .where(PipelineRun.trigger == "scheduled")
                .order_by(PipelineRun.started_at.desc()).limit(1)
            )
            next_run = (_as_utc(scheduled) + timedelta(minutes=settings.interval_minutes)) if scheduled else now
        else:
            next_run = now
        overdue = active is None and now > next_run + timedelta(hours=1)

    pending_approvals = db.scalar(
        select(func.count(Application.id)).where(
            Application.review_status == ReviewStatus.DRAFT
        )
    ) or 0
    failed_jobs = db.scalar(
        select(func.count(Job.id)).where(Job.pipeline_failed_at.is_not(None))
    ) or 0
    failed_tasks = db.scalars(
        select(Job)
        .where(Job.pipeline_failed_at.is_not(None))
        .order_by(Job.pipeline_failed_at.desc())
        .limit(25)
    ).all()

    db.commit()
    return {
        "enabled": settings.enabled,
        "interval_minutes": settings.interval_minutes,
        "active_run": _run_summary(active) if active else None,
        "last_run": _run_summary(last_run) if last_run else None,
        "last_successful_run": _run_summary(last_success) if last_success else None,
        "next_run_at": next_run.isoformat() if next_run else None,
        "overdue": overdue,
        "pending_approvals": pending_approvals,
        "failed_jobs": failed_jobs,
        "failed_tasks": [
            {
                "job_id": job.id,
                "title": job.title,
                "company": job.company,
                "stage": job.pipeline_stage,
                "attempts": job.pipeline_attempts,
                "error": job.pipeline_error,
                "failed_at": job.pipeline_failed_at.isoformat() if job.pipeline_failed_at else None,
            }
            for job in failed_tasks
        ],
    }


def _run_summary(run: PipelineRun) -> dict[str, Any]:
    return {
        "id": run.id,
        "trigger": run.trigger,
        "status": run.status,
        "started_at": _as_utc(run.started_at).isoformat() if run.started_at else None,
        "finished_at": _as_utc(run.finished_at).isoformat() if run.finished_at else None,
        "error": run.error,
        "summary": run.summary or {},
    }


def list_runs(db: Session, limit: int = 25) -> list[dict[str, Any]]:
    runs = db.scalars(
        select(PipelineRun).order_by(PipelineRun.started_at.desc()).limit(
            max(1, min(limit, 100))
        )
    ).all()
    output = []
    for run in runs:
        item = _run_summary(run)
        item["stages"] = [
            {
                "id": stage.id,
                "stage": stage.stage,
                "status": stage.status,
                "started_at": _as_utc(stage.started_at).isoformat() if stage.started_at else None,
                "finished_at": _as_utc(stage.finished_at).isoformat() if stage.finished_at else None,
                "counters": stage.counters or {},
                "error": stage.error,
                "has_more": stage.has_more,
            }
            for stage in run.stages
        ]
        output.append(item)
    return output


def retry_failed_jobs(db: Session, stage: str | None = None) -> dict[str, int]:
    stmt = select(Job).where(Job.pipeline_failed_at.is_not(None))
    if stage:
        stmt = stmt.where(Job.pipeline_stage == stage)
    jobs = db.scalars(stmt).all()
    for job in jobs:
        job.pipeline_attempts = 0
        job.pipeline_retry_after = None
        job.pipeline_failed_at = None
        job.pipeline_error = None
    db.commit()
    return {"retried": len(jobs)}


def _stage_retry_filter(stage: str):
    return and_(
        or_(Job.pipeline_stage.is_(None), Job.pipeline_stage != stage,
            Job.pipeline_attempts < get_settings().automation_max_job_attempts),
        or_(Job.pipeline_retry_after.is_(None), Job.pipeline_retry_after <= utcnow()),
    )


def has_more_jobs(db: Session, stage: str) -> bool:
    from app.models import JobStatus
    status = {
        "process": JobStatus.RAW,
        "match": JobStatus.PROCESSED,
        "prepare": JobStatus.MATCHED,
    }.get(stage)
    if status is None:
        return False
    stmt = select(func.count(Job.id)).where(
        Job.status == status, _stage_retry_filter(stage)
    )
    if stage == "prepare":
        from app.models import AppStatus, Cv
        from app.core.config import get_settings as _get_settings
        active_cvs = db.scalar(
            select(func.count(Cv.id)).where(Cv.is_active.is_(True))
        ) or 0
        if active_cvs == 0:
            return False
        stmt = (
            select(func.count(Job.id))
            .outerjoin(Application, Application.job_id == Job.id)
            .where(
                Job.status == status,
                Job.match_score >= _get_settings().match_threshold,
                _stage_retry_filter(stage),
                or_(
                    Job.selected_cv_id.is_(None),
                    and_(
                        Job.match_score >= _get_settings().prepare_threshold,
                        Job.selected_cv_id.is_not(None),
                        or_(
                            Application.id.is_(None),
                            and_(
                                Application.status == AppStatus.SAVED,
                                Application.cover_letter == "",
                            ),
                        ),
                    ),
                ),
            )
        )
    return bool(db.scalar(stmt) or 0)


def record_job_failure(db: Session, job_id: int, stage: str, exc: Exception) -> None:
    """Persist a failed item in a clean transaction after caller rollback."""
    job = db.get(Job, job_id)
    if job is None:
        db.rollback()
        return
    now = utcnow()
    if job.pipeline_stage != stage:
        job.pipeline_stage = stage
        job.pipeline_attempts = 0
    job.pipeline_attempts += 1
    job.pipeline_error = f"{type(exc).__name__}: {exc}"[:2000]
    max_attempts = get_settings().automation_max_job_attempts
    if job.pipeline_attempts >= max_attempts:
        job.pipeline_failed_at = now
        job.pipeline_retry_after = None
    else:
        delay = min(
            get_settings().automation_backoff_base_minutes * (2 ** (job.pipeline_attempts - 1)),
            get_settings().automation_backoff_max_minutes,
        )
        job.pipeline_retry_after = now + timedelta(minutes=delay)
        job.pipeline_failed_at = None
    db.commit()


def clear_job_failure(db: Session, job_id: int, completed_stage: str | None = None) -> None:
    job = db.get(Job, job_id)
    if job is None:
        return
    if completed_stage is None or job.pipeline_stage == completed_stage:
        job.pipeline_stage = None
        job.pipeline_attempts = 0
        job.pipeline_error = None
        job.pipeline_retry_after = None
        job.pipeline_failed_at = None
