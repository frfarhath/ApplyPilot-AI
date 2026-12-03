# \backend\app\services\cv_selector.py

# backend/app/services/cv_selector.py
"""WF-04 (part 1): pick the best EXISTING CV for a job. Never edits or generates a CV."""
import logging
import math

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Cv, Job
from app.services.ollama import OllamaClient, OllamaError
from app.services.text_utils import normalize_skills, skill_in_text

log = logging.getLogger(__name__)


def cosine(a: list[float], b: list[float]) -> float:
    if not a or not b or len(a) != len(b):
        return 0.0
    dot = sum(x * y for x, y in zip(a, b))
    na, nb = math.sqrt(sum(x * x for x in a)), math.sqrt(sum(y * y for y in b))
    return dot / (na * nb) if na and nb else 0.0


def _job_text(job: Job) -> str:
    r = job.requirements or {}
    return (
        f"{job.title}\nSkills: {', '.join(r.get('required_skills', []))}\n"
        f"{r.get('responsibilities_summary', '')}\n{job.description[:3000]}"
    )


def _embed(llm: OllamaClient | None, text: str) -> list[float] | None:
    if llm is None:
        return None
    try:
        return llm.embed(text)
    except (OllamaError, ValueError):
        return None


def select_best_cv(db: Session, llm: OllamaClient | None, job: Job) -> dict:
    cvs = db.scalars(select(Cv).where(Cv.is_active.is_(True)).order_by(Cv.id)).all()
    if not cvs:
        job.selected_cv_id, job.cv_selection = None, []
        job.cv_selection_reason = "No active CVs uploaded."
        db.flush()
        return {"cv_id": None, "ranking": [], "reason": job.cv_selection_reason}

    reqs = job.requirements or {}
    req = normalize_skills(reqs.get("required_skills"))
    pref = normalize_skills(reqs.get("preferred_skills"))
    job_vec = _embed(llm, _job_text(job))

    ranking = []
    for cv in cvs:
        low = cv.text_content.lower()
        req_hit = [s for s in req if skill_in_text(s, low)]
        pref_hit = [s for s in pref if skill_in_text(s, low)]
        parts = []
        if req:
            parts.append((0.7 if pref else 1.0, len(req_hit) / len(req)))
        if pref:
            parts.append((0.3 if req else 1.0, len(pref_hit) / len(pref)))
        coverage = sum(w * v for w, v in parts) if parts else None

        if cv.embedding is None:
            cv.embedding = _embed(llm, cv.text_content)
        sim = cosine(job_vec, cv.embedding) if job_vec and cv.embedding else None

        if coverage is not None and sim is not None:
            score = 0.65 * coverage + 0.35 * max(sim, 0.0)
        elif coverage is not None:
            score = coverage
        elif sim is not None:
            score = max(sim, 0.0)
        else:
            score = 0.0
        ranking.append({
            "cv_id": cv.id, "label": cv.label, "score": round(score * 100, 1),
            "skill_coverage": None if coverage is None else round(coverage * 100, 1),
            "semantic_similarity": None if sim is None else round(sim, 3),
            "matched_required": req_hit, "missing_required": [s for s in req if s not in req_hit],
        })

    ranking.sort(key=lambda r: (-r["score"], -r["cv_id"]))
    best = ranking[0]
    total_req = len(req)
    reason = (
        f"'{best['label']}' ranked first ({best['score']}/100): covers "
        f"{len(best['matched_required'])}/{total_req} required skills"
        + (f", semantic similarity {best['semantic_similarity']}" if best["semantic_similarity"] is not None else "")
        + (f". Missing: {', '.join(best['missing_required'])}." if best["missing_required"] else ".")
    )
    job.selected_cv_id, job.cv_selection, job.cv_selection_reason = best["cv_id"], ranking, reason
    db.flush()
    return {"cv_id": best["cv_id"], "ranking": ranking, "reason": reason}
