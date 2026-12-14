-- Backup first. Existing question versions deliberately retain NULL (unclassified).
BEGIN;
SET LOCAL search_path = gre, public;
ALTER TABLE question_version ADD COLUMN IF NOT EXISTS difficulty INTEGER;
DO $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conrelid = 'question_version'::regclass
                   AND conname = 'question_version_difficulty_range') THEN
        ALTER TABLE question_version ADD CONSTRAINT question_version_difficulty_range
            CHECK (difficulty IS NULL OR difficulty BETWEEN 1 AND 5);
    END IF;
END $$;
COMMIT;
-- Rollback after exporting new classifications:
-- ALTER TABLE gre.question_version DROP CONSTRAINT question_version_difficulty_range;
-- ALTER TABLE gre.question_version DROP COLUMN difficulty;
