-- Optional restricted profile, after migration 0050 and study_releases.sql.
-- Solvio doesn't offer generated code on this profile. Django still looks for its
-- records when an account or a chat is deleted. Allow those queries. Row security
-- without a policy hides every row, so programs, files and results stay unreadable.
BEGIN;
SET LOCAL search_path = pg_catalog, public, pg_temp;
REVOKE ALL ON solvio_preference, solvio_codeinput, solvio_coderun, solvio_labmethod
  FROM PUBLIC, solvio_web, solvio_worker;
ALTER TABLE solvio_preference ENABLE ROW LEVEL SECURITY;
ALTER TABLE solvio_codeinput ENABLE ROW LEVEL SECURITY;
ALTER TABLE solvio_coderun ENABLE ROW LEVEL SECURITY;
ALTER TABLE solvio_labmethod ENABLE ROW LEVEL SECURITY;
GRANT SELECT (user_id), DELETE ON solvio_preference TO solvio_web;
GRANT SELECT (id, owner_id, lab_id), DELETE ON solvio_codeinput TO solvio_web;
GRANT SELECT (id, turn_id, author_id, lab_id), UPDATE (turn_id) ON solvio_coderun TO solvio_web;
GRANT SELECT (id, author_id, reviewer_id, lab_id, replaces_id), UPDATE (author_id, reviewer_id)
  ON solvio_labmethod TO solvio_web;
COMMIT;
