# \backend\app\api\routes\dashboard.py

# backend/app/api/routes/dashboard.py
from fastapi import APIRouter, Depends
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.models import Application, Job, JobStatus, Notification

router = APIRouter(prefix="/dashboard", tags=["dashboard"])


@router.get("")
def dashboard(db: Session = Depends(get_db)):
    def counts(col, *where):
        stmt = select(col, func.count()).group_by(col)
        for w in where:
            stmt = stmt.where(w)
        return {k: v for k, v in db.execute(stmt).all()}

    top = db.scalars(
        select(Job).where(Job.status == JobStatus.MATCHED).order_by(Job.match_score.desc()).limit(10)
    ).all()
    app_job_ids = {a for (a,) in db.execute(select(Application.job_id)).all()}
    return {
        "jobs_by_status": counts(Job.status),
        "jobs_by_source": counts(Job.source, Job.status != JobStatus.DUPLICATE),
        "applications_by_status": counts(Application.status),
        "applications_by_review": counts(Application.review_status),
        "average_match_score": db.scalar(select(func.avg(Job.match_score)).where(Job.status == JobStatus.MATCHED)),
        "unread_notifications": db.scalar(
            select(func.count()).select_from(Notification).where(Notification.is_read.is_(False))
        ),
        "top_matches": [
            {
                "job_id": j.id, "title": j.title, "company": j.company, "match_score": j.match_score,
                "selected_cv": j.selected_cv_label, "has_application": j.id in app_job_ids,
            }
            for j in top
        ],
    }
