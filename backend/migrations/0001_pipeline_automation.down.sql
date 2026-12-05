-- \backend\migrations\0001_pipeline_automation.down.sql
-- Removes only the additions introduced by migration 0001.
DROP INDEX IF EXISTS ix_notifications_email_pending;
ALTER TABLE notifications
    DROP COLUMN IF EXISTS email_requested,
    DROP COLUMN IF EXISTS email_attempts,
    DROP COLUMN IF EXISTS email_error;

ALTER TABLE applications
    DROP COLUMN IF EXISTS email_sending_started_at;

DROP INDEX IF EXISTS ix_jobs_pipeline_queue;
ALTER TABLE jobs
    DROP COLUMN IF EXISTS pipeline_stage,
    DROP COLUMN IF EXISTS pipeline_attempts,
    DROP COLUMN IF EXISTS pipeline_error,
    DROP COLUMN IF EXISTS pipeline_retry_after,
    DROP COLUMN IF EXISTS pipeline_failed_at;

DROP TABLE IF EXISTS pipeline_stage_runs;
DROP TABLE IF EXISTS pipeline_runs;
DROP TABLE IF EXISTS pipeline_settings;

DELETE FROM schema_migrations WHERE version = '0001';
