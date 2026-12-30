-- Optional restricted profile, after migration 0052 and generated_code.sql.
-- A study record is about generated programs, which this profile doesn't offer.
-- Django still looks for records when it deletes a project or an account. Row
-- security without a policy hides every row.
BEGIN;
SET LOCAL search_path = pg_catalog, public, pg_temp;
REVOKE ALL ON solvio_studyrecord FROM PUBLIC, solvio_web, solvio_worker;
ALTER TABLE solvio_studyrecord ENABLE ROW LEVEL SECURITY;
GRANT SELECT (id, owner_id, project_id), DELETE ON solvio_studyrecord TO solvio_web;
COMMIT;
