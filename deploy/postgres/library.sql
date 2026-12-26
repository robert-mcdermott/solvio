-- Optional restricted profile, after migration 0042 and workspace.sql.
BEGIN;
SET LOCAL search_path = pg_catalog, public, pg_temp;
REVOKE ALL ON solvio_libraryfile, solvio_libraryversion, solvio_libraryremoval
  FROM PUBLIC, solvio_web, solvio_worker;
GRANT SELECT, INSERT, DELETE ON solvio_libraryfile, solvio_libraryversion, solvio_libraryremoval TO solvio_web;
GRANT UPDATE (name, description) ON solvio_libraryfile TO solvio_web;

CREATE FUNCTION public.solvio_file_role(target uuid, creator integer)
RETURNS text LANGUAGE sql STABLE SECURITY INVOKER SET search_path = pg_catalog, public AS $$
  SELECT CASE WHEN target IS NULL THEN solvio_project_role(NULL, NULL, creator)
    ELSE (SELECT solvio_project_role(p.id, p.lab_id, p.owner_id)
          FROM solvio_project p WHERE p.id = target) END
$$;
REVOKE ALL ON FUNCTION public.solvio_file_role(uuid,integer) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION public.solvio_file_role(uuid,integer) TO solvio_web;

ALTER TABLE solvio_libraryfile ENABLE ROW LEVEL SECURITY;
ALTER TABLE solvio_libraryfile FORCE ROW LEVEL SECURITY;
CREATE POLICY file_read ON solvio_libraryfile FOR SELECT TO solvio_web
  USING (solvio_file_role(project_id, owner_id) IS NOT NULL);
CREATE POLICY file_add ON solvio_libraryfile FOR INSERT TO solvio_web
  WITH CHECK (solvio_file_role(project_id, owner_id) IN ('owner','editor'));
CREATE POLICY file_edit ON solvio_libraryfile FOR UPDATE TO solvio_web
  USING (solvio_file_role(project_id, owner_id) IN ('owner','editor'));
CREATE POLICY file_remove ON solvio_libraryfile FOR DELETE TO solvio_web
  USING (solvio_file_role(project_id, owner_id) = 'owner');

ALTER TABLE solvio_libraryversion ENABLE ROW LEVEL SECURITY;
ALTER TABLE solvio_libraryversion FORCE ROW LEVEL SECURITY;
CREATE POLICY version_read ON solvio_libraryversion FOR SELECT TO solvio_web
  USING (EXISTS (SELECT FROM solvio_libraryfile f WHERE f.id=file_id));
CREATE POLICY version_add ON solvio_libraryversion FOR INSERT TO solvio_web
  WITH CHECK (EXISTS (SELECT FROM solvio_libraryfile f WHERE f.id=file_id
    AND solvio_file_role(f.project_id, f.owner_id) IN ('owner','editor')));
CREATE POLICY version_remove ON solvio_libraryversion FOR DELETE TO solvio_web
  USING (EXISTS (SELECT FROM solvio_libraryfile f WHERE f.id=file_id
    AND solvio_file_role(f.project_id, f.owner_id) = 'owner'));
COMMIT;
