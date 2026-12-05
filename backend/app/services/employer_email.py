# \backend\app\services\employer_email.py

# backend/app/services/employer_email.py
"""Employer email delivery. Separate from notification emails sent to the user."""
import logging
import re
import smtplib
import ssl
from email.message import EmailMessage
from email.utils import formataddr, make_msgid
from pathlib import Path

from sqlalchemy import update
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.errors import AppError
from app.models import Application, AppStatus, Cv, EmailStatus, ReviewStatus, utcnow
from app.services.common import get_profile, log_event
from app.services.notifications import notify

log = logging.getLogger(__name__)
EMAIL_RE = re.compile(r"^[A-Za-z0-9._%+\-]+@[A-Za-z0-9\-]+(?:\.[A-Za-z0-9\-]+)*\.[A-Za-z]{2,}$")


def normalize_recipient(value: str | None) -> str:
    v = (value or "").strip().lower()
    if v and not EMAIL_RE.match(v):
        raise AppError(422, "Enter a single valid email address.")
    return v


def sender_address() -> str:
    s = get_settings()
    if s.employer_email_from:
        return s.employer_email_from
    if "@" in s.smtp_username:
        return s.smtp_username
    return s.smtp_from


def check_ready(app: Application, *, assume_approved: bool = False) -> Cv:
    """Raise AppError(409) unless this application can be emailed. Returns the CV to attach."""
    s = get_settings()
    if not s.employer_email_enabled:
        raise AppError(409, "Employer email is disabled. Set EMPLOYER_EMAIL_ENABLED=true in the backend .env.")
    if not s.smtp_host:
        raise AppError(409, "SMTP is not configured (SMTP_HOST is empty).")
    if not assume_approved and app.review_status != ReviewStatus.APPROVED:
        raise AppError(409, "Approve the application materials before emailing the employer.")
    if app.status in AppStatus.POST_SUBMIT:
        raise AppError(409, "Application is already marked as submitted.")
    if app.email_status in (EmailStatus.SENT, EmailStatus.SENDING):
        raise AppError(409, "The employer email was already sent (or is being sent).")
    if app.email_status == EmailStatus.UNCERTAIN:
        raise AppError(
            409,
            "Email delivery is uncertain. Resolve the previous send before attempting another send.",
        )
    if not app.recipient_email:
        raise AppError(409, "Confirm the employer's email address first. Nothing was sent.")
    if not EMAIL_RE.match(app.recipient_email):
        raise AppError(409, "The saved recipient address is not valid.")
    if not app.email_subject.strip() or not app.email_body.strip():
        raise AppError(409, "The email subject and body must not be empty.")
    cv = app.cv
    if cv is None:
        raise AppError(409, "No CV is attached to this application.")
    path = Path(cv.stored_path)
    if path.suffix.lower() != ".pdf":
        raise AppError(409, "The selected CV is not a PDF. Upload a PDF version and select it; "
                            "ApplyPilot never converts or edits CVs.")
    if not path.is_file():
        raise AppError(409, "The stored CV file is missing.")
    with path.open("rb") as fh:
        if fh.read(4) != b"%PDF":
            raise AppError(409, "The stored CV file is not a valid PDF.")
    return cv


def build_message(
    app: Application, cv: Cv, full_name: str, reply_to: str,
    message_id: str | None = None,
) -> EmailMessage:
    sender = sender_address()
    msg = EmailMessage()
    msg["From"] = formataddr((full_name, sender))
    msg["To"] = app.recipient_email
    if reply_to:
        msg["Reply-To"] = reply_to
    msg["Subject"] = " ".join(app.email_subject.split())  # approved subject, newlines stripped
    msg["Message-ID"] = message_id or app.email_message_id or make_msgid(
        domain=sender.split("@")[-1] or "localhost"
    )
    msg.set_content(app.email_body)                       # approved body, verbatim
    filename = cv.filename if cv.filename.lower().endswith(".pdf") else f"{cv.filename}.pdf"
    msg.add_attachment(Path(cv.stored_path).read_bytes(), maintype="application",
                       subtype="pdf", filename=filename)
    return msg


