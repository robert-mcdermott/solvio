-- Apply after migration 0029 and cohort_assessments.sql as the migration owner.
BEGIN;
SET LOCAL search_path = pg_catalog, public, pg_temp;
REVOKE ALL ON solvio_screeningconflictreview FROM PUBLIC, solvio_web, solvio_worker;
GRANT SELECT, INSERT, DELETE ON solvio_screeningconflictreview TO solvio_web;
ALTER TABLE solvio_screeningconflictreview ENABLE ROW LEVEL SECURITY;
ALTER TABLE solvio_screeningconflictreview FORCE ROW LEVEL SECURITY;
CREATE POLICY conflict_read ON solvio_screeningconflictreview FOR SELECT TO solvio_web
  USING (EXISTS (SELECT FROM solvio_project p WHERE p.id=project_id AND p.lab_id IS NOT NULL
    AND solvio_project_role(p.id,p.lab_id,p.owner_id) IN ('owner','editor')));
CREATE POLICY conflict_add ON solvio_screeningconflictreview FOR INSERT TO solvio_web
  WITH CHECK (EXISTS (SELECT FROM solvio_project p WHERE p.id=project_id AND p.lab_id IS NOT NULL
    AND solvio_project_role(p.id,p.lab_id,p.owner_id) IN ('owner','editor')));
CREATE POLICY conflict_remove ON solvio_screeningconflictreview FOR DELETE TO solvio_web
  USING (EXISTS (SELECT FROM solvio_project p WHERE p.id=project_id AND p.lab_id IS NOT NULL
    AND solvio_project_role(p.id,p.lab_id,p.owner_id)='owner'));
COMMIT;
