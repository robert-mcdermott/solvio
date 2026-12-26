-- Restricted queue installations do not enable background library access.
-- Django still traverses watch relations during chat deletion and retention.
BEGIN;
REVOKE ALL ON solvio_studywatch FROM PUBLIC, solvio_worker, solvio_web;
ALTER TABLE solvio_studywatch ENABLE ROW LEVEL SECURITY;
ALTER TABLE solvio_studywatch FORCE ROW LEVEL SECURITY;
GRANT SELECT, DELETE ON solvio_studywatch TO solvio_web;
CREATE POLICY study_watch_cleanup ON solvio_studywatch FOR ALL TO solvio_web
  USING (EXISTS (SELECT FROM solvio_conversation c WHERE c.id=thread_id))
  WITH CHECK (false);
CREATE POLICY study_watch_internal ON solvio_studywatch FOR ALL TO CURRENT_USER
  USING (true) WITH CHECK (true);
-- Guest deletion also looks for dependencies on authors and library versions.
-- The restricted profile does not run lab computations. Permit the ORM's
-- dependency query with no visible rows and no access to results or inputs.
ALTER TABLE solvio_labcomputation ENABLE ROW LEVEL SECURITY;
GRANT SELECT (id, author_id, source_id, comparison_source_id, confirmation_source_id, discovery_run_id)
  ON solvio_labcomputation TO solvio_web;
COMMIT;