def _smtp_send(msg: EmailMessage) -> None:
    s = get_settings()
    use_ssl = s.smtp_port == 465
    smtp_cls = smtplib.SMTP_SSL if use_ssl else smtplib.SMTP
    with smtp_cls(s.smtp_host, s.smtp_port, timeout=30) as smtp:
        if not use_ssl and s.smtp_use_tls:
            smtp.starttls(context=ssl.create_default_context())
        if s.smtp_username:
            smtp.login(s.smtp_username, s.smtp_password)
        refused = smtp.send_message(msg)
    if refused:
        raise smtplib.SMTPRecipientsRefused(refused)


def send_employer_email(db: Session, app: Application) -> Application:
    """Send the approved email once. Delivery failures are recorded, not raised."""
    cv = check_ready(app)
    profile = get_profile(db)

    # Atomic claim: only one caller can move none/failed -> sending, so no double sends.
    message_id = make_msgid(domain=sender_address().split("@")[-1] or "localhost")
    claimed = db.execute(
        update(Application)
        .where(
            Application.id == app.id,
            Application.email_status.in_([EmailStatus.NONE, EmailStatus.FAILED]),
        )
        .values(
            email_status=EmailStatus.SENDING,
            email_error=None,
            email_attempts=Application.email_attempts + 1,
            email_sending_started_at=utcnow(),
            email_message_id=message_id,
        )
    )
    if claimed.rowcount != 1:
        db.rollback()
        raise AppError(409, "The employer email was already sent (or is being sent).")
    db.commit()
    db.refresh(app)

    try:
        msg = build_message(
            app, cv, profile.full_name if profile else "",
            profile.email if profile else "", app.email_message_id,
        )
        _smtp_send(msg)
    except Exception as exc:  # noqa: BLE001 - any failure must be recorded and retryable
        log.warning("Employer email for application %s failed: %s", app.id, exc)
        app.email_status = EmailStatus.FAILED
        app.email_sending_started_at = None
        app.email_error = f"{type(exc).__name__}: {exc}"[:500]
        log_event(db, app.id, "employer_email_failed", app.email_error)
        notify(db, "employer_email", f"Employer email failed: {app.job.title} at {app.job.company}",
               app.email_error, job_id=app.job_id, application_id=app.id)
        db.commit()
        return app

    app.email_status = EmailStatus.SENT
    app.email_sent_at = utcnow()
    app.email_sending_started_at = None
    app.email_error = None
    app.email_message_id = str(msg["Message-ID"])[:300]
    log_event(db, app.id, "employer_email_sent",
              f"to={app.recipient_email}; cv={cv.label}; attempt={app.email_attempts}")
    notify(db, "employer_email", f"Employer email sent: {app.job.title} at {app.job.company}",
           f"Sent to {app.recipient_email} with CV '{cv.label}'. This does not confirm the employer received it, "
           "and the application is NOT marked as submitted.",
           job_id=app.job_id, application_id=app.id)
    db.commit()
    return app

def resolve_uncertain_email(db: Session, app: Application, action: str) -> Application:
    """Require an explicit user decision for a send with unknown delivery outcome."""
    if app.email_status != EmailStatus.UNCERTAIN:
        raise AppError(409, "This application does not have an uncertain email.")
    if action == "mark_sent":
        app.email_status = EmailStatus.SENT
        app.email_sent_at = app.email_sent_at or utcnow()
        app.email_error = None
        app.email_sending_started_at = None
        log_event(
            db, app.id, "employer_email_marked_sent",
            f"User confirmed delivery outcome; Message-ID={app.email_message_id or 'unknown'}",
        )
    elif action == "retry":
        app.email_status = EmailStatus.FAILED
        app.email_error = "User reviewed the previous send and explicitly authorized a retry."
        app.email_sending_started_at = None
        log_event(
            db, app.id, "employer_email_retry_authorized",
            f"Previous Message-ID={app.email_message_id or 'unknown'}",
        )
    else:
        raise AppError(422, "action must be 'mark_sent' or 'retry'.")
    db.commit()
    return app
