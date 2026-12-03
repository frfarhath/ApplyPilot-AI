# \backend\app\services\matching.py

# backend/app/services/matching.py
"""WF-03 (part 2): weighted match score, skill gaps, explanation."""
import logging

from app.core.config import get_settings
from app.models import CandidateProfile, Cv, Job
from app.services.eligibility import best_title_match
from app.services.ollama import OllamaClient, OllamaError
from app.services.text_utils import normalize_skill, normalize_skills, skill_in_text, tokens

log = logging.getLogger(__name__)

_GENERIC_QUAL_WORDS = {"degree", "related", "field", "equivalent", "experience", "preferred", "years", "similar"}


def candidate_pool(profile: CandidateProfile, cvs: list[Cv]) -> tuple[set[str], str]:
    skills = {normalize_skill(s) for s in (profile.skills or [])}
    text = "\n".join(
        [profile.summary or "", " ".join(profile.skills or []), " ".join(profile.verified_facts or [])]
        + [cv.text_content for cv in cvs]
    ).lower()
    return skills, text


def _has(skill: str, pool: set[str], text: str) -> bool:
    return skill in pool or skill_in_text(skill, text)


def _coverage(items: list[str], pool: set[str], text: str) -> tuple[float | None, list[str], list[str]]:
    if not items:
        return None, [], []
    hit = [i for i in items if _has(i, pool, text)]
    miss = [i for i in items if i not in hit]
    return len(hit) / len(items), hit, miss


def _qual_ok(req: str, quals: list[str], text: str) -> bool:
    toks = {t for t in tokens(req) if len(t) > 3 and t not in _GENERIC_QUAL_WORDS}
    if not toks:
        return True
    hay = " ".join(quals).lower() + " " + text
    return sum(1 for t in toks if t in hay) / len(toks) >= 0.5


def compute_match(job: Job, profile: CandidateProfile, cvs: list[Cv]) -> dict:
    s = get_settings()
    reqs = job.requirements or {}
    pool, text = candidate_pool(profile, cvs)

    req = normalize_skills(reqs.get("required_skills"))
    pref = normalize_skills(reqs.get("preferred_skills"))
    req_cov, req_hit, req_miss = _coverage(req, pool, text)
    pref_cov, pref_hit, pref_miss = _coverage(pref, pool, text)
    if req_cov is None and pref_cov is None:
        skills_score = 50.0  # nothing extractable: neutral
    elif req_cov is None:
        skills_score = pref_cov * 100
    elif pref_cov is None:
        skills_score = req_cov * 100
    else:
        skills_score = (0.7 * req_cov + 0.3 * pref_cov) * 100

    sim, _ = best_title_match(job.title, profile.target_titles or [])
    title_score = sim * 100 if profile.target_titles else 50.0

    min_years = float(reqs.get("min_years_experience") or 0)
    if min_years <= 0:
        exp_score = 100.0
    elif profile.experience_years is None:
        exp_score = 50.0
    else:
        exp_score = min(100.0, 100.0 * profile.experience_years / min_years)

    quals = [q for q in (reqs.get("qualifications") or []) if isinstance(q, str)]
    if not quals:
        qual_score = 100.0
    else:
        qual_score = 100.0 * sum(_qual_ok(q, profile.qualifications or [], text) for q in quals) / len(quals)

    w = {"skills": s.weight_skills, "title": s.weight_title,
         "experience": s.weight_experience, "qualifications": s.weight_qualifications}
    parts = {"skills": skills_score, "title": title_score, "experience": exp_score, "qualifications": qual_score}
    total = sum(w[k] * parts[k] for k in w) / (sum(w.values()) or 1)
    return {
        "score": round(total, 1),
        "breakdown": {k: round(v, 1) for k, v in parts.items()},
        "weights": w,
        "matched_skills": req_hit + pref_hit,
        "skill_gaps": {"required": req_miss, "preferred": pref_miss},
    }


def explain(llm: OllamaClient | None, job: Job, result: dict) -> str:
    """Build a match explanation deterministically without another LLM request."""
    settings = get_settings()
    score = float(result["score"])

    if score >= settings.prepare_threshold:
        recommendation = "apply"
    elif score >= settings.match_threshold:
        recommendation = "consider"
    else:
        recommendation = "skip"

    breakdown = result["breakdown"]
    gaps = result["skill_gaps"]
    matched = result.get("matched_skills", [])

    parts = [
        f"Match score: {score:.1f}/100.",
        (
            f"Score breakdown: skills {breakdown['skills']}, "
            f"title {breakdown['title']}, experience {breakdown['experience']}, "
            f"qualifications {breakdown['qualifications']}."
        ),
        f"Matched skills: {', '.join(matched) or 'none identified'}.",
        f"Missing required skills: {', '.join(gaps['required']) or 'none identified'}.",
        f"Missing preferred skills: {', '.join(gaps['preferred']) or 'none identified'}.",
        f"Suggested action: {recommendation}.",
    ]
    return " ".join(parts)
