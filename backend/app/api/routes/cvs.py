# \backend\app\api\routes\cvs.py

# backend/app/api/routes/cvs.py
"""CV upload / list / preview. CV contents are read-only: no generation, no rewriting."""
import logging
from pathlib import Path
from uuid import uuid4

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse, PlainTextResponse
from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.database import get_db
from app.models import Application, Cv, Job
from app.schemas import CvOut, CvUpdate
from app.services.cv_parser import extract_skills, extract_text
from app.services.ollama import OllamaClient, OllamaError, get_ollama

log = logging.getLogger(__name__)
router = APIRouter(prefix="/cvs", tags=["cvs"])

MAGIC = {".pdf": b"%PDF", ".docx": b"PK"}
MIME = {
    ".pdf": "application/pdf",
    ".docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
}


def _get(db: Session, cv_id: int) -> Cv:
    cv = db.get(Cv, cv_id)
    if not cv:
        raise HTTPException(404, "CV not found")
    return cv


@router.post("", response_model=CvOut, status_code=201)
async def upload_cv(
    file: UploadFile = File(...),
    label: str = Form(...),
    db: Session = Depends(get_db),
    llm: OllamaClient = Depends(get_ollama),
):
    s = get_settings()
    ext = Path(file.filename or "").suffix.lower()
    if ext not in MAGIC:
        raise HTTPException(415, "Only .pdf and .docx CVs are supported")
    data = await file.read()
    if len(data) > s.max_cv_size_mb * 1024 * 1024:
        raise HTTPException(413, f"CV exceeds {s.max_cv_size_mb} MB")
    if not data.startswith(MAGIC[ext]):
        raise HTTPException(415, "File content does not match its extension")

    storage = Path(s.cv_storage_dir)
    storage.mkdir(parents=True, exist_ok=True)
    path = storage / f"{uuid4().hex}{ext}"
    path.write_bytes(data)
    try:
        text = extract_text(path, ext)
    except Exception as exc:
        path.unlink(missing_ok=True)
        raise HTTPException(422, f"Could not read the CV: {exc}") from exc
    if len(text) < 200:
        path.unlink(missing_ok=True)
        raise HTTPException(422, "Almost no text could be extracted (scanned PDF?). OCR is not supported.")

    try:
        embedding = llm.embed(text)
    except (OllamaError, ValueError):
        embedding = None  # computed lazily at selection time
    cv = Cv(
        label=label.strip()[:200], filename=(file.filename or path.name)[:300], stored_path=str(path),
        content_type=MIME[ext], size_bytes=len(data), text_content=text,
        skills=extract_skills(text, llm), embedding=embedding,
    )
    db.add(cv)
    db.commit()
    return cv


@router.get("", response_model=list[CvOut])
def list_cvs(db: Session = Depends(get_db)):
    return db.scalars(select(Cv).order_by(Cv.id.desc())).all()


@router.get("/{cv_id}", response_model=CvOut)
def get_cv(cv_id: int, db: Session = Depends(get_db)):
    return _get(db, cv_id)


@router.get("/{cv_id}/file")
def preview_file(cv_id: int, db: Session = Depends(get_db)):
    cv = _get(db, cv_id)
    if not Path(cv.stored_path).exists():
        raise HTTPException(410, "Stored file is missing")
    return FileResponse(cv.stored_path, media_type=cv.content_type, filename=cv.filename,
                        content_disposition_type="inline")


@router.get("/{cv_id}/text", response_class=PlainTextResponse)
def preview_text(cv_id: int, db: Session = Depends(get_db)):
    return _get(db, cv_id).text_content


@router.patch("/{cv_id}", response_model=CvOut)
def update_cv(cv_id: int, body: CvUpdate, db: Session = Depends(get_db)):
    cv = _get(db, cv_id)  # metadata only - the CV content is never modified
    if body.label is not None:
        cv.label = body.label.strip()[:200]
    if body.is_active is not None:
        cv.is_active = body.is_active
    db.commit()
    return cv


@router.delete("/{cv_id}", status_code=204)
def delete_cv(cv_id: int, db: Session = Depends(get_db)):
    cv = _get(db, cv_id)
    db.execute(update(Job).where(Job.selected_cv_id == cv_id).values(selected_cv_id=None))
    db.execute(update(Application).where(Application.cv_id == cv_id).values(cv_id=None))
    Path(cv.stored_path).unlink(missing_ok=True)
    db.delete(cv)
    db.commit()
