# \backend\app\services\eligibility.py


"""WF-03 (part 1): job filtering - titles, skills, Sri Lanka eligibility, experience."""

import logging
import re
from difflib import SequenceMatcher

from app.core.config import get_settings
from app.models import CandidateProfile, Job
from app.services.ollama import OllamaClient, OllamaError
from app.services.text_utils import normalize_skills, skill_in_text

log = logging.getLogger(__name__)

_I = re.IGNORECASE
_REGION = (
    r"(?:us|u\.s\.|usa|u\.s\.a\.|united states|uk|u\.k\.|united kingdom|canada|eu|european union|"
    r"europe|australia|new zealand|germany|france|netherlands|ireland|latam|latin america)"
)

BLOCK_PATTERNS: list[tuple[re.Pattern, str]] = [
    (
        re.compile(
            rf"\b{_REGION}\s*[- ]?\s*(?:only|residents only|based only)\b",
            _I,
        ),
        "Posting is limited to applicants from a specific region",
    ),
    (
        re.compile(
            rf"must\s+(?:currently\s+)?(?:be\s+)?(?:located|based|reside|live|residing)\s+(?:in|within)\s+(?:the\s+)?{_REGION}\b",
            _I,
        ),
        "Applicants must live in a specific region",
    ),
    (
        re.compile(
            rf"(?:authori[sz]ed|eligible|legally entitled|right)\s+to\s+work\s+in\s+(?:the\s+)?{_REGION}\b",
            _I,
        ),
        "Requires work authorisation in a specific region",
    ),
    (
        re.compile(
            rf"\b(?:citizens?|residents?)\s+of\s+(?:the\s+)?{_REGION}\b",
            _I,
        ),
        "Restricted to citizens/residents of a specific region",
    ),
    (
        re.compile(r"\b(?:us|u\.s\.)\s+citizen(?:ship)?\b", _I),
        "Requires US citizenship",
    ),
    (
        re.compile(r"security clearance", _I),
        "Requires a security clearance",
    ),
]

OPEN_TERMS = {
    "worldwide",
    "anywhere",
    "global",
    "international",
    "remote",
    "earth",
    "all countries",
    "any location",
    "asia",
    "south asia",
    "apac",
    "asia pacific",
    "asia-pacific",
}

_OPEN_LOC_RE = re.compile(
    r"\b(worldwide|anywhere|global|work from anywhere)\b",
    _I,
)

_OPEN_DESC_RE = re.compile(
    r"(work from anywhere|anywhere in the world|open to candidates worldwide|hiring worldwide|worldwide)",
    _I,
)

TITLE_SYNONYMS = {
    "developer": "engineer",
    "dev": "engineer",
    "programmer": "engineer",
    "sr": "senior",
    "jr": "junior",
}


def _title_tokens(title: str) -> list[str]:
    return [
        TITLE_SYNONYMS.get(t, t)
        for t in re.findall(r"[a-z0-9+#]+", title.lower())
    ]


def title_similarity(job_title: str, target: str) -> float:
    jt, tt = _title_tokens(job_title), _title_tokens(target)

    if not jt or not tt:
        return 0.0

    if set(tt) <= set(jt):
        return 1.0

    overlap = len(set(tt) & set(jt)) / len(set(tt))

    return max(
        SequenceMatcher(None, " ".join(jt), " ".join(tt)).ratio(),
        0.9 * overlap,
    )


def best_title_match(
    job_title: str,
    targets: list[str],
) -> tuple[float, str | None]:
    best, best_t = 0.0, None

    for t in targets or []:
        sc = title_similarity(job_title, t)

        if sc > best:
            best, best_t = sc, t

    return best, best_t


def rule_eligibility(
    job: Job,
    country: str,
) -> tuple[bool | None, list[str]]:
    c = country.lower()
    loc = (job.location or "").lower()

    restrictions = [
        re.sub(r"\s+", " ", r.lower().strip())
        for r in (job.location_restrictions or [])
        if r
    ]

    text = f"{job.title}\n{job.location or ''}\n{job.description or ''}"

    blocks = [
        msg
        for pat, msg in BLOCK_PATTERNS
        if pat.search(text)
    ]

    if restrictions:
        if any(c in r or r == "lk" for r in restrictions):
            return True, [f"Posting explicitly lists {country}"]

        if any(r in OPEN_TERMS for r in restrictions):
            if blocks:
                return None, [
                    "Structured location is open but the description restricts it: "
                    + "; ".join(blocks)
                ]

            return True, [
                "Posting is open to worldwide / Asia-Pacific applicants"
            ]

        return False, [
            f"Restricted to: {', '.join(job.location_restrictions)}"
        ]

    if c in loc or "colombo" in loc:
        return True, [f"Job location is in {country}"]

    if blocks:
        return False, blocks

    if _OPEN_LOC_RE.search(loc) or _OPEN_DESC_RE.search(text):
        return True, ["Posting indicates worldwide remote hiring"]

    if job.remote is False and loc:
        return False, [f"On-site role in '{job.location}'"]

    return None, ["Location eligibility is unclear"]


ELIGIBILITY_SCHEMA = {
    "type": "object",
    "properties": {
        "eligible": {"type": "boolean"},
        "confidence": {"type": "number"},
        "reason": {"type": "string"},
    },
    "required": ["eligible", "confidence", "reason"],
}

