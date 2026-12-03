# \backend\app\api\routes\profile.py

# backend/app/api/routes/profile.py
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.models import CandidateProfile
from app.schemas import ProfileIn, ProfileOut
from app.services.common import get_profile

router = APIRouter(prefix="/profile", tags=["profile"])


@router.get("", response_model=ProfileOut)
def read_profile(db: Session = Depends(get_db)):
    p = get_profile(db)
    if not p:
        raise HTTPException(404, "Profile not created yet")
    return p


@router.put("", response_model=ProfileOut)
def upsert_profile(body: ProfileIn, db: Session = Depends(get_db)):
    p = get_profile(db) or CandidateProfile()
    for k, v in body.model_dump().items():
        setattr(p, k, v)
    db.add(p)
    db.commit()
    return p
