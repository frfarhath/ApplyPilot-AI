# \backend\app\services\preparation.py


"""WF-04 (part 2): cover letters, emails and answers grounded in verified facts only."""

import logging
import re
from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.errors import AppError
from app.models import (
    Application,
    AppStatus,
    CandidateProfile,
    Cv,
    EmailStatus,
    Job,
    ReviewStatus,
)
from app.services.common import get_profile, log_event
from app.services.cv_parser import KNOWN_SKILLS
from app.services.cv_selector import select_best_cv
from app.services.ollama import OllamaClient, OllamaError
from app.services.text_utils import skill_in_text

log = logging.getLogger(__name__)

SCHEMA = {
    "type": "object",
    "properties": {
        "cover_letter": {"type": "string"},
        "email_subject": {"type": "string"},
        "email_body": {"type": "string"},
        "answers": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "question": {"type": "string"},
                    "answer": {"type": "string"},
                },
                "required": ["question", "answer"],
            },
        },
    },
    "required": ["cover_letter", "email_subject", "email_body", "answers"],
}

SYSTEM = (
    "You are an application writer preparing materials for a real job seeker based in {country}.\n"
    "STRICT RULES:\n"
    "1. Use ONLY facts found in CANDIDATE_PROFILE and SELECTED_CV. \n"
    "2. NEVER invent employers, job titles, degrees, certifications, dates, numbers, metrics, projects or skills "
    "that are not written there.\n"
    "3. If a question needs information that is not in the sources, answer exactly: "
    "[NEEDS CANDIDATE INPUT: <what is missing>].\n"
    "4. Do not claim the CV was tailored or edited. It is an existing CV that is attached.\n"
    "5. Do not claim relocation willingness or work authorisation outside {country} unless the sources say so.\n"
    "6. Be concise, specific to the job and professional. Sign with the candidate's real name. "
    "No placeholders such as [Your Name].\n"
    "7. cover_letter: 3-4 short paragraphs. email_body: under 120 words, introduces the candidate and mentions the "
    "attached CV. If no questions are given, return an empty answers array.\n"
    "Return JSON only."
)


def build_sources(profile: CandidateProfile, cv: Cv | None) -> str:
    return (
        f"Name: {profile.full_name}\n"
        f"Email: {profile.email}\n"
        f"Phone: {profile.phone}\n"
        f"Location: {profile.location}\n"
        f"Summary: {profile.summary}\n"
        f"Skills: {', '.join(profile.skills or [])}\n"
        f"Qualifications: {'; '.join(profile.qualifications or [])}\n"
        f"Years of experience: "
        f"{profile.experience_years if profile.experience_years is not None else 'not stated'}\n"
        f"Verified facts:\n- "
        + "\n- ".join(profile.verified_facts or ["(none)"])
        + ("\n\nCV TEXT:\n" + cv.text_content[:6000] if cv else "")
    )


def check_grounding(
    generated: list[str],
    sources: str,
    job_text: str = "",
) -> list[str]:
    """Flag numbers and well-known skills absent from verified sources."""

    text = "\n".join(t for t in generated if t)
    src_low = sources.lower()
    warnings: list[str] = []

    src_numbers = set(re.findall(r"\d+(?:[.,]\d+)?", src_low))

    for num in dict.fromkeys(re.findall(r"\b\d+(?:[.,]\d+)?\b", text)):
        if num not in src_numbers:
            warnings.append(
                f"Number '{num}' does not appear in your profile or CV - verify it."
            )

    low = text.lower()

    for skill in KNOWN_SKILLS:
        if skill_in_text(skill, low) and not skill_in_text(skill, src_low):
            warnings.append(
                f"Mentions '{skill}', which is not in your profile or CV."
            )

    if "[needs candidate input" in low:
        warnings.append(
            "Some answers need your input (marked [NEEDS CANDIDATE INPUT])."
        )

    return warnings


