# \backend\app\api\routes\notifications.py

# backend/app/api/routes/notifications.py
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.models import Notification
from app.schemas import NotificationOut

router = APIRouter(prefix="/notifications", tags=["notifications"])


@router.get("", response_model=list[NotificationOut])
def list_notifications(unread_only: bool = False, limit: int = 50, db: Session = Depends(get_db)):
    stmt = select(Notification).order_by(Notification.id.desc()).limit(min(limit, 200))
    if unread_only:
        stmt = stmt.where(Notification.is_read.is_(False))
    return db.scalars(stmt).all()


@router.get("/unread-count")
def unread_count(db: Session = Depends(get_db)):
    return {"unread": db.scalar(select(func.count()).select_from(Notification).where(Notification.is_read.is_(False)))}


@router.post("/read-all")
def read_all(db: Session = Depends(get_db)):
    db.execute(update(Notification).values(is_read=True))
    db.commit()
    return {"ok": True}


@router.post("/{nid}/read", response_model=NotificationOut)
def mark_read(nid: int, db: Session = Depends(get_db)):
    n = db.get(Notification, nid)
    if not n:
        raise HTTPException(404, "Notification not found")
    n.is_read = True
    db.commit()
    return n
