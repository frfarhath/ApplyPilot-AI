# \backend\app\api\routes\applications.py


"""Preparation, human review/approval and tracking.
Nothing here ever submits an application.
"""

from datetime import timedelta

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.database import get_db
from app.core.errors import AppError
from app.models import (
    Application,
    AppStatus,
    EmailStatus,
    Job,
    JobStatus,
    ReviewStatus,
)
from app.schemas import (
    AnswersRequest,
    ApplicationOut,
    ApproveRequest,
    EventOut,
    MaterialsUpdate,
    PrepareRequest,
    RecipientUpdate,
    StatusUpdate,
    TrackingUpdate,
    PipelineEmailResolve,
)
from app.services.common import log_event
from app.services.employer_email import (
    check_ready,
    normalize_recipient,
    send_employer_email,
    resolve_uncertain_email,
)
from app.services.notifications import notify
from app.services.ollama import OllamaClient, get_ollama
from app.services.preparation import (
    answer_questions,
    prepare_application,
    refresh_grounding,
    utcnow,
)

router = APIRouter(prefix="/applications", tags=["applications"])


def _app(db: Session, app_id: int) -> Application:
    app = db.get(Application, app_id)
    if not app:
        raise HTTPException(404, "Application not found")
    return app


@router.get("", response_model=list[ApplicationOut])
def list_applications(
    status: str | None = None,
    review_status: str | None = None,
    db: Session = Depends(get_db),
):
    stmt = select(Application).order_by(Application.updated_at.desc())

    if status:
        stmt = stmt.where(Application.status == status)

    if review_status:
        stmt = stmt.where(Application.review_status == review_status)

    return db.scalars(stmt).all()


# Must be declared before /{app_id}
@router.get("/email/config")
def email_config():
    settings = get_settings()
    return {
        "enabled": settings.employer_email_enabled,
        "configured": bool(settings.smtp_host),
    }


@router.delete("/{app_id}", status_code=204)
def delete_application(app_id: int, db: Session = Depends(get_db)):
    app = _app(db, app_id)

    if app.email_status in (EmailStatus.SENDING, EmailStatus.UNCERTAIN):
        raise AppError(
            409,
            "This application has an email in progress or with an unknown "
            "delivery outcome. Resolve it before deleting.",
        )

    db.delete(app)
    db.commit()


@router.get("/{app_id}", response_model=ApplicationOut)
def get_application(app_id: int, db: Session = Depends(get_db)):
    return _app(db, app_id)


@router.get("/{app_id}/events", response_model=list[EventOut])
def events(app_id: int, db: Session = Depends(get_db)):
    return _app(db, app_id).events


@router.post("/prepare", response_model=ApplicationOut, status_code=201)
def prepare(
    body: PrepareRequest,
    db: Session = Depends(get_db),
    llm: OllamaClient = Depends(get_ollama),
):
    job = db.get(Job, body.job_id)

    if not job:
        raise HTTPException(404, "Job not found")

    if job.status not in (
        JobStatus.MATCHED,
        JobStatus.PROCESSED,
        JobStatus.FILTERED_OUT,
    ):
        raise AppError(
            409,
            f"Job in status '{job.status}' cannot be prepared",
        )

    app = prepare_application(db, llm, job, body.questions, body.cv_id)
    db.commit()
    return app


@router.post("/{app_id}/answers", response_model=ApplicationOut)
def answers(
    app_id: int,
    body: AnswersRequest,
    db: Session = Depends(get_db),
    llm: OllamaClient = Depends(get_ollama),
):
    app = answer_questions(db, llm, _app(db, app_id), body.questions)
    db.commit()
    return app


@router.patch("/{app_id}/materials", response_model=ApplicationOut)
def edit_materials(
    app_id: int,
    body: MaterialsUpdate,
    db: Session = Depends(get_db),
):
    app = _app(db, app_id)

    if (
        app.status in AppStatus.POST_SUBMIT
        or app.email_status in (
            EmailStatus.SENT, EmailStatus.SENDING, EmailStatus.UNCERTAIN
        )
    ):
        raise AppError(
            409,
            "Materials are locked: the application was submitted or already emailed.",
        )

    for field, value in body.model_dump(exclude_none=True).items():
        setattr(app, field, value)

    app.review_status = ReviewStatus.DRAFT
    app.approved_at = None

    refresh_grounding(db, app)
    log_event(db, app.id, "materials_edited")

    db.commit()
    return app


@router.post("/{app_id}/approve", response_model=ApplicationOut)
def approve(
    app_id: int,
    body: ApproveRequest,
    db: Session = Depends(get_db),
):
    app = _app(db, app_id)
    _assert_editable_for_review(app)

    if not (app.cover_letter.strip() or app.email_body.strip()):
        raise AppError(
            409,
            "Nothing to approve: generate or write materials first.",
        )

    if app.grounding_warnings and not body.acknowledge_warnings:
        raise AppError(
            409,
            "Unverified claims detected. Review them, then approve with "
            "acknowledge_warnings=true: "
            + " | ".join(app.grounding_warnings[:5]),
        )

    if body.send_email:
        # Validate email readiness before changing the approval state.
        check_ready(app, assume_approved=True)

    app.review_status = ReviewStatus.APPROVED
    app.approved_at = utcnow()

    log_event(
        db,
        app.id,
        "approved",
        (
            "with acknowledged warnings"
            if app.grounding_warnings
            else None
        ),
    )

    # Persist approval before attempting email delivery.
    db.commit()

    if body.send_email:
        # Delivery failure is recorded by the email service.
        # Approval remains saved.
        send_employer_email(db, app)

    return app


