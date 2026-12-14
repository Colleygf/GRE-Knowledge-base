-- Back up first. Labels are private metadata; they do not rewrite fixed content.
BEGIN;
CREATE TABLE gre.document_labels (
 document_id uuid PRIMARY KEY REFERENCES gre.source_document(id),
 labels jsonb NOT NULL DEFAULT '{}'::jsonb CHECK(jsonb_typeof(labels)='object')
);
COMMIT;
-- Rollback after exporting labels: DROP TABLE gre.document_labels;
