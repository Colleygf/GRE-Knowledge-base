-- Back up first. Existing task intervals are frozen to the rule used when they were generated.
BEGIN;
ALTER TABLE gre.review_task ADD COLUMN intervals_snapshot jsonb NOT NULL DEFAULT '[1,3,7,14,30]'::jsonb;
ALTER TABLE gre.review_task ADD CONSTRAINT review_interval_snapshot_array CHECK(jsonb_typeof(intervals_snapshot)='array' AND jsonb_array_length(intervals_snapshot)>0);
COMMIT;
-- Restore the pre-migration backup to a new database to roll back safely; do not erase completed results.
