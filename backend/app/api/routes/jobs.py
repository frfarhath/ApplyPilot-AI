# \backend\app\api\routes\jobs.py

# backend/app/api/routes/jobs.py
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.errors import AppError
from app.models import Cv, Job, JobStatus
from app.schemas import (
    ApplicationOut, CvOverride, IngestRequest, JobDetail, JobList, JobOut, ManualJobIn,
)
from app.services.connectors import ingest_jobs, manual_source_for
from app.services.cv_selector import select_best_cv
from app.services.ollama import OllamaClient, get_ollama
from app.services.pipeline import run_single_job_pipeline
from app.services.preparation import get_or_create_application

router = APIRouter(prefix="/jobs", tags=["jobs"])


def _job(db: Session, job_id: int) -> Job:
    job = db.get(Job, job_id)
    if not job:
        raise HTTPException(404, "Job not found")
    return job


@router.get("", response_model=JobList)
def list_jobs(
    status: str | None = None,
    min_score: float | None = None,
    source: str | None = None,
    q: str | None = Query(None, description="Search title/company"),
    sort: Literal["score", "recent"] = "score",
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
    db: Session = Depends(get_db),
):
    stmt = select(Job)
    stmt = stmt.where(Job.status == status) if status else stmt.where(Job.status != JobStatus.DUPLICATE)
    if min_score is not None:
        stmt = stmt.where(Job.match_score >= min_score)
    if source:
        stmt = stmt.where(Job.source.like(f"{source}%"))
    if q:
        like = f"%{q}%"
        stmt = stmt.where(or_(Job.title.ilike(like), Job.company.ilike(like)))
    total = db.scalar(select(func.count()).select_from(stmt.subquery())) or 0
    order = (Job.match_score.desc().nulls_last(), Job.id.desc()) if sort == "score" else (Job.id.desc(),)
    items = db.scalars(stmt.order_by(*order).limit(limit).offset(offset)).all()
    return {"total": total, "items": items}


@router.post("/ingest")
def ingest(body: IngestRequest, db: Session = Depends(get_db)):
    """WF-01 hand-off: n8n posts jobs it collected from permitted sources."""
    return ingest_jobs(db, [j.model_dump() for j in body.jobs])


@router.post("/manual", response_model=JobDetail, status_code=201)
def manual_import(body: ManualJobIn, db: Session = Depends(get_db), llm: OllamaClient = Depends(get_ollama)):
    """Manual import - also the supported route for LinkedIn jobs/posts (paste the text; no scraping)."""
    item = {
        "source": manual_source_for(body.url or body.apply_url),
        "title": body.title, "company": body.company, "description": body.description,
        "location": body.location, "remote": body.remote, "url": body.url,
        "apply_url": body.apply_url or body.url, "raw": {"manual": True},
    }
    res = ingest_jobs(db, [item])
    if res["created"] == 0:
        raise HTTPException(409, "This job (same URL) was already imported")
    job = db.scalars(select(Job).order_by(Job.id.desc()).limit(1)).one()
    if body.run_pipeline:
        run_single_job_pipeline(db, llm, job)
    return job


@router.get("/{job_id}", response_model=JobDetail)
def get_job(job_id: int, db: Session = Depends(get_db)):
    return _job(db, job_id)


@router.post("/{job_id}/reanalyze", response_model=JobDetail)
def reanalyze(job_id: int, db: Session = Depends(get_db), llm: OllamaClient = Depends(get_ollama)):
    job = _job(db, job_id)
    job.status, job.requirements, job.eligibility = JobStatus.RAW, None, None
    job.match_score = job.match_breakdown = job.skill_gaps = job.explanation = job.filter_reason = None
    job.selected_cv_id = job.cv_selection = job.cv_selection_reason = None
    return run_single_job_pipeline(db, llm, job)


@router.post("/{job_id}/dismiss", response_model=JobOut)
def dismiss(job_id: int, db: Session = Depends(get_db)):
    job = _job(db, job_id)
    job.status = JobStatus.DISMISSED
    db.commit()
    return job


@router.post("/{job_id}/save", response_model=ApplicationOut, status_code=201)
def save_job(job_id: int, db: Session = Depends(get_db)):
    app = get_or_create_application(db, _job(db, job_id))
    db.commit()
    return app


@router.post("/{job_id}/select-cv", response_model=JobDetail)
def reselect_cv(job_id: int, db: Session = Depends(get_db), llm: OllamaClient = Depends(get_ollama)):
    job = _job(db, job_id)
    select_best_cv(db, llm, job)
    db.commit()
    return job


@router.patch("/{job_id}/cv", response_model=JobDetail)
def override_cv(job_id: int, body: CvOverride, db: Session = Depends(get_db)):
    job = _job(db, job_id)
    cv = db.get(Cv, body.cv_id)
    if not cv:
        raise AppError(404, "CV not found")
    job.selected_cv_id, job.cv_selection_reason = cv.id, "Manually chosen by user."
    db.commit()
    return job
