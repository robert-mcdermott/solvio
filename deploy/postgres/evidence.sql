-- Apply as the migration owner after migration 0020 and artifacts.sql.
BEGIN;
SET LOCAL search_path = pg_catalog, public, pg_temp;
GRANT UPDATE (extraction, evidence_version) ON solvio_paper TO solvio_web;
CREATE POLICY paper_evidence ON solvio_paper FOR UPDATE TO solvio_web
  USING (EXISTS (SELECT FROM solvio_project p WHERE p.id = project_id
    AND solvio_project_role(p.id, p.lab_id, p.owner_id) IN ('owner','editor')));
CREATE POLICY usage_extraction ON solvio_labusage FOR INSERT TO solvio_web
  WITH CHECK (stage='extraction' AND run_id IS NULL
    AND lab_id::text=current_setting('solvio.workspace', true) AND EXISTS (
      SELECT FROM auth_user u JOIN solvio_lab l ON l.id=solvio_labusage.lab_id
      WHERE u.id=nullif(current_setting('solvio.actor', true),'')::integer
        AND u.is_active AND (u.id=l.owner_id OR EXISTS (
          SELECT FROM solvio_membership m WHERE m.lab_id=l.id AND m.user_id=u.id))));
COMMIT;