def _require_profile(db: Session) -> CandidateProfile:
    p = get_profile(db)

    if not p or not p.full_name.strip() or not (
        p.summary or p.verified_facts or p.skills
    ):
        raise AppError(
            422,
            "Complete your candidate profile (name plus summary, skills or verified facts) first.",
        )

    return p


def _context(
    profile: CandidateProfile,
    cv: Cv | None,
    job: Job,
) -> str:
    r = job.requirements or {}

    return (
        f"CANDIDATE_PROFILE_AND_CV:\n{build_sources(profile, cv)}\n\n"
        f"JOB:\nTitle: {job.title}\n"
        f"Company: {job.company}\n"
        f"Location: {job.location}\n"
        f"Key requirements: {', '.join(r.get('required_skills', []))}\n"
        f"Description:\n{job.description[:4000]}"
    )


def _draft_without_llm(profile, cv, job) -> dict:
    """Create a factual first draft without requiring a local LLM."""

    name = (profile.full_name or "").strip()
    title = (job.title or "the advertised position").strip()
    company = (job.company or "your organisation").strip()
    summary = (profile.summary or "").strip()

    profile_skills = profile.skills or []
    requirements = job.requirements or {}

    job_text = " ".join([
        title,
        job.description or "",
        " ".join(requirements.get("required_skills", [])),
        " ".join(requirements.get("preferred_skills", [])),
    ]).lower()

    relevant_skills = [
        skill for skill in profile_skills
        if skill_in_text(skill, job_text)
    ][:6]

    if not relevant_skills:
        relevant_skills = profile_skills[:4]

    qualifications = (profile.qualifications or [])[:2]

    paragraphs = [
        f"Dear Hiring Team,\n\nI am writing to express my interest in the {title} position at {company}.",
    ]

    if summary:
        paragraphs.append(summary)

    details = []

    if relevant_skills:
        details.append(
            "My listed technical skills include "
            + ", ".join(relevant_skills)
            + "."
        )

    if qualifications:
        details.append(
            "My listed qualifications include "
            + "; ".join(qualifications)
            + "."
        )

    if details:
        paragraphs.append(" ".join(details))

    paragraphs.append(
        "Thank you for considering my application. I would welcome the "
        "opportunity to discuss my background and its relevance to this role."
    )

    cover_letter = "\n\n".join(paragraphs) + f"\n\nRegards,\n{name}"

    if cv:
        email_body = (
            f"Dear Hiring Team,\n\n"
            f"I am interested in the {title} position at {company}. "
            f"{summary + ' ' if summary else ''}"
            "Please find my CV attached for your consideration.\n\n"
            f"Regards,\n{name}"
        )
    else:
        email_body = (
            f"Dear Hiring Team,\n\n"
            f"I am interested in the {title} position at {company}. "
            f"{summary + ' ' if summary else ''}"
            "I would be pleased to provide my CV for your consideration.\n\n"
            f"Regards,\n{name}"
        )

    return {
        "cover_letter": cover_letter,
        "email_subject": f"Application for {title}"[:300],
        "email_body": email_body,
        "answers": [],
    }


def _generate(
    llm: OllamaClient,
    profile,
    cv,
    job,
    questions: list[str],
) -> dict:
    # Ordinary preparation must not wait for local LLM generation.
    if not questions:
        return _draft_without_llm(profile, cv, job)

    from app.core.config import get_settings

    user = _context(profile, cv, job)
    user += "\n\nAPPLICATION QUESTIONS:\n" + "\n".join(
        f"{i + 1}. {q}" for i, q in enumerate(questions)
    )

    try:
        data = llm.chat_json(
            SYSTEM.format(country=get_settings().candidate_country),
            user,
            schema=SCHEMA,
        )
    except OllamaError as exc:
        raise AppError(
            502,
            f"Ollama failed while preparing materials: {exc}",
        ) from exc

    answers = [
        {
            "question": str(a.get("question", "")),
            "answer": str(a.get("answer", "")),
        }
        for a in data.get("answers", [])
        if isinstance(a, dict)
    ]

    return {
        "cover_letter": str(data.get("cover_letter", "")).strip(),
        "email_subject": str(data.get("email_subject", "")).strip()[:300],
        "email_body": str(data.get("email_body", "")).strip(),
        "answers": answers,
    }


