# \backend\app\services\common.py

# backend/app/services/common.py
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import ApplicationEvent, CandidateProfile


def get_profile(db: Session) -> CandidateProfile | None:
    return db.scalar(select(CandidateProfile).order_by(CandidateProfile.id).limit(1))


def log_event(db: Session, application_id: int, event_type: str, detail: str | None = None) -> None:
    db.add(ApplicationEvent(application_id=application_id, event_type=event_type, detail=detail))
