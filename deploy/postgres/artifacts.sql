-- Apply as migration owner after Django migration 0019 and workspace.sql.
BEGIN;
SET LOCAL search_path = pg_catalog, public, pg_temp;
REVOKE ALL ON solvio_artifactrevision FROM PUBLIC, solvio_web, solvio_worker;
GRANT SELECT, INSERT, DELETE ON solvio_artifactrevision TO solvio_web;
ALTER TABLE solvio_artifactrevision ENABLE ROW LEVEL SECURITY;
ALTER TABLE solvio_artifactrevision FORCE ROW LEVEL SECURITY;
CREATE POLICY artifact_read ON solvio_artifactrevision FOR SELECT TO solvio_web
  USING (EXISTS (SELECT FROM solvio_project p WHERE p.id = project_id));
CREATE POLICY artifact_add ON solvio_artifactrevision FOR INSERT TO solvio_web
  WITH CHECK (EXISTS (SELECT FROM solvio_project p WHERE p.id = project_id
    AND solvio_project_role(p.id, p.lab_id, p.owner_id) IN ('owner','editor')));
CREATE POLICY artifact_remove ON solvio_artifactrevision FOR DELETE TO solvio_web
  USING (EXISTS (SELECT FROM solvio_project p WHERE p.id = project_id
    AND solvio_project_role(p.id, p.lab_id, p.owner_id) = 'owner'));
COMMIT;
