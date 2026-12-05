# \backend\app\schemas.py


from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field


class ORM(BaseModel):
    model_config = ConfigDict(from_attributes=True)


# ---------- Profile ----------
class ProfileIn(BaseModel):
    full_name: str = ""
    email: str = ""
    phone: str = ""
    location: str = "Sri Lanka"
    summary: str = ""
    skills: list[str] = Field(default_factory=list)
    qualifications: list[str] = Field(default_factory=list)
    verified_facts: list[str] = Field(default_factory=list)
    experience_years: float | None = None
    experience_tolerance_years: float = 2.0
    max_required_experience_years: float | None = None
    target_titles: list[str] = Field(default_factory=list)
    target_skills: list[str] = Field(default_factory=list)
    excluded_title_keywords: list[str] = Field(default_factory=list)


class ProfileOut(ProfileIn, ORM):
    id: int
    updated_at: datetime


# ---------- CVs ----------
class CvOut(ORM):
    id: int
    label: str
    filename: str
    content_type: str
    size_bytes: int
    skills: list[str]
    is_active: bool
    created_at: datetime


class CvUpdate(BaseModel):
    label: str | None = None
    is_active: bool | None = None


# ---------- Jobs ----------
class IngestItem(BaseModel):
    source: str
    external_id: str | None = None
    title: str
    company: str = ""
    location: str = ""
    remote: bool | None = None
    description: str = ""
    url: str | None = None
    apply_url: str | None = None
    posted_at: datetime | None = None
    location_restrictions: list[str] = Field(default_factory=list)
    raw: dict[str, Any] | None = None


class IngestRequest(BaseModel):
    jobs: list[IngestItem] = Field(default_factory=list)


class ManualJobIn(BaseModel):
    title: str
    company: str = ""
    description: str = Field(
        min_length=20,
        description="Paste the full job text / LinkedIn post text",
    )
    url: str | None = None
    apply_url: str | None = None
    location: str = ""
    remote: bool | None = None
    run_pipeline: bool = True


class JobOut(ORM):
    id: int
    source: str
    title: str
    company: str
    location: str
    remote: bool | None
    url: str | None
    apply_url: str | None
    posted_at: datetime | None
    status: str
    location_restrictions: list[str]
    requirements: dict[str, Any] | None
    eligibility: dict[str, Any] | None
    filter_reason: str | None
    match_score: float | None
    match_breakdown: dict[str, Any] | None
    skill_gaps: dict[str, Any] | None
    explanation: str | None
    selected_cv_id: int | None
    selected_cv_label: str | None
    cv_selection_reason: str | None
    created_at: datetime


class JobDetail(JobOut):
    description: str
    cv_selection: list[dict[str, Any]] | None


class JobList(BaseModel):
    total: int
    items: list[JobOut]


class CvOverride(BaseModel):
    cv_id: int


# ---------- Applications ----------
class ApplicationOut(ORM):
    id: int
    job_id: int
    job_title: str
    company: str
    cv_id: int | None
    cv_label: str | None
    status: str
    review_status: str
    cover_letter: str
    email_subject: str
    email_body: str
    answers: list[dict[str, str]]
    grounding_warnings: list[str]
    approved_at: datetime | None
    submitted_at: datetime | None
    follow_up_at: datetime | None
    notes: str

    # Email sending fields
    recipient_email: str
    suggested_recipients: list[str]
    email_status: str
    email_sent_at: datetime | None
    email_error: str | None
    email_attempts: int
    email_message_id: str | None

    created_at: datetime
    updated_at: datetime


class EventOut(ORM):
    id: int
    event_type: str
    detail: str | None
    created_at: datetime


class PrepareRequest(BaseModel):
    job_id: int
    questions: list[str] = Field(default_factory=list)
    cv_id: int | None = None


class AnswersRequest(BaseModel):
    questions: list[str] = Field(min_length=1)


class MaterialsUpdate(BaseModel):
    cover_letter: str | None = None
    email_subject: str | None = None
    email_body: str | None = None
    answers: list[dict[str, str]] | None = None


class ApproveRequest(BaseModel):
    acknowledge_warnings: bool = False
    send_email: bool = False


class RecipientUpdate(BaseModel):
    recipient_email: str = ""


class StatusUpdate(BaseModel):
    status: Literal["interview", "offer", "rejected", "withdrawn"]
    note: str | None = None


class TrackingUpdate(BaseModel):
    follow_up_at: datetime | None = None
    notes: str | None = None


# ---------- Notifications ----------
class NotificationOut(ORM):
    id: int
    kind: str
    title: str
    message: str
    job_id: int | None
    application_id: int | None
    is_read: bool
    emailed: bool
    created_at: datetime


# ---------- Pipeline automation ----------
class PipelineRunStart(BaseModel):
    trigger: Literal["scheduled", "manual"] = "manual"


class PipelineSettingsUpdate(BaseModel):
    enabled: bool | None = None
    interval_minutes: int | None = Field(default=None, ge=15, le=10080)


class PipelineEmailResolve(BaseModel):
    action: Literal["mark_sent", "retry"]


class PipelineRetryRequest(BaseModel):
    stage: Literal["process", "match", "prepare"] | None = None
