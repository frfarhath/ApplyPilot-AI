# \backend\app\models.py


import re
from datetime import datetime, timezone

from sqlalchemy import (
    JSON,
    Boolean,
    DateTime,
    Float,
    ForeignKey,
    Integer,
    String,
    Text,
    UniqueConstraint,
    CheckConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


class JobStatus:
    RAW = "raw"
    PROCESSED = "processed"
    FILTERED_OUT = "filtered_out"
    MATCHED = "matched"
    DUPLICATE = "duplicate"
    DISMISSED = "dismissed"


class AppStatus:
    SAVED = "saved"
    PREPARED = "prepared"
    SUBMITTED = "submitted"
    INTERVIEW = "interview"
    OFFER = "offer"
    REJECTED = "rejected"
    WITHDRAWN = "withdrawn"

    POST_SUBMIT = {
        SUBMITTED,
        INTERVIEW,
        OFFER,
        REJECTED,
        WITHDRAWN,
    }


class ReviewStatus:
    NONE = "none"
    DRAFT = "draft"
    APPROVED = "approved"
    REJECTED = "rejected"


class EmailStatus:
    NONE = "none"
    SENDING = "sending"
    SENT = "sent"
    FAILED = "failed"
    UNCERTAIN = "uncertain"


class CandidateProfile(Base):
    """Single-row table holding the verified facts the LLM may use."""

    __tablename__ = "candidate_profile"

    id: Mapped[int] = mapped_column(primary_key=True)
    full_name: Mapped[str] = mapped_column(String(200), default="")
    email: Mapped[str] = mapped_column(String(200), default="")
    phone: Mapped[str] = mapped_column(String(50), default="")
    location: Mapped[str] = mapped_column(
        String(200),
        default="Sri Lanka",
    )
    summary: Mapped[str] = mapped_column(Text, default="")
    skills: Mapped[list] = mapped_column(JSON, default=list)
    qualifications: Mapped[list] = mapped_column(JSON, default=list)
    verified_facts: Mapped[list] = mapped_column(JSON, default=list)
    experience_years: Mapped[float | None] = mapped_column(
        Float,
        nullable=True,
    )
    experience_tolerance_years: Mapped[float] = mapped_column(
        Float,
        default=2.0,
    )
    max_required_experience_years: Mapped[float | None] = mapped_column(
        Float,
        nullable=True,
    )
    target_titles: Mapped[list] = mapped_column(JSON, default=list)
    target_skills: Mapped[list] = mapped_column(JSON, default=list)
    excluded_title_keywords: Mapped[list] = mapped_column(
        JSON,
        default=list,
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=utcnow,
        onupdate=utcnow,
    )


class Cv(Base):
    __tablename__ = "cvs"

    id: Mapped[int] = mapped_column(primary_key=True)
    label: Mapped[str] = mapped_column(String(200))
    filename: Mapped[str] = mapped_column(String(300))
    stored_path: Mapped[str] = mapped_column(String(500))
    content_type: Mapped[str] = mapped_column(String(100))
    size_bytes: Mapped[int] = mapped_column(Integer)
    text_content: Mapped[str] = mapped_column(Text)
    skills: Mapped[list] = mapped_column(JSON, default=list)
    embedding: Mapped[list | None] = mapped_column(
        JSON,
        nullable=True,
    )
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=utcnow,
    )


