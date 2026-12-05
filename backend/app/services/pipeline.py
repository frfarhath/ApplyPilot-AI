# \backend\app\services\pipeline.py

# backend/app/services/pipeline.py
"""Orchestration helpers used by the n8n-facing endpoints and by manual imports."""
import logging
import time

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.errors import AppError
from app.models import Application, AppStatus, Cv, Job, JobStatus
from app.services.common import get_profile
from app.services.automation import clear_job_failure, has_more_jobs, record_job_failure, _stage_retry_filter
from app.services.cv_selector import select_best_cv
from app.services.eligibility import evaluate_job
from app.services.matching import compute_match, explain
from app.services.ollama import OllamaClient, OllamaError
from app.services.preparation import get_or_create_application, prepare_application
from app.services.processing import process_job

log = logging.getLogger(__name__)


def evaluate_and_match(db: Session, llm: OllamaClient, job: Job) -> str:
    profile = get_profile(db)
    if not profile:
        raise AppError(422, "Create your candidate profile first (PUT /api/v1/profile).")
    cvs = db.scalars(select(Cv).where(Cv.is_active.is_(True))).all()

    result = evaluate_job(job, profile, llm)
    job.eligibility = result["eligibility"]
    if not result["passed"]:
        job.status = JobStatus.FILTERED_OUT
        job.filter_reason = f"[{result['stage']}] {result['reason']}"
        job.match_score = None
        db.flush()
        return job.status

    m = compute_match(job, profile, cvs)
    job.match_score, job.match_breakdown = m["score"], {**m["breakdown"], "weights": m["weights"]}
    job.skill_gaps = m["skill_gaps"]
    job.explanation = explain(llm, job, m)
    job.filter_reason = None
    job.status = JobStatus.MATCHED
    db.flush()
    return job.status


def run_single_job_pipeline(db: Session, llm: OllamaClient, job: Job) -> Job:
    if job.status == JobStatus.RAW:
        process_job(db, llm, job)
    if job.status == JobStatus.PROCESSED:
        evaluate_and_match(db, llm, job)
    if job.status == JobStatus.MATCHED and (job.match_score or 0) >= get_settings().match_threshold:
        select_best_cv(db, llm, job)
    db.commit()
    return job


def match_processed_jobs(
    db: Session,
    llm: OllamaClient,
    limit: int = 25,
    time_budget_seconds: int | None = None,
) -> dict:
    if not get_profile(db):
        raise AppError(422, "Create your candidate profile first (PUT /api/v1/profile).")
    jobs = db.scalars(
        select(Job)
        .where(Job.status == JobStatus.PROCESSED, _stage_retry_filter("match"))
        .order_by(Job.id)
        .limit(max(1, limit))
    ).all()
    db.commit()
    stats = {"examined": 0, "matched": 0, "filtered_out": 0, "failed": 0}
    started_call = time.perf_counter()
    for job in jobs:
        if (
            time_budget_seconds is not None
            and stats["examined"] > 0
            and time.perf_counter() - started_call >= time_budget_seconds
        ):
            break
        job_id = job.id
        stats["examined"] += 1
        try:
            status = evaluate_and_match(db, llm, job)
            clear_job_failure(db, job_id, "match")
            db.commit()
            stats["matched" if status == JobStatus.MATCHED else "filtered_out"] += 1
        except Exception as exc:
            db.rollback()
            log.exception("Matching job %s failed", job_id)
            record_job_failure(db, job_id, "match", exc)
            stats["failed"] += 1
    stats["has_more"] = has_more_jobs(db, "match")
    return stats


def prepare_matched_jobs(
    db: Session,
    llm: OllamaClient,
    limit: int = 10,
    prepare_materials: bool = True,
    time_budget_seconds: int | None = None,
) -> dict:
    """Select existing CVs and prepare human-review drafts without submitting."""
    s = get_settings()
    stats = {"examined": 0, "cv_selected": 0, "prepared": 0, "skipped": 0, "failed": 0}
    started_call = time.perf_counter()

    need_cv = db.scalars(
        select(Job).where(
            Job.status == JobStatus.MATCHED,
            Job.match_score >= s.match_threshold,
            Job.selected_cv_id.is_(None),
            _stage_retry_filter("prepare"),
        ).order_by(Job.match_score.desc(), Job.id).limit(max(limit * 3, limit))
    ).all()
    for job in need_cv:
        if (
            time_budget_seconds is not None
            and stats["examined"] > 0
            and time.perf_counter() - started_call >= time_budget_seconds
        ):
            break
        job_id = job.id
        stats["examined"] += 1
        try:
            if select_best_cv(db, llm, job)["cv_id"]:
                stats["cv_selected"] += 1
            clear_job_failure(db, job_id, "prepare")
            db.commit()
        except Exception as exc:
            db.rollback()
            log.exception("CV selection failed for job %s", job_id)
            record_job_failure(db, job_id, "prepare", exc)
            stats["failed"] += 1

    if not prepare_materials:
        stats["has_more"] = has_more_jobs(db, "prepare")
        return stats

    candidates = db.scalars(
        select(Job).where(
            Job.status == JobStatus.MATCHED,
            Job.match_score >= s.prepare_threshold,
            Job.selected_cv_id.is_not(None),
            _stage_retry_filter("prepare"),
        ).order_by(Job.match_score.desc(), Job.id)
    ).all()
    todo = []
    for job in candidates:
        app = db.scalar(select(Application).where(Application.job_id == job.id))
        if app is None or (app.status in (AppStatus.SAVED,) and not app.cover_letter):
            todo.append(job)
        else:
            stats["skipped"] += 1
        if len(todo) >= limit:
            break

    for job in todo:
        if (
            time_budget_seconds is not None
            and stats["examined"] > 0
            and time.perf_counter() - started_call >= time_budget_seconds
        ):
            break
        job_id = job.id
        stats["examined"] += 1
        try:
            prepare_application(db, llm, job)
            clear_job_failure(db, job_id, "prepare")
            db.commit()
            stats["prepared"] += 1
        except (AppError, OllamaError) as exc:
            db.rollback()
            log.warning("Preparation for job %s failed: %s", job_id, exc)
            record_job_failure(db, job_id, "prepare", exc)
            stats["failed"] += 1
        except Exception as exc:
            db.rollback()
            log.exception("Preparation for job %s failed", job_id)
            record_job_failure(db, job_id, "prepare", exc)
            stats["failed"] += 1

    stats["has_more"] = has_more_jobs(db, "prepare")
    return stats


__all__ = [
    "evaluate_and_match", "run_single_job_pipeline", "match_processed_jobs",
    "prepare_matched_jobs", "get_or_create_application",
]
