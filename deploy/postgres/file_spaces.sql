-- Optional restricted profile, after migration 0055 and library.sql.
-- Adds lab files, folders, recently deleted files and large uploads.
BEGIN;
SET LOCAL search_path = pg_catalog, public, pg_temp;
REVOKE ALL ON solvio_libraryfolder FROM PUBLIC, solvio_web, solvio_worker;
GRANT SELECT, INSERT, DELETE ON solvio_libraryfolder TO solvio_web;
GRANT UPDATE (path) ON solvio_libraryfolder TO solvio_web;
GRANT UPDATE (folder, deleted) ON solvio_libraryfile TO solvio_web;

CREATE FUNCTION public.solvio_space_role(target uuid, creator integer, team uuid)
RETURNS text LANGUAGE sql STABLE SECURITY INVOKER SET search_path = pg_catalog, public AS $$
  SELECT CASE WHEN team IS NULL THEN solvio_file_role(target, creator)
    ELSE (SELECT CASE WHEN l.owner_id = u.id THEN 'owner'
                      WHEN m.role IN ('reader', 'editor') THEN m.role END
          FROM auth_user u
          JOIN solvio_lab l ON l.id = team
          LEFT JOIN solvio_membership m ON m.lab_id = l.id AND m.user_id = u.id
          WHERE u.is_active AND target IS NULL AND creator IS NULL
            AND u.id = nullif(current_setting('solvio.actor', true), '')::integer
            AND current_setting('solvio.workspace', true) = team::text) END
$$;
REVOKE ALL ON FUNCTION public.solvio_space_role(uuid,integer,uuid) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION public.solvio_space_role(uuid,integer,uuid) TO solvio_web;

DROP POLICY file_read ON solvio_libraryfile;
DROP POLICY file_add ON solvio_libraryfile;
DROP POLICY file_edit ON solvio_libraryfile;
DROP POLICY file_remove ON solvio_libraryfile;
CREATE POLICY file_read ON solvio_libraryfile FOR SELECT TO solvio_web
  USING (solvio_space_role(project_id, owner_id, lab_id) IS NOT NULL);
CREATE POLICY file_add ON solvio_libraryfile FOR INSERT TO solvio_web
  WITH CHECK (solvio_space_role(project_id, owner_id, lab_id) IN ('owner','editor'));
CREATE POLICY file_edit ON solvio_libraryfile FOR UPDATE TO solvio_web
  USING (solvio_space_role(project_id, owner_id, lab_id) IN ('owner','editor'));
-- The versions go first. A file with a version that an editor may not remove stays,
-- because the version still refers to it.
CREATE POLICY file_remove ON solvio_libraryfile FOR DELETE TO solvio_web
  USING (solvio_space_role(project_id, owner_id, lab_id) IN ('owner','editor'));

DROP POLICY version_add ON solvio_libraryversion;
DROP POLICY version_remove ON solvio_libraryversion;
CREATE POLICY version_add ON solvio_libraryversion FOR INSERT TO solvio_web
  WITH CHECK (EXISTS (SELECT FROM solvio_libraryfile f WHERE f.id = file_id
    AND solvio_space_role(f.project_id, f.owner_id, f.lab_id) IN ('owner','editor')));
CREATE POLICY version_remove ON solvio_libraryversion FOR DELETE TO solvio_web
  USING (EXISTS (SELECT FROM solvio_libraryfile f WHERE f.id = file_id
    AND (solvio_space_role(f.project_id, f.owner_id, f.lab_id) = 'owner'
      OR (solvio_space_role(f.project_id, f.owner_id, f.lab_id) = 'editor'
        AND uploader = nullif(current_setting('solvio.actor', true), '')::integer))));

ALTER TABLE solvio_libraryfolder ENABLE ROW LEVEL SECURITY;
ALTER TABLE solvio_libraryfolder FORCE ROW LEVEL SECURITY;
CREATE POLICY folder_read ON solvio_libraryfolder FOR SELECT TO solvio_web
  USING (solvio_space_role(project_id, owner_id, lab_id) IS NOT NULL);
CREATE POLICY folder_add ON solvio_libraryfolder FOR INSERT TO solvio_web
  WITH CHECK (solvio_space_role(project_id, owner_id, lab_id) IN ('owner','editor'));
CREATE POLICY folder_edit ON solvio_libraryfolder FOR UPDATE TO solvio_web
  USING (solvio_space_role(project_id, owner_id, lab_id) IN ('owner','editor'));
CREATE POLICY folder_remove ON solvio_libraryfolder FOR DELETE TO solvio_web
  USING (solvio_space_role(project_id, owner_id, lab_id) IN ('owner','editor'));

-- Everyone in a space sees the size of an unfinished upload, because it uses their space.
-- Only its uploader can continue it. The owner can also remove it. When an owner or editor
-- renames a folder, the uploads into it move along, so they can change its folder and nothing else.
REVOKE ALL ON solvio_libraryupload FROM PUBLIC, solvio_web, solvio_worker;
GRANT SELECT, INSERT, DELETE ON solvio_libraryupload TO solvio_web;
GRANT UPDATE (folder, parts, multipart, updated, checker, checked, checked_at) ON solvio_libraryupload TO solvio_web;
ALTER TABLE solvio_libraryupload ENABLE ROW LEVEL SECURITY;
ALTER TABLE solvio_libraryupload FORCE ROW LEVEL SECURITY;
CREATE POLICY upload_read ON solvio_libraryupload FOR SELECT TO solvio_web
  USING (solvio_space_role(project_id, owner_id, lab_id) IS NOT NULL);
CREATE POLICY upload_add ON solvio_libraryupload FOR INSERT TO solvio_web
  WITH CHECK (solvio_space_role(project_id, owner_id, lab_id) IN ('owner','editor')
    AND uploader = nullif(current_setting('solvio.actor', true), '')::integer);
CREATE POLICY upload_edit ON solvio_libraryupload FOR UPDATE TO solvio_web
  USING (solvio_space_role(project_id, owner_id, lab_id) IN ('owner','editor'));
CREATE FUNCTION public.solvio_guard_upload() RETURNS trigger
LANGUAGE plpgsql SET search_path = pg_catalog, public AS $$
BEGIN
  IF OLD.uploader IS DISTINCT FROM nullif(current_setting('solvio.actor', true), '')::integer
    AND to_jsonb(NEW) - 'folder' IS DISTINCT FROM to_jsonb(OLD) - 'folder' THEN
    RAISE EXCEPTION 'Only its uploader can continue an upload' USING ERRCODE = 'insufficient_privilege';
  END IF;
  RETURN NEW;
END $$;
REVOKE ALL ON FUNCTION public.solvio_guard_upload() FROM PUBLIC;
CREATE TRIGGER guard_upload BEFORE UPDATE ON solvio_libraryupload
  FOR EACH ROW WHEN (current_user = 'solvio_web') EXECUTE FUNCTION public.solvio_guard_upload();
CREATE POLICY upload_remove ON solvio_libraryupload FOR DELETE TO solvio_web
  USING (solvio_space_role(project_id, owner_id, lab_id) = 'owner'
    OR (solvio_space_role(project_id, owner_id, lab_id) = 'editor'
      AND uploader = nullif(current_setting('solvio.actor', true), '')::integer));
COMMIT;
