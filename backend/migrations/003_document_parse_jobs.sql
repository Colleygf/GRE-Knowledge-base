-- Apply once to an existing database after migration 002; never rerun 01_schema.sql.
BEGIN;
CREATE TABLE gre.document_parse_job (
  version_id uuid PRIMARY KEY REFERENCES gre.document_version(id),
  attempts integer NOT NULL DEFAULT 0 CHECK (attempts >= 0),
  available_at timestamptz NOT NULL DEFAULT CURRENT_TIMESTAMP,
  lease_until timestamptz,
  lease_token uuid,
  CHECK ((lease_until IS NULL) = (lease_token IS NULL))
);
CREATE INDEX document_parse_job_available ON gre.document_parse_job(available_at);
-- Existing TXT versions and their chunk IDs are unchanged. Recover only unfinished binary imports.
INSERT INTO gre.document_parse_job(version_id)
SELECT v.id FROM gre.document_version v JOIN gre.source_document d ON d.id=v.document_id
WHERE v.format IN ('pdf','docx') AND v.parse_status IN ('pending','running') AND d.status <> 'deleted';
UPDATE gre.document_version SET parse_status='pending'
WHERE id IN (SELECT version_id FROM gre.document_parse_job);
COMMIT;
-- Before applying, save and verify a database backup. To withdraw, stop every Worker,
-- restore the pre-migration backup into an isolated database, and verify it before switching.
-- Do not drop the job table while jobs or new uploads are in use.