class Job(Base):
    __tablename__ = "jobs"
    __table_args__ = (
        UniqueConstraint(
            "source",
            "external_id",
            name="uq_job_source_external",
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    source: Mapped[str] = mapped_column(String(50), index=True)
    external_id: Mapped[str | None] = mapped_column(
        String(500),
        nullable=True,
    )
    title: Mapped[str] = mapped_column(String(300))
    company: Mapped[str] = mapped_column(String(300), default="")
    location: Mapped[str] = mapped_column(String(300), default="")
    remote: Mapped[bool | None] = mapped_column(
        Boolean,
        nullable=True,
    )
    description: Mapped[str] = mapped_column(Text, default="")
    url: Mapped[str | None] = mapped_column(
        String(1000),
        nullable=True,
    )
    apply_url: Mapped[str | None] = mapped_column(
        String(1000),
        nullable=True,
    )
    canonical_url: Mapped[str | None] = mapped_column(
        String(1000),
        nullable=True,
        index=True,
    )
    posted_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )
    location_restrictions: Mapped[list] = mapped_column(
        JSON,
        default=list,
    )
    raw_payload: Mapped[dict | None] = mapped_column(
        JSON,
        nullable=True,
    )

    dedupe_key: Mapped[str | None] = mapped_column(
        String(64),
        nullable=True,
        index=True,
    )
    duplicate_of_id: Mapped[int | None] = mapped_column(
        Integer,
        nullable=True,
    )
    status: Mapped[str] = mapped_column(
        String(30),
        default=JobStatus.RAW,
        index=True,
    )
    pipeline_stage: Mapped[str | None] = mapped_column(String(20), nullable=True)
    pipeline_attempts: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    pipeline_error: Mapped[str | None] = mapped_column(Text, nullable=True)
    pipeline_retry_after: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    pipeline_failed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )

    requirements: Mapped[dict | None] = mapped_column(
        JSON,
        nullable=True,
    )
    eligibility: Mapped[dict | None] = mapped_column(
        JSON,
        nullable=True,
    )
    filter_reason: Mapped[str | None] = mapped_column(
        Text,
        nullable=True,
    )

    match_score: Mapped[float | None] = mapped_column(
        Float,
        nullable=True,
        index=True,
    )
    match_breakdown: Mapped[dict | None] = mapped_column(
        JSON,
        nullable=True,
    )
    skill_gaps: Mapped[dict | None] = mapped_column(
        JSON,
        nullable=True,
    )
    explanation: Mapped[str | None] = mapped_column(
        Text,
        nullable=True,
    )

    selected_cv_id: Mapped[int | None] = mapped_column(
        ForeignKey("cvs.id", ondelete="SET NULL"),
        nullable=True,
    )
    cv_selection: Mapped[list | None] = mapped_column(
        JSON,
        nullable=True,
    )
    cv_selection_reason: Mapped[str | None] = mapped_column(
        Text,
        nullable=True,
    )

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=utcnow,
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=utcnow,
        onupdate=utcnow,
    )

    selected_cv: Mapped["Cv | None"] = relationship(
        foreign_keys=[selected_cv_id],
    )

    @property
    def selected_cv_label(self) -> str | None:
        return self.selected_cv.label if self.selected_cv else None


class Application(Base):
    __tablename__ = "applications"

    id: Mapped[int] = mapped_column(primary_key=True)
    job_id: Mapped[int] = mapped_column(
        ForeignKey("jobs.id", ondelete="CASCADE"),
        unique=True,
    )
    cv_id: Mapped[int | None] = mapped_column(
        ForeignKey("cvs.id", ondelete="SET NULL"),
        nullable=True,
    )
    status: Mapped[str] = mapped_column(
        String(30),
        default=AppStatus.SAVED,
        index=True,
    )
    review_status: Mapped[str] = mapped_column(
        String(30),
        default=ReviewStatus.NONE,
    )

    cover_letter: Mapped[str] = mapped_column(Text, default="")
    email_subject: Mapped[str] = mapped_column(
        String(300),
        default="",
    )
    email_body: Mapped[str] = mapped_column(Text, default="")
    answers: Mapped[list] = mapped_column(JSON, default=list)
    grounding_warnings: Mapped[list] = mapped_column(
        JSON,
        default=list,
    )

    approved_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )
    submitted_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )
    follow_up_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )
    notes: Mapped[str] = mapped_column(Text, default="")

    # --- Email sending fields ---
    recipient_email: Mapped[str] = mapped_column(
        String(320),
        default="",
    )
    email_status: Mapped[str] = mapped_column(
        String(20),
        default=EmailStatus.NONE,
    )
    email_sent_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )
    email_error: Mapped[str | None] = mapped_column(
        Text,
        nullable=True,
    )
    email_message_id: Mapped[str | None] = mapped_column(
        String(300),
        nullable=True,
    )
    email_attempts: Mapped[int] = mapped_column(
        Integer,
        default=0,
    )
    email_sending_started_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=utcnow,
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=utcnow,
        onupdate=utcnow,
    )

    job: Mapped["Job"] = relationship()
    cv: Mapped["Cv | None"] = relationship()

    events: Mapped[list["ApplicationEvent"]] = relationship(
        back_populates="application",
        cascade="all, delete-orphan",
        order_by="ApplicationEvent.id",
    )

    @property
    def job_title(self) -> str:
        return self.job.title

    @property
    def company(self) -> str:
        return self.job.company

    @property
    def cv_label(self) -> str | None:
        return self.cv.label if self.cv else None

    @property
    def suggested_recipients(self) -> list[str]:
        """Addresses found in the posting. Suggestions only - the user must confirm one."""
        found = re.findall(
            r"[A-Za-z0-9._%+\-]+@[A-Za-z0-9\-]+"
            r"(?:\.[A-Za-z0-9\-]+)*\.[A-Za-z]{2,}",
            self.job.description or "",
        )

        out: list[str] = []

        for email in (address.lower() for address in found):
            if any(
                term in email
                for term in (
                    "noreply",
                    "no-reply",
                    "donotreply",
                    "do-not-reply",
                )
            ):
                continue

            if email in out:
                continue

            out.append(email)

        return out[:5]


