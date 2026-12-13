-- Apply as migration owner after Django migration 0022 and branding.sql.
BEGIN;
SET LOCAL search_path = pg_catalog, public, pg_temp;
REVOKE ALL ON solvio_evidencetemplate FROM PUBLIC, solvio_web, solvio_worker;
GRANT SELECT, INSERT, DELETE ON solvio_evidencetemplate TO solvio_web;
ALTER TABLE solvio_evidencetemplate ENABLE ROW LEVEL SECURITY;
ALTER TABLE solvio_evidencetemplate FORCE ROW LEVEL SECURITY;
CREATE POLICY template_read ON solvio_evidencetemplate FOR SELECT TO solvio_web
  USING (EXISTS (SELECT FROM solvio_project p WHERE p.id = project_id));
CREATE POLICY template_add ON solvio_evidencetemplate FOR INSERT TO solvio_web
  WITH CHECK (EXISTS (SELECT FROM solvio_project p WHERE p.id = project_id
    AND solvio_project_role(p.id, p.lab_id, p.owner_id) IN ('owner','editor')));
CREATE POLICY template_remove ON solvio_evidencetemplate FOR DELETE TO solvio_web
  USING (EXISTS (SELECT FROM solvio_project p WHERE p.id = project_id
    AND solvio_project_role(p.id, p.lab_id, p.owner_id) = 'owner'));
COMMIT;
