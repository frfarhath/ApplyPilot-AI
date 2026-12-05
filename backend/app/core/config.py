# \backend\app\core\config.py

# backend/app/core/config.py
from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


def split_csv(value: str) -> list[str]:
    return [v.strip() for v in value.split(",") if v.strip()]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    database_url: str = "postgresql+psycopg://applypilot:applypilot@localhost:5432/applypilot"
    api_key: str = ""
    cors_origins: str = "http://localhost:5173"

    ollama_base_url: str = "http://localhost:11434"
    ollama_model: str = "llama3.1:8b"
    ollama_embed_model: str = "nomic-embed-text"
    ollama_timeout_seconds: int = 300

    cv_storage_dir: str = "./data/cvs"
    max_cv_size_mb: int = 10

    candidate_country: str = "Sri Lanka"
    match_threshold: float = 60.0
    prepare_threshold: float = 70.0
    follow_up_days: int = 7
    title_match_threshold: float = 0.6

    # Weighted match score (normalised at runtime, so they need not sum to 1)
    weight_skills: float = 0.50
    weight_title: float = 0.20
    weight_experience: float = 0.15
    weight_qualifications: float = 0.15

    http_user_agent: str = "ApplyPilotAI/0.1 (personal job-search assistant)"
    himalayas_max_jobs: int = 100
    greenhouse_boards: str = ""
    lever_companies: str = ""
    rss_feeds: str = ""

    smtp_host: str = ""
    smtp_port: int = 1025
    smtp_username: str = ""
    smtp_password: str = ""
    smtp_use_tls: bool = False
    smtp_from: str = "applypilot@localhost"
    notify_email_to: str = ""

    employer_email_enabled: bool = False   # master switch for emailing employers
    employer_email_from: str = ""          # optional; falls back to SMTP_USERNAME (if an address), then SMTP_FROM

    # Pipeline automation (the database settings row is authoritative).
    automation_default_interval_minutes: int = 360
    automation_interval_slack_minutes: int = 5
    automation_max_job_attempts: int = 3
    automation_backoff_base_minutes: int = 15
    automation_backoff_max_minutes: int = 360
    automation_stage_time_budget_seconds: int = 120
    automation_max_stage_calls_per_run: int = 10
    automation_run_lease_minutes: int = 60
    automation_stage_lease_minutes: int = 30
    automation_history_retention_days: int = 90
    email_sending_stale_minutes: int = 15
    notify_email_max_attempts: int = 3

    @property
    def cors_origin_list(self) -> list[str]:
        return split_csv(self.cors_origins)


@lru_cache
def get_settings() -> Settings:
    return Settings()
