-- Original 01_schema.sql already contains data_job, deletion_ledger and audit_event.
-- Add only scheduling indexes; no existing data is rewritten.
BEGIN;
CREATE INDEX IF NOT EXISTS data_job_export_expiry ON gre.data_job(expires_at) WHERE kind='export';
CREATE INDEX IF NOT EXISTS deletion_ledger_pending ON gre.deletion_ledger(purge_deadline) WHERE purged_at IS NULL;
COMMIT;
-- Rollback: DROP INDEX IF EXISTS gre.data_job_export_expiry;
--           DROP INDEX IF EXISTS gre.deletion_ledger_pending;
-- Restore database and attachment snapshot into a NEW database/directory only;
-- run scripts/restore_data.py with the current external signed deletion journal
-- before exposing the restored application. Never restore the journal from an old DB backup.
