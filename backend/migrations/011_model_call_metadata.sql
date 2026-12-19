BEGIN;
ALTER TABLE gre.runtime_quota_reservation
    ADD COLUMN call_metadata jsonb,
    ADD CONSTRAINT runtime_quota_call_metadata_object
        CHECK (call_metadata IS NULL OR jsonb_typeof(call_metadata) = 'object');
COMMIT;
