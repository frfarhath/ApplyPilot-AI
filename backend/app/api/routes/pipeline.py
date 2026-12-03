# \backend\app\api\routes\pipeline.py

# backend/app/api/routes/pipeline.py
"""Endpoints designed to be called by n8n workflows WF-01 ... WF-05."""
from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.services.connectors import run_discovery
from app.services.notifications import (
    notify_follow_ups,
    notify_new_matches,
    notify_prepared_applications,
)
from app.services.ollama import OllamaClient, get_ollama
from app.services.pipeline import match_processed_jobs, prepare_matched_jobs
from app.services.processing import process_raw_jobs

router = APIRouter(prefix="/pipeline", tags=["pipeline (n8n)"])


class DiscoverRequest(BaseModel):
    sources: list[str] | None = None  # himalayas | greenhouse | lever | rss


@router.post("/discover")
def wf01_discover(body: DiscoverRequest | None = None, db: Session = Depends(get_db)):
    """WF-01: backend-side collection from configured permitted sources."""
    return run_discovery(db, body.sources if body else None)


@router.post("/process")
def wf02_process(limit: int = Query(25, ge=1, le=200), db: Session = Depends(get_db),
                 llm: OllamaClient = Depends(get_ollama)):
    """WF-02: normalise, dedupe, extract requirements."""
    return process_raw_jobs(db, llm, limit)


@router.post("/match")
def wf03_match(limit: int = Query(25, ge=1, le=200), db: Session = Depends(get_db),
               llm: OllamaClient = Depends(get_ollama)):
    """WF-03: title + Sri Lanka eligibility filtering, then weighted match scoring."""
    return match_processed_jobs(db, llm, limit)


@router.post("/prepare")
def wf04_prepare(limit: int = Query(10, ge=1, le=50), prepare_materials: bool = True,
                 db: Session = Depends(get_db), llm: OllamaClient = Depends(get_ollama)):
    """WF-04: pick best existing CV, then draft materials for human review. Never submits."""
    return prepare_matched_jobs(db, llm, limit, prepare_materials)


@router.post("/notify")
def wf05_notify(db: Session = Depends(get_db)):
    """WF-05: new-match notifications (+ email digest) and follow-up reminders."""
    return {
        **notify_new_matches(db),
        **notify_prepared_applications(db),
        **notify_follow_ups(db),
    }
