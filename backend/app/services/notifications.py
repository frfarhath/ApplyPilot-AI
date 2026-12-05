# \backend\app\services\notifications.py

# backend/app/services/notifications.py
"""WF-05: in-app + email notifications."""
import logging
import smtplib
from datetime import UTC, datetime, timedelta
from email.message import EmailMessage

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.models import (
    Application,
    AppStatus,
    Job,
    JobStatus,
    Notification,
    ReviewStatus,
    EmailStatus,
)

log = logging.getLogger(__name__)


def send_email(subject: str, body: str) -> bool:
    s = get_settings()
    if not (s.smtp_host and s.notify_email_to):
        return False
    msg = EmailMessage()
    msg["From"], msg["To"], msg["Subject"] = s.smtp_from, s.notify_email_to, subject
    msg.set_content(body)
    try:
        with smtplib.SMTP(s.smtp_host, s.smtp_port, timeout=15) as smtp:
            if s.smtp_use_tls:
                smtp.starttls()
            if s.smtp_username:
                smtp.login(s.smtp_username, s.smtp_password)
            smtp.send_message(msg)
        return True
    except (OSError, smtplib.SMTPException) as exc:
        log.warning("Email send failed: %s", exc)
        return False


def notify(
    db: Session, kind: str, title: str, message: str = "", *, job_id: int | None = None,
    application_id: int | None = None, dedupe_key: str | None = None,
    email: bool = False, defer_email: bool = False,
) -> Notification | None:
    n = Notification(
        kind=kind,
        title=title,
        message=message,
        job_id=job_id,
        application_id=application_id,
        dedupe_key=dedupe_key,
        email_requested=email,
    )
    try:
        with db.begin_nested():
            db.add(n)
            db.flush()
    except IntegrityError:
        return None

    if email and not defer_email:
        n.email_attempts += 1
        if send_email(f"[ApplyPilot] {title}", message or title):
            n.emailed = True
            n.email_requested = False
            n.email_error = None
        else:
            n.email_error = "Notification email delivery failed; queued for retry."
    return n


def deliver_pending_emails(db: Session, limit: int = 50) -> dict[str, int]:
    """Retry user-notification emails without creating duplicate notification rows."""
    max_attempts = get_settings().notify_email_max_attempts
    pending = db.scalars(
        select(Notification)
        .where(
            Notification.email_requested.is_(True),
            Notification.emailed.is_(False),
            Notification.email_attempts < max_attempts,
        )
        .order_by(Notification.id)
        .limit(max(1, limit))
    ).all()
    sent = failed = 0
    for item in pending:
        item.email_attempts += 1
        if send_email(f"[ApplyPilot] {item.title}", item.message or item.title):
            item.emailed = True
            item.email_requested = False
            item.email_error = None
            sent += 1
        else:
            item.email_error = "Notification email delivery failed."
            failed += 1
    db.commit()
    return {"notification_emails_sent": sent, "notification_emails_failed": failed}


def notify_pipeline_failure(db: Session, run_id: int, status: str) -> Notification | None:
    item = notify(
        db,
        "pipeline_failed",
        f"ApplyPilot pipeline run #{run_id} {status}",
        f"Pipeline run #{run_id} finished with status '{status}'. Review its stage history in ApplyPilot.",
        dedupe_key=f"pipeline-run:{run_id}",
        email=True,
    )
    db.commit()
    return item


def reconcile_stale_sending(db: Session) -> int:
    """Move stale employer-email sends to uncertain; never resend automatically."""
    cutoff = datetime.now(UTC) - timedelta(
        minutes=get_settings().email_sending_stale_minutes
    )
    apps = db.scalars(
        select(Application).where(
            Application.email_status == EmailStatus.SENDING,
            (
                (Application.email_sending_started_at.is_not(None))
                & (Application.email_sending_started_at <= cutoff)
            ) | (
                Application.email_sending_started_at.is_(None)
                & (Application.updated_at <= cutoff)
            ),
        )
    ).all()
    for app in apps:
        app.email_status = EmailStatus.UNCERTAIN
        app.email_error = (
            "The send operation stopped without a confirmed result. Check the sent folder "
            "using the stored Message-ID before choosing Mark as sent or Retry send."
        )
        from app.services.common import log_event
        log_event(db, app.id, "employer_email_uncertain", app.email_error)
    db.commit()
    return len(apps)


def notify_new_matches(db: Session) -> dict:
    s = get_settings()
    jobs = db.scalars(
        select(Job).where(
            Job.status == JobStatus.MATCHED,
            Job.match_score >= s.prepare_threshold,
        ).order_by(Job.id)
    ).all()
    created: list[Notification] = []
    lines: list[str] = []
    for j in jobs:
        n = notify(
            db, "new_match", f"New match: {j.title} at {j.company} ({j.match_score:.0f})",
            j.explanation or "", job_id=j.id, dedupe_key=f"match:{j.id}",
        )
        if n:
            n.email_requested = True
            created.append(n)
            lines.append(
                f"- {j.title} @ {j.company}: {j.match_score:.0f}/100, "
                f"CV: {j.selected_cv_label or 'n/a'}\\n  {j.apply_url or j.url or ''}"
            )
    emailed = False
    if created:
        for item in created:
            item.email_attempts += 1
        if send_email(
            f"[ApplyPilot] {len(created)} new matching job(s)",
            "\\n".join(lines),
        ):
            for item in created:
                item.emailed = True
                item.email_requested = False
                item.email_error = None
            emailed = True
        else:
            for item in created:
                item.email_error = "Digest delivery failed; queued for individual retry."
    db.commit()
    return {"new_match_notifications": len(created), "digest_emailed": emailed}


def notify_follow_ups(db: Session) -> dict:
    now = datetime.now(UTC)
    apps = db.scalars(
        select(Application).where(
            Application.status.in_([AppStatus.SUBMITTED, AppStatus.INTERVIEW]),
            Application.follow_up_at.is_not(None),
            Application.follow_up_at <= now,
        )
    ).all()
    created = 0
    for a in apps:
        n = notify(
            db, "follow_up", f"Follow up: {a.job.title} at {a.job.company}",
            f"Your follow-up for this application is due. Status: {a.status}.",
            job_id=a.job_id, application_id=a.id,
            dedupe_key=f"followup:{a.id}:{a.follow_up_at.date().isoformat()}",
            email=True, defer_email=True,
        )
        created += 1 if n else 0
    db.commit()
    return {"follow_up_notifications": created}


def notify_prepared_applications(db: Session) -> dict:
    """Notify the candidate when application drafts are ready for human review."""
    apps = db.scalars(
        select(Application)
        .where(
            Application.status == AppStatus.PREPARED,
            Application.review_status == ReviewStatus.DRAFT,
        )
        .order_by(Application.id)
    ).all()

    created = 0

    for app in apps:
        job = app.job
        message = (
            f"Application #{app.id}: {job.title} at {job.company}.\n\n"
            "Your draft application materials are ready for review in ApplyPilot. "
            "Check the CV, cover letter, email draft, answers, and any grounding "
            "warnings before approving.\n\n"
            "No application has been submitted. Approval does not submit it; "
            "you must still open the employer's application page and submit "
            "manually."
        )

        notification = notify(
            db,
            "application_ready",
            f"Draft ready for review: {job.title} at {job.company}",
            message,
            job_id=app.job_id,
            application_id=app.id,
            dedupe_key=f"application_ready:{app.id}",
            email=True,
            defer_email=True,
        )

        if notification:
            created += 1

    db.commit()
    return {"prepared_application_notifications": created}