ELIGIBILITY_SYSTEM = (
    "You are an eligibility analyst. Decide whether a candidate who lives in {country} and will work "
    "remotely from {country} (no relocation, no local work authorisation elsewhere) can apply for the job. "
    "Return JSON only. Say eligible=false only when the posting clearly excludes them (region-locked, "
    "on-site elsewhere, citizenship/authorisation requirements). If the posting is silent, eligible=true "
    "with low confidence."
)


def check_eligibility(
    job: Job,
    country: str,
    llm: OllamaClient | None,
) -> dict:
    verdict, reasons = rule_eligibility(job, country)
    method = "rules"

    if verdict is None and llm is not None:
        try:
            user = (
                f"Title: {job.title}\nCompany: {job.company}\nLocation field: {job.location}\n"
                f"Restrictions: {job.location_restrictions}\nRule notes: {reasons}\n\n"
                f"{(job.description or '')[:3500]}"
            )

            res = llm.chat_json(
                ELIGIBILITY_SYSTEM.format(country=country),
                user,
                schema=ELIGIBILITY_SCHEMA,
            )

            conf = float(res.get("confidence") or 0)
            method = "llm"
            reasons = reasons + [f"LLM: {res.get('reason', '')}"]

            if res.get("eligible") is False and conf >= 0.7:
                verdict = False
            elif res.get("eligible") is True and conf >= 0.6:
                verdict = True

        except (OllamaError, ValueError, TypeError) as exc:
            log.warning(
                "LLM eligibility check failed for job %s: %s",
                job.id,
                exc,
            )

    status = (
        "eligible"
        if verdict is True
        else "ineligible"
        if verdict is False
        else "uncertain"
    )

    return {
        "status": status,
        "eligible": verdict is not False,
        "needs_manual_check": verdict is None,
        "method": method,
        "reasons": reasons,
    }


def evaluate_job(
    job: Job,
    profile: CandidateProfile,
    llm: OllamaClient | None,
) -> dict:
    """Return {passed, stage, reason, eligibility, title_similarity}."""

    s = get_settings()
    reqs = job.requirements or {}
    title_l = job.title.lower()

    for kw in profile.excluded_title_keywords or []:
        if kw.strip() and kw.strip().lower() in title_l:
            return _fail(
                "excluded_keyword",
                f"Title contains excluded keyword '{kw}'",
            )

    sim, target = best_title_match(
        job.title,
        profile.target_titles or [],
    )

    job_skills = (
        set(normalize_skills(reqs.get("required_skills")))
        | set(normalize_skills(reqs.get("preferred_skills")))
    )

    skill_overlap = len(
        job_skills & set(normalize_skills(profile.target_skills))
    )

    if profile.target_titles or profile.target_skills:
        if sim < s.title_match_threshold and skill_overlap < 2:
            return _fail(
                "relevance",
                f"Title does not match target titles (best {sim:.2f}) "
                "and <2 target skills overlap",
                sim,
            )

    elig = check_eligibility(
        job,
        s.candidate_country,
        llm,
    )

    if elig["status"] == "ineligible":
        return _fail(
            "eligibility",
            "; ".join(elig["reasons"]),
            sim,
            elig,
        )

    min_years = float(reqs.get("min_years_experience") or 0)
    limit = profile.max_required_experience_years

    if limit is None and profile.experience_years is not None:
        limit = (
            profile.experience_years
            + (profile.experience_tolerance_years or 0)
        )

    if limit is not None and min_years > limit:
        return _fail(
            "experience",
            f"Requires {min_years:g}+ years; your limit is {limit:g}",
            sim,
            elig,
        )

    return {
        "passed": True,
        "stage": "passed",
        "reason": None,
        "eligibility": elig,
        "title_similarity": sim,
    }


def _fail(
    stage: str,
    reason: str,
    sim: float = 0.0,
    elig: dict | None = None,
) -> dict:
    return {
        "passed": False,
        "stage": stage,
        "reason": reason,
        "eligibility": elig,
        "title_similarity": sim,
    }


def quick_prefilter(
    job: Job,
    profile: CandidateProfile,
) -> tuple[str, str, dict | None] | None:
    """Cheap, LLM-free rejection of clearly irrelevant jobs.

    Returns (stage, reason, eligibility) when the job should be rejected,
    or None when the job should continue through the normal evaluation.
    """

    s = get_settings()
    title_l = (job.title or "").lower()

    # Reject jobs matching excluded title keywords.
    for kw in profile.excluded_title_keywords or []:
        if kw.strip() and kw.strip().lower() in title_l:
            return (
                "excluded_keyword",
                f"Title contains excluded keyword '{kw}'",
                None,
            )

    # Quickly reject jobs with poor title similarity and insufficient
    # target-skill evidence in the description.
    if profile.target_titles or profile.target_skills:
        sim, _ = best_title_match(
            job.title or "",
            profile.target_titles or [],
        )

        description = (job.description or "").lower()

        overlap = sum(
            1
            for skill in normalize_skills(profile.target_skills)
            if skill_in_text(skill, description)
        )

        if sim < s.title_match_threshold and overlap < 2:
            return (
                "relevance",
                f"Title does not match target titles (best {sim:.2f}) "
                "and <2 target skills found in the description",
                None,
            )

    # Apply inexpensive rule-based location eligibility checks.
    verdict, reasons = rule_eligibility(
        job,
        s.candidate_country,
    )

    if verdict is False:
        return (
            "eligibility",
            "; ".join(reasons),
            {
                "status": "ineligible",
                "eligible": False,
                "needs_manual_check": False,
                "method": "rules",
                "reasons": reasons,
            },
        )

    return None
