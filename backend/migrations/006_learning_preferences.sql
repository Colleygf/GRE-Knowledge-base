-- Back up the database before applying; never rerun 01_schema.sql on an existing database.
BEGIN;
SET LOCAL search_path = gre, public;
CREATE TABLE IF NOT EXISTS learner_preferences (
    user_id UUID PRIMARY KEY REFERENCES user_profile(id),
    target_score INTEGER CHECK (target_score IS NULL OR target_score BETWEEN 260 AND 340),
    weak_points VARCHAR(1000) NOT NULL DEFAULT '',
    updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
COMMIT;
-- Rollback only after exporting these private preferences: DROP TABLE learner_preferences;
-- No historical attempts, review allocations, or profiles are rewritten.
