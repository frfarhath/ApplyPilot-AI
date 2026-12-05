# \backend\app\api\routes\pipeline.py
"""n8n-facing pipeline endpoints plus the database-backed automation lifecycle."""
from typing import Any, Callable

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.database import get_db
from app.schemas import (
    PipelineRetryRequest,
    PipelineRunStart,
    PipelineSettingsUpdate,
)
from app.services.automation import (
    begin_stage,
    finish_run,
    finish_stage,
    get_status,
    list_runs,
    retry_failed_jobs,
    start_run,
    update_settings,
)
from app.services.connectors import run_discovery
from app.services.notifications import (
    deliver_pending_emails,
    notify_follow_ups,
    notify_new_matches,
    notify_prepared_applications,
    reconcile_stale_sending,
)
from app.services.ollama import OllamaClient, get_ollama
from app.services.pipeline import match_processed_jobs, prepare_matched_jobs
from app.services.processing import process_raw_jobs

router = APIRouter(prefix="/pipeline", tags=["pipeline (n8n)"])


class DiscoverRequest(BaseModel):
    sources: list[str] | None = None


def _run_stage(
    db: Session,
    stage: str,
    run_id: int | None,
    operation: Callable[[], dict[str, Any]],
) -> dict[str, Any]:
    stage_run = begin_stage(db, stage, run_id)
    try:
        counters = operation()
        result = finish_stage(db, stage_run.id, counters)
    except Exception as exc:
        db.rollback()
        finish_stage(db, stage_run.id, {}, f"{type(exc).__name__}: {exc}")
        if run_id is not None:
            result = finish_run(db, run_id)
            from app.services.notifications import notify_pipeline_failure
            notify_pipeline_failure(db, run_id, result["status"])
        raise
    return {
        **counters,
        "run_id": run_id,
        **result,
    }


@router.post("/runs/start")
def pipeline_start(
    body: PipelineRunStart = PipelineRunStart(),
    db: Session = Depends(get_db),
):
    return start_run(db, body.trigger)


@router.post("/runs/{run_id}/finish")
def pipeline_finish(run_id: int, db: Session = Depends(get_db)):
    result = finish_run(db, run_id)
    if result["status"] in ("partial", "failed", "abandoned"):
        from app.services.notifications import notify_pipeline_failure
        notify_pipeline_failure(db, run_id, result["status"])
    return result


@router.get("/status")
def pipeline_status(db: Session = Depends(get_db)):
    return get_status(db)


@router.get("/runs")
def pipeline_runs(limit: int = Query(25, ge=1, le=100), db: Session = Depends(get_db)):
    return {"items": list_runs(db, limit)}


@router.put("/settings")
def pipeline_settings(body: PipelineSettingsUpdate, db: Session = Depends(get_db)):
    return update_settings(db, body.enabled, body.interval_minutes)


@router.post("/retry-failed")
def pipeline_retry_failed(
    body: PipelineRetryRequest = PipelineRetryRequest(),
    db: Session = Depends(get_db),
):
    return retry_failed_jobs(db, body.stage)


@router.post("/discover")
def wf01_discover(
    body: DiscoverRequest | None = None,
    run_id: int | None = Query(None),
    db: Session = Depends(get_db),
):
    """WF-01: backend-side collection from configured permitted sources."""
    return _run_stage(
        db, "discover", run_id,
        lambda: run_discovery(db, body.sources if body else None),
    )


@router.post("/process")
def wf02_process(
    limit: int = Query(100, ge=1, le=200),
    run_id: int | None = Query(None),
    db: Session = Depends(get_db),
    llm: OllamaClient = Depends(get_ollama),
):
    """WF-02: normalise, dedupe and extract requirements."""
    return _run_stage(
        db, "process", run_id,
        lambda: process_raw_jobs(
            db, llm, limit,
            time_budget_seconds=get_settings().automation_stage_time_budget_seconds,
        ),
    )


@router.post("/match")
def wf03_match(
    limit: int = Query(100, ge=1, le=200),
    run_id: int | None = Query(None),
    db: Session = Depends(get_db),
    llm: OllamaClient = Depends(get_ollama),
):
    """WF-03: eligibility filtering and weighted match scoring."""
    return _run_stage(
        db, "match", run_id,
        lambda: match_processed_jobs(
            db, llm, limit,
            time_budget_seconds=get_settings().automation_stage_time_budget_seconds,
        ),
    )


@router.post("/prepare")
def wf04_prepare(
    limit: int = Query(10, ge=1, le=50),
    prepare_materials: bool = True,
    run_id: int | None = Query(None),
    db: Session = Depends(get_db),
    llm: OllamaClient = Depends(get_ollama),
):
    """WF-04: select an existing CV and prepare human-review drafts; never submits."""
    return _run_stage(
        db, "prepare", run_id,
        lambda: prepare_matched_jobs(
            db, llm, limit, prepare_materials,
            time_budget_seconds=get_settings().automation_stage_time_budget_seconds,
        ),
    )


@router.post("/notify")
def wf05_notify(
    run_id: int | None = Query(None),
    db: Session = Depends(get_db),
):
    """WF-05: in-app/email notifications, follow-ups and safe email reconciliation."""
    def operation():
        stale = reconcile_stale_sending(db)
        result = {
            **notify_new_matches(db),
            **notify_prepared_applications(db),
            **notify_follow_ups(db),
            **deliver_pending_emails(db),
        }
        result["stale_emails_marked_uncertain"] = stale
        return result

    return _run_stage(db, "notify", run_id, operation)
