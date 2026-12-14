-- Apply once after migration 0028 and screening_batches.sql as the migration owner.
BEGIN;
SET LOCAL search_path = pg_catalog, public, pg_temp;
REVOKE ALL ON solvio_cohortassessment FROM PUBLIC, solvio_web, solvio_worker;
GRANT SELECT, INSERT, DELETE ON solvio_cohortassessment TO solvio_web;
ALTER TABLE solvio_cohortassessment ENABLE ROW LEVEL SECURITY;
ALTER TABLE solvio_cohortassessment FORCE ROW LEVEL SECURITY;
CREATE POLICY cohort_read ON solvio_cohortassessment FOR SELECT TO solvio_web
  USING (EXISTS (SELECT FROM solvio_project p WHERE p.id=project_id AND p.lab_id IS NOT NULL
    AND solvio_project_role(p.id,p.lab_id,p.owner_id) IN ('owner','editor')));
CREATE POLICY cohort_add ON solvio_cohortassessment FOR INSERT TO solvio_web
  WITH CHECK (EXISTS (SELECT FROM solvio_project p WHERE p.id=project_id AND p.lab_id IS NOT NULL
    AND solvio_project_role(p.id,p.lab_id,p.owner_id) IN ('owner','editor')));
-- The project owner's delete cascades through the Django collector.
CREATE POLICY cohort_remove ON solvio_cohortassessment FOR DELETE TO solvio_web
  USING (EXISTS (SELECT FROM solvio_project p WHERE p.id=project_id AND p.lab_id IS NOT NULL
    AND solvio_project_role(p.id,p.lab_id,p.owner_id)='owner'));
COMMIT;