def get_or_create_application(
    db: Session,
    job: Job,
) -> Application:
    app = db.scalar(
        select(Application).where(Application.job_id == job.id)
    )

    if not app:
        try:
            with db.begin_nested():
                app = Application(
                    job_id=job.id,
                    status=AppStatus.SAVED,
                )
                db.add(app)
                db.flush()
            log_event(db, app.id, "created")
        except IntegrityError:
            # Another worker created the unique job application first.
            app = db.scalar(
                select(Application).where(Application.job_id == job.id)
            )
            if app is None:
                raise

    return app


def _assert_editable(app: Application) -> None:
    """Prevent regenerating materials in locked application states."""

    if (
        app.status in AppStatus.POST_SUBMIT
        or app.email_status in (
            EmailStatus.SENT, EmailStatus.SENDING, EmailStatus.UNCERTAIN
        )
    ):
        raise AppError(
            409,
            "Application was already submitted or emailed; materials are locked.",
        )

    if app.review_status == ReviewStatus.APPROVED:
        raise AppError(
            409,
            "Application is approved; reject or edit it to reopen before regenerating.",
        )


def prepare_application(
    db: Session,
    llm: OllamaClient,
    job: Job,
    questions: list[str] | None = None,
    cv_id: int | None = None,
) -> Application:
    profile = _require_profile(db)
    app = get_or_create_application(db, job)

    _assert_editable(app)

    if cv_id is not None:
        cv = db.get(Cv, cv_id)

        if not cv:
            raise AppError(404, "CV not found")

        job.selected_cv_id = cv.id
        job.cv_selection_reason = "Manually chosen by user."

    else:
        if job.selected_cv_id is None:
            select_best_cv(db, llm, job)

        cv = (
            db.get(Cv, job.selected_cv_id)
            if job.selected_cv_id
            else None
        )

    mats = _generate(llm, profile, cv, job, questions or [])

    app.cv_id = cv.id if cv else None
    app.cover_letter = mats["cover_letter"]
    app.email_subject = mats["email_subject"]
    app.email_body = mats["email_body"]
    app.answers = mats["answers"]

    app.grounding_warnings = check_grounding(
        [
            app.cover_letter,
            app.email_body,
            *[a["answer"] for a in app.answers],
        ],
        build_sources(profile, cv),
    )

    app.status = AppStatus.PREPARED
    app.review_status = ReviewStatus.DRAFT
    app.approved_at = None

    log_event(
        db,
        app.id,
        "materials_generated",
        f"cv={cv.label if cv else None}; warnings={len(app.grounding_warnings)}",
    )

    db.flush()
    return app


def answer_questions(
    db: Session,
    llm: OllamaClient,
    app: Application,
    questions: list[str],
) -> Application:
    profile = _require_profile(db)

    _assert_editable(app)

    cv = app.cv or (
        db.get(Cv, app.job.selected_cv_id)
        if app.job.selected_cv_id
        else None
    )

    mats = _generate(llm, profile, cv, app.job, questions)

    known = {
        a["question"]: a
        for a in app.answers
    }

    for a in mats["answers"]:
        known[a["question"]] = a

    app.answers = list(known.values())

    refresh_grounding(db, app)

    app.review_status = ReviewStatus.DRAFT

    log_event(
        db,
        app.id,
        "answers_generated",
        f"{len(questions)} question(s)",
    )

    db.flush()
    return app


def refresh_grounding(
    db: Session,
    app: Application,
) -> None:
    profile = get_profile(db)

    if not profile:
        return

    cv = app.cv

    app.grounding_warnings = check_grounding(
        [
            app.cover_letter,
            app.email_body,
            *[
                a.get("answer", "")
                for a in app.answers
            ],
        ],
        build_sources(profile, cv),
    )


def utcnow() -> datetime:
    return datetime.now(UTC)
