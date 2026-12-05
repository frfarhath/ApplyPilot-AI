# \backend\app\services\processing.py


import logging
import re
import time
from threading import Lock

from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app.models import Job, JobStatus
from app.services.common import get_profile
from app.services.automation import clear_job_failure, has_more_jobs, record_job_failure, _stage_retry_filter
from app.services.eligibility import quick_prefilter
from app.services.ollama import OllamaClient, OllamaError
from app.services.text_utils import (
    canonical_url,
    dedupe_key,
    extract_years,
    html_to_text,
    normalize_skills,
)

log = logging.getLogger(__name__)
_processing_lock = Lock()

REQUIREMENTS_SCHEMA = {
    "type": "object",
    "properties": {
        "required_skills": {"type": "array", "items": {"type": "string"}},
        "preferred_skills": {"type": "array", "items": {"type": "string"}},
        "min_years_experience": {"type": "number"},
        "qualifications": {"type": "array", "items": {"type": "string"}},
        "seniority": {"type": "string"},
        "remote_policy": {"type": "string"},
        "location_constraints": {"type": "string"},
        "work_authorization_required": {"type": "boolean"},
        "responsibilities_summary": {"type": "string"},
    },
    "required": [
        "required_skills",
        "preferred_skills",
        "min_years_experience",
        "qualifications",
        "seniority",
        "remote_policy",
        "location_constraints",
        "work_authorization_required",
        "responsibilities_summary",
    ],
}

REQUIREMENTS_SYSTEM = (
    "You are a precise job requirements extractor. Read the job posting and return JSON only. "
    "Use ONLY information present in the posting; never guess. "
    "required_skills = tools, languages, frameworks and domain skills that are mandatory; "
    "preferred_skills = nice-to-haves. Use short canonical names (e.g. 'Python', 'PostgreSQL'). "
    "min_years_experience = minimum years of overall relevant experience, or 0 if not stated. "
    "qualifications = degrees/certifications mentioned. "
    "location_constraints = any stated restriction on where applicants must live or be authorised to work "
    "(empty string if none)."
)


def extract_requirements(llm: OllamaClient, job: Job) -> dict:
    description = job.description or ""

    if len(description) < 40:
        return {
            "required_skills": [],
            "preferred_skills": [],
            "min_years_experience": 0,
            "qualifications": [],
            "_note": "description too short",
        }

    user = (
        f"Title: {job.title}\n"
        f"Company: {job.company}\n"
        f"Location: {job.location}\n\n"
        f"{description[:7000]}"
    )

    data = llm.chat_json(
        REQUIREMENTS_SYSTEM,
        user,
        schema=REQUIREMENTS_SCHEMA,
    )

    required = normalize_skills(data.get("required_skills"))[:30]
    preferred = [
        skill
        for skill in normalize_skills(data.get("preferred_skills"))
        if skill not in required
    ][:30]

    try:
        years = float(data.get("min_years_experience") or 0)
    except (TypeError, ValueError):
        years = 0.0

    if years <= 0:
        years = extract_years(description) or 0.0

    data["required_skills"] = required
    data["preferred_skills"] = preferred
    data["min_years_experience"] = min(max(years, 0.0), 30.0)

    return data


def find_duplicate(
    db: Session,
    job: Job,
    key: str | None,
    curl: str | None,
) -> Job | None:
    conditions = []

    if key:
        conditions.append(Job.dedupe_key == key)

    if curl:
        conditions.append(Job.canonical_url == curl)

    if not conditions:
        return None

    return db.scalar(
        select(Job)
        .where(
            Job.id < job.id,
            Job.status != JobStatus.DUPLICATE,
            or_(*conditions),
        )
        .order_by(Job.id)
        .limit(1)
    )


def process_job(db: Session, llm: OllamaClient, job: Job) -> str:
    """Normalize and deduplicate a job, then extract requirements.

    Commit normalized data before calling Ollama so a slow CPU inference
    does not hold a PostgreSQL connection.
    """
    job.description = html_to_text(job.description or "")
    job.title = re.sub(r"\s+", " ", job.title or "").strip()
    job.company = re.sub(r"\s+", " ", job.company or "").strip()
    job.canonical_url = canonical_url(job.apply_url or job.url)

    key = dedupe_key(job.title, job.company)
    duplicate = find_duplicate(db, job, key, job.canonical_url)

    if duplicate:
        job.status = JobStatus.DUPLICATE
        job.duplicate_of_id = duplicate.id
        job.dedupe_key = key
        db.flush()
        return job.status

    job.dedupe_key = key

    # Reject clearly irrelevant jobs without spending an LLM call.
    profile = get_profile(db)
    if profile:
        rejected = quick_prefilter(job, profile)
        if rejected:
            stage, reason, elig = rejected
            job.status = JobStatus.FILTERED_OUT
            job.filter_reason = f"[{stage}] {reason}"
            job.eligibility = elig
            job.match_score = None
            db.flush()
            return job.status

    # Persist normalization and release the database connection.
    db.commit()

    # expire_on_commit=False is configured in database.py, so job fields
    # remain available without an automatic reload before this LLM call.
    job.requirements = extract_requirements(llm, job)
    job.status = JobStatus.PROCESSED
    db.flush()

    return job.status


def process_raw_jobs(
    db: Session,
    llm: OllamaClient,
    limit: int = 25,
    time_budget_seconds: int | None = None,
) -> dict[str, int | bool]:
    """Process eligible RAW jobs with retry backoff and a per-call time budget."""
    with _processing_lock:
        jobs = db.scalars(
            select(Job)
            .where(Job.status == JobStatus.RAW, _stage_retry_filter("process"))
            .order_by(Job.id)
            .limit(max(1, limit))
        ).all()
        db.commit()

        stats: dict[str, int | bool] = {
            "examined": 0,
            "processed": 0,
            "duplicates": 0,
            "filtered_out": 0,
            "failed": 0,
            "has_more": False,
        }
        call_started = time.perf_counter()

        for index, job in enumerate(jobs):
            if (
                time_budget_seconds is not None
                and stats["examined"] > 0
                and time.perf_counter() - call_started >= time_budget_seconds
            ):
                break

            job_id = job.id
            started = time.perf_counter()
            stats["examined"] = int(stats["examined"]) + 1
            try:
                status = process_job(db, llm, job)
                clear_job_failure(db, job_id, "process")
                db.commit()

                if status == JobStatus.DUPLICATE:
                    stats["duplicates"] = int(stats["duplicates"]) + 1
                elif status == JobStatus.FILTERED_OUT:
                    stats["filtered_out"] = int(stats["filtered_out"]) + 1
                else:
                    stats["processed"] = int(stats["processed"]) + 1

            except OllamaError as exc:
                db.rollback()
                log.warning("Processing job %s failed: %s", job_id, exc)
                record_job_failure(db, job_id, "process", exc)
                stats["failed"] = int(stats["failed"]) + 1

            except Exception as exc:
                db.rollback()
                log.exception("Unexpected error processing job %s", job_id)
                record_job_failure(db, job_id, "process", exc)
                stats["failed"] = int(stats["failed"]) + 1

            finally:
                elapsed = time.perf_counter() - started
                log.warning("Job %s processing took %.1f seconds", job_id, elapsed)

        stats["has_more"] = has_more_jobs(db, "process")
        return stats
