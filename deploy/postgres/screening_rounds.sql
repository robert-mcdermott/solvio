-- Apply after migration 0026 and reviewer.sql as the migration owner.
BEGIN;
SET LOCAL search_path = pg_catalog, public, pg_temp;
REVOKE ALL ON solvio_screeninground FROM PUBLIC, solvio_web, solvio_worker;
GRANT SELECT, INSERT, DELETE, UPDATE (second, submitted) ON solvio_screeninground TO solvio_web;
ALTER TABLE solvio_screeninground ENABLE ROW LEVEL SECURITY;
ALTER TABLE solvio_screeninground FORCE ROW LEVEL SECURITY;
CREATE POLICY round_read ON solvio_screeninground FOR SELECT TO solvio_web
  USING (EXISTS (SELECT FROM solvio_project p WHERE p.id=project_id AND p.lab_id IS NOT NULL
    AND solvio_project_role(p.id,p.lab_id,p.owner_id) IN ('owner','editor')));
CREATE POLICY round_share ON solvio_screeninground FOR INSERT TO solvio_web
  WITH CHECK (author=nullif(current_setting('solvio.actor', true),'')::integer
    AND submitted IS NULL AND second IS NULL
    AND EXISTS (SELECT FROM solvio_project p WHERE p.id=project_id AND p.lab_id IS NOT NULL
    AND solvio_project_role(p.id,p.lab_id,p.owner_id) IN ('owner','editor')));
CREATE POLICY round_submit ON solvio_screeninground FOR UPDATE TO solvio_web
  USING (submitted IS NULL AND second IS NULL
    AND author<>nullif(current_setting('solvio.actor',true),'')::integer
    AND EXISTS (SELECT FROM solvio_project p WHERE p.id=project_id
      AND solvio_project_role(p.id,p.lab_id,p.owner_id) IN ('owner','editor')))
  WITH CHECK (submitted IS NOT NULL AND second IS NOT NULL);
CREATE POLICY round_remove ON solvio_screeninground FOR DELETE TO solvio_web
  USING (EXISTS (SELECT FROM solvio_project p WHERE p.id=project_id
    AND solvio_project_role(p.id,p.lab_id,p.owner_id)='owner'));
COMMIT;
