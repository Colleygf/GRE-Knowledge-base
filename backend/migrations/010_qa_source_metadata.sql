BEGIN;
ALTER TABLE gre.qa_scope ADD COLUMN source_title text, ADD COLUMN source_ref text;
ALTER TABLE gre.error_analysis ADD COLUMN disposition_reason text;
ALTER TABLE gre.source_document ADD COLUMN metadata_history jsonb NOT NULL DEFAULT '[]'::jsonb;
-- Historical metadata was not recorded before this migration. Freeze what is available now.
UPDATE gre.qa_scope AS scope
SET source_title = document.title, source_ref = document.source_ref
FROM gre.document_version AS version
JOIN gre.source_document AS document ON document.id = version.document_id
WHERE scope.document_version_id = version.id;
COMMIT;