class ApplicationEvent(Base):
    __tablename__ = "application_events"

    id: Mapped[int] = mapped_column(primary_key=True)
    application_id: Mapped[int] = mapped_column(
        ForeignKey("applications.id", ondelete="CASCADE"),
        index=True,
    )
    event_type: Mapped[str] = mapped_column(String(50))
    detail: Mapped[str | None] = mapped_column(
        Text,
        nullable=True,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=utcnow,
    )

    application: Mapped["Application"] = relationship(
        back_populates="events",
    )


class Notification(Base):
    __tablename__ = "notifications"

    id: Mapped[int] = mapped_column(primary_key=True)
    kind: Mapped[str] = mapped_column(String(50))
    title: Mapped[str] = mapped_column(String(300))
    message: Mapped[str] = mapped_column(Text, default="")
    job_id: Mapped[int | None] = mapped_column(
        Integer,
        nullable=True,
    )
    application_id: Mapped[int | None] = mapped_column(
        Integer,
        nullable=True,
    )
    dedupe_key: Mapped[str | None] = mapped_column(
        String(200),
        nullable=True,
        unique=True,
    )
    is_read: Mapped[bool] = mapped_column(
        Boolean,
        default=False,
    )
    emailed: Mapped[bool] = mapped_column(
        Boolean,
        default=False,
    )
    email_requested: Mapped[bool] = mapped_column(
        Boolean, default=False, nullable=False
    )
    email_attempts: Mapped[int] = mapped_column(
        Integer, default=0, nullable=False
    )
    email_error: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=utcnow,
    )


class PipelineSettings(Base):
    __tablename__ = "pipeline_settings"
    __table_args__ = (
        CheckConstraint("id = 1", name="ck_pipeline_settings_singleton"),
        CheckConstraint(
            "interval_minutes BETWEEN 15 AND 10080",
            name="ck_pipeline_settings_interval",
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, default=1)
    enabled: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    interval_minutes: Mapped[int] = mapped_column(Integer, default=360, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, onupdate=utcnow
    )


class PipelineRun(Base):
    __tablename__ = "pipeline_runs"
    __table_args__ = (
        UniqueConstraint("active_slot", name="uq_pipeline_runs_active_slot"),
        CheckConstraint(
            "status IN ('running','success','partial','failed','abandoned')",
            name="ck_pipeline_runs_status",
        ),
        CheckConstraint(
            "(status = 'running') = (active_slot IS NOT NULL)",
            name="ck_pipeline_runs_active_slot_status",
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    trigger: Mapped[str] = mapped_column(String(20), nullable=False)
    status: Mapped[str] = mapped_column(String(20), default="running", nullable=False)
    active_slot: Mapped[int | None] = mapped_column(Integer, nullable=True)
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    lease_expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    summary: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    error: Mapped[str | None] = mapped_column(Text, nullable=True)

    stages: Mapped[list["PipelineStageRun"]] = relationship(
        back_populates="run", cascade="all, delete-orphan", order_by="PipelineStageRun.id"
    )


class PipelineStageRun(Base):
    __tablename__ = "pipeline_stage_runs"
    __table_args__ = (
        UniqueConstraint("lock_key", name="uq_pipeline_stage_runs_lock_key"),
        CheckConstraint(
            "stage IN ('discover','process','match','prepare','notify')",
            name="ck_pipeline_stage_runs_stage",
        ),
        CheckConstraint(
            "status IN ('running','success','partial','failed','abandoned')",
            name="ck_pipeline_stage_runs_status",
        ),
        CheckConstraint(
            "(status = 'running') = (lock_key IS NOT NULL)",
            name="ck_pipeline_stage_runs_lock_status",
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    run_id: Mapped[int | None] = mapped_column(
        ForeignKey("pipeline_runs.id", ondelete="CASCADE"), nullable=True, index=True
    )
    stage: Mapped[str] = mapped_column(String(20), nullable=False)
    trigger: Mapped[str] = mapped_column(String(20), nullable=False)
    status: Mapped[str] = mapped_column(String(20), default="running", nullable=False)
    lock_key: Mapped[str | None] = mapped_column(String(20), nullable=True)
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    lease_expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    counters: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    error: Mapped[str | None] = mapped_column(Text, nullable=True)
    has_more: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)

    run: Mapped["PipelineRun | None"] = relationship(back_populates="stages")
