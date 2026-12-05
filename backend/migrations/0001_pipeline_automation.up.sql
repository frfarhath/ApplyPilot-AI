-- \backend\migrations\0001_pipeline_automation.up.sql
-- Additive ApplyPilot pipeline automation schema.
CREATE TABLE IF NOT EXISTS schema_migrations (
    version VARCHAR(50) PRIMARY KEY,
    description TEXT NOT NULL,
    applied_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS pipeline_settings (
    id INTEGER PRIMARY KEY CHECK (id = 1),
    enabled BOOLEAN NOT NULL DEFAULT FALSE,
    interval_minutes INTEGER NOT NULL DEFAULT 360
        CHECK (interval_minutes BETWEEN 15 AND 10080),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
INSERT INTO pipeline_settings (id) VALUES (1) ON CONFLICT (id) DO NOTHING;

CREATE TABLE IF NOT EXISTS pipeline_runs (
    id SERIAL PRIMARY KEY,
    trigger VARCHAR(20) NOT NULL CHECK (trigger IN ('scheduled', 'manual')),
    status VARCHAR(20) NOT NULL
        CHECK (status IN ('running', 'success', 'partial', 'failed', 'abandoned')),
    active_slot INTEGER UNIQUE CHECK (active_slot = 1),
    started_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    finished_at TIMESTAMPTZ,
    lease_expires_at TIMESTAMPTZ NOT NULL,
    summary JSON,
    error TEXT,
    CHECK ((status = 'running') = (active_slot IS NOT NULL))
);
CREATE INDEX IF NOT EXISTS ix_pipeline_runs_started
    ON pipeline_runs (started_at DESC);
CREATE INDEX IF NOT EXISTS ix_pipeline_runs_trigger_started
    ON pipeline_runs (trigger, started_at DESC);

CREATE TABLE IF NOT EXISTS pipeline_stage_runs (
    id SERIAL PRIMARY KEY,
    run_id INTEGER REFERENCES pipeline_runs(id) ON DELETE CASCADE,
    stage VARCHAR(20) NOT NULL
        CHECK (stage IN ('discover', 'process', 'match', 'prepare', 'notify')),
    trigger VARCHAR(20) NOT NULL CHECK (trigger IN ('scheduled', 'manual')),
    status VARCHAR(20) NOT NULL
        CHECK (status IN ('running', 'success', 'partial', 'failed', 'abandoned')),
    lock_key VARCHAR(20) UNIQUE,
    started_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    finished_at TIMESTAMPTZ,
    lease_expires_at TIMESTAMPTZ NOT NULL,
    counters JSON,
    error TEXT,
    has_more BOOLEAN NOT NULL DEFAULT FALSE,
    CHECK ((status = 'running') = (lock_key IS NOT NULL))
);
CREATE INDEX IF NOT EXISTS ix_pipeline_stage_runs_run_stage
    ON pipeline_stage_runs (run_id, stage);
CREATE INDEX IF NOT EXISTS ix_pipeline_stage_runs_started
    ON pipeline_stage_runs (started_at DESC);

ALTER TABLE jobs
    ADD COLUMN IF NOT EXISTS pipeline_stage VARCHAR(20),
    ADD COLUMN IF NOT EXISTS pipeline_attempts INTEGER NOT NULL DEFAULT 0,
    ADD COLUMN IF NOT EXISTS pipeline_error TEXT,
    ADD COLUMN IF NOT EXISTS pipeline_retry_after TIMESTAMPTZ,
    ADD COLUMN IF NOT EXISTS pipeline_failed_at TIMESTAMPTZ;
CREATE INDEX IF NOT EXISTS ix_jobs_pipeline_queue
    ON jobs (status, pipeline_attempts, pipeline_retry_after);

ALTER TABLE notifications
    ADD COLUMN IF NOT EXISTS email_requested BOOLEAN NOT NULL DEFAULT FALSE,
    ADD COLUMN IF NOT EXISTS email_attempts INTEGER NOT NULL DEFAULT 0,
    ADD COLUMN IF NOT EXISTS email_error TEXT;
CREATE INDEX IF NOT EXISTS ix_notifications_email_pending
    ON notifications (id) WHERE email_requested AND NOT emailed;

ALTER TABLE applications
    ADD COLUMN IF NOT EXISTS email_sending_started_at TIMESTAMPTZ;

INSERT INTO schema_migrations (version, description)
VALUES ('0001', 'pipeline automation')
ON CONFLICT (version) DO NOTHING;
