-- Apply once after 01_schema.sql. Keep task identity when a task carries over.
BEGIN;
CREATE TABLE gre.review_allocation (
  user_id uuid NOT NULL,
  plan_id uuid NOT NULL,
  task_id uuid NOT NULL,
  PRIMARY KEY (plan_id, task_id),
  FOREIGN KEY (plan_id, user_id) REFERENCES gre.review_plan(id, user_id),
  FOREIGN KEY (task_id, user_id) REFERENCES gre.review_task(id, user_id)
);
CREATE INDEX review_allocation_task ON gre.review_allocation(task_id);
INSERT INTO gre.review_allocation(user_id, plan_id, task_id)
SELECT user_id, plan_id, id FROM gre.review_task WHERE question_version_id IS NOT NULL;
CREATE UNIQUE INDEX review_result_unique_attempt ON gre.review_result(attempt_id)
WHERE attempt_id IS NOT NULL;
COMMIT;