def _assert_editable_for_review(app: Application) -> None:
    if app.status in AppStatus.POST_SUBMIT:
        raise AppError(409, "Application was already submitted.")

    if app.email_status in (
        EmailStatus.SENT, EmailStatus.SENDING, EmailStatus.UNCERTAIN
    ):
        raise AppError(
            409,
            "The employer email was sent or has an uncertain delivery outcome; resolve it first.",
        )


@router.post("/{app_id}/reject", response_model=ApplicationOut)
def reject(app_id: int, db: Session = Depends(get_db)):
    app = _app(db, app_id)
    _assert_editable_for_review(app)

    app.review_status = ReviewStatus.REJECTED
    app.approved_at = None

    log_event(db, app.id, "rejected_materials")

    db.commit()
    return app


@router.get("/{app_id}/apply-link")
def apply_link(app_id: int, db: Session = Depends(get_db)):
    """Returns the employer URL for the user to open and submit manually."""

    app = _app(db, app_id)

    if app.review_status != ReviewStatus.APPROVED:
        raise AppError(
            409,
            "Approve the application materials before opening the employer page.",
        )

    url = app.job.apply_url or app.job.url

    if not url:
        raise AppError(
            409,
            "This job has no application URL; apply via the contact details in the posting.",
        )

    log_event(db, app.id, "apply_page_opened", url)
    db.commit()

    return {
        "apply_url": url,
        "cv_id": app.cv_id,
        "note": (
            "ApplyPilot never submits applications. Submit on the employer's "
            "site, then call mark-submitted."
        ),
    }


@router.post("/{app_id}/mark-submitted", response_model=ApplicationOut)
def mark_submitted(app_id: int, db: Session = Depends(get_db)):
    """The user confirms they submitted manually."""

    app = _app(db, app_id)

    if app.review_status != ReviewStatus.APPROVED:
        raise AppError(
            409,
            "Only approved applications can be marked as submitted.",
        )

    if app.status in AppStatus.POST_SUBMIT:
        raise AppError(409, "Already marked as submitted.")

    now = utcnow()

    app.status = AppStatus.SUBMITTED
    app.submitted_at = now
    app.follow_up_at = now + timedelta(
        days=get_settings().follow_up_days
    )

    log_event(db, app.id, "submitted_manually")

    db.commit()
    return app


@router.patch("/{app_id}/status", response_model=ApplicationOut)
def update_status(
    app_id: int,
    body: StatusUpdate,
    db: Session = Depends(get_db),
):
    app = _app(db, app_id)

    if app.status not in AppStatus.POST_SUBMIT:
        raise AppError(
            409,
            "Mark the application as submitted before tracking its outcome.",
        )

    app.status = body.status

    if body.note:
        app.notes = (
            (app.notes + "\n") if app.notes else ""
        ) + body.note

    log_event(db, app.id, f"status:{body.status}", body.note)

    notify(
        db,
        "application_update",
        f"{app.job.title} at {app.job.company}: {body.status}",
        body.note or "",
        job_id=app.job_id,
        application_id=app.id,
        email=True,
    )

    db.commit()
    return app


@router.patch("/{app_id}/tracking", response_model=ApplicationOut)
def update_tracking(
    app_id: int,
    body: TrackingUpdate,
    db: Session = Depends(get_db),
):
    app = _app(db, app_id)

    if body.follow_up_at is not None:
        app.follow_up_at = body.follow_up_at

    if body.notes is not None:
        app.notes = body.notes

    log_event(db, app.id, "tracking_updated")

    db.commit()
    return app


@router.patch("/{app_id}/recipient", response_model=ApplicationOut)
def set_recipient(
    app_id: int,
    body: RecipientUpdate,
    db: Session = Depends(get_db),
):
    """The user confirms the employer address.
    Suggested addresses are never used automatically.
    """

    app = _app(db, app_id)

    if app.email_status in (
        EmailStatus.SENT, EmailStatus.SENDING, EmailStatus.UNCERTAIN
    ):
        raise AppError(409, "The employer email was already sent or needs resolution.")

    app.recipient_email = normalize_recipient(body.recipient_email)

    log_event(
        db,
        app.id,
        "recipient_set",
        app.recipient_email or "cleared",
    )

    db.commit()
    return app


@router.post("/{app_id}/send-email", response_model=ApplicationOut)
def send_email_now(app_id: int, db: Session = Depends(get_db)):
    """Send or safely retry an approved email.

    This never marks the application as submitted.
    """

    app = _app(db, app_id)
    return send_employer_email(db, app)


@router.post("/{app_id}/email/resolve", response_model=ApplicationOut)
def resolve_email(
    app_id: int,
    body: PipelineEmailResolve,
    db: Session = Depends(get_db),
):
    """Explicitly resolve an employer email whose delivery outcome is unknown."""
    return resolve_uncertain_email(db, _app(db, app_id), body.action)
