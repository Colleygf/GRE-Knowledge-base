BEGIN;
CREATE TABLE gre.review_reminder (
    user_id uuid NOT NULL REFERENCES gre.user_profile(id),
    business_date date NOT NULL,
    created_at timestamptz NOT NULL DEFAULT CURRENT_TIMESTAMP,
    PRIMARY KEY (user_id, business_date)
);
COMMIT;
