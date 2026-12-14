BEGIN;
SET search_path=gre,public;
CREATE TABLE content_workflow (
 id uuid PRIMARY KEY DEFAULT gen_random_uuid(), kind varchar(16) NOT NULL,
 target_id uuid NOT NULL, author_id uuid REFERENCES user_profile(id),
 state varchar(16) NOT NULL DEFAULT 'draft', revision integer NOT NULL DEFAULT 1 CHECK(revision>0),
 reviewer_id uuid REFERENCES user_profile(id), review_note varchar(500), reviewed_at timestamptz,
 updated_at timestamptz NOT NULL DEFAULT CURRENT_TIMESTAMP, created_at timestamptz NOT NULL DEFAULT CURRENT_TIMESTAMP,
 UNIQUE(kind,target_id), CHECK(kind IN ('source','vocabulary','question')),
 CHECK(state IN ('draft','submitted','approved','rejected','published','withdrawn'))
);
CREATE INDEX content_workflow_target_id_idx ON content_workflow(target_id);
ALTER TABLE config_version ALTER COLUMN actor_id DROP NOT NULL;
CREATE TABLE runtime_quota_reservation (
 id uuid PRIMARY KEY DEFAULT gen_random_uuid(), user_id uuid NOT NULL,
 feature varchar(8) NOT NULL CHECK(feature IN ('ai','qa')), request_key varchar(100) NOT NULL,
 usage_date date NOT NULL, created_at timestamptz NOT NULL DEFAULT CURRENT_TIMESTAMP,
 UNIQUE(user_id,feature,request_key)
);
CREATE INDEX runtime_quota_user_idx ON runtime_quota_reservation(user_id);
CREATE INDEX runtime_quota_day_idx ON runtime_quota_reservation(user_id,feature,usage_date);
COMMIT;
-- Recovery: first stop API/worker; restore the pre-004 pg_dump backup if any records
-- already exist. Empty-install rollback only: DROP TABLE gre.runtime_quota_reservation,
-- gre.content_workflow; audit_event and config_version are original tables, never drop them.
-- No existing source, question, answer history, role or demo review is rewritten.


