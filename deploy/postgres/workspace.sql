-- Opt-in for a dedicated, migrated Solvio database. Apply as the migration owner.
-- The two service logins must already exist. No passwords or login changes here.
BEGIN;
SET LOCAL search_path = pg_catalog, public;

DO $$
DECLARE service text;
BEGIN
  FOREACH service IN ARRAY ARRAY['solvio_web', 'solvio_worker'] LOOP
    IF NOT EXISTS (
      SELECT FROM pg_roles r WHERE r.rolname = service AND r.rolcanlogin
        AND NOT (r.rolsuper OR r.rolbypassrls OR r.rolcreaterole OR r.rolcreatedb OR r.rolreplication)
        AND NOT EXISTS (SELECT FROM pg_auth_members m WHERE m.member = r.oid)
        AND NOT EXISTS (SELECT FROM pg_class c WHERE c.relowner = r.oid)
        AND NOT has_schema_privilege(service, 'public', 'CREATE')
        AND NOT has_database_privilege(service, current_database(), 'CREATE')
    ) THEN
      RAISE EXCEPTION 'Expected a dedicated, unprivileged login named %', service;
    END IF;
  END LOOP;
  IF EXISTS (SELECT FROM pg_policies WHERE schemaname = 'public'
       AND tablename IN ('solvio_project', 'solvio_paper', 'solvio_bookmark')) THEN
    RAISE EXCEPTION 'Workspace policies already exist. Inspect before changing them.';
  END IF;
END $$;

GRANT USAGE ON SCHEMA public TO solvio_web, solvio_worker;

-- The web service handles account administration, sessions and lab policy.
GRANT SELECT, INSERT, UPDATE, DELETE ON
  auth_user, auth_group, auth_user_groups, auth_user_user_permissions, auth_group_permissions,
  django_session, solvio_entraidentity, solvio_lab, solvio_membership,
  solvio_projectrestriction, solvio_projectrestriction_members,
  solvio_conversation, solvio_turn TO solvio_web;
GRANT SELECT, INSERT, DELETE ON solvio_oidcidentity TO solvio_web;
GRANT SELECT ON auth_permission, django_content_type TO solvio_web;
GRANT SELECT, INSERT ON solvio_labevent TO solvio_web;
-- Django cascades account removal through its separate admin log, including guest cleanup.
GRANT SELECT, INSERT, DELETE ON django_admin_log TO solvio_web;
GRANT SELECT, INSERT, DELETE ON solvio_project, solvio_paper, solvio_bookmark TO solvio_web;
GRANT UPDATE (title, instructions, notes, revision, updated) ON solvio_project TO solvio_web;
GRANT USAGE ON SEQUENCE
  auth_user_id_seq, auth_group_id_seq, auth_user_groups_id_seq,
  auth_user_user_permissions_id_seq, auth_group_permissions_id_seq, django_admin_log_id_seq,
  solvio_membership_id_seq, solvio_projectrestriction_members_id_seq,
  solvio_labevent_id_seq, solvio_bookmark_id_seq TO solvio_web;

-- The independent queue worker consumes snapshots stored on turns.
GRANT SELECT (id, is_active) ON auth_user TO solvio_worker;
GRANT SELECT ON solvio_lab, solvio_membership, solvio_projectrestriction,
  solvio_projectrestriction_members, solvio_turn TO solvio_worker;
GRANT SELECT (id, owner_id, lab_id, project_id) ON solvio_conversation TO solvio_worker;
GRANT UPDATE (started, status, stage, answer, notice, searches, sources, plan, review)
  ON solvio_turn TO solvio_worker;

-- Missing and cleared settings both fail closed. Personal access requires the
-- explicit 'personal' scope. Never trust a role name sent in an HTTP request.
CREATE FUNCTION public.solvio_project_role(target uuid, workspace uuid, creator integer)
RETURNS text LANGUAGE sql STABLE SECURITY INVOKER SET search_path = pg_catalog, public AS $$
  SELECT CASE
    WHEN workspace IS NULL AND creator = u.id THEN 'owner'
    WHEN l.owner_id = u.id THEN 'owner'
    WHEN m.role IN ('reader', 'editor')
      AND (r.project_id IS NULL OR g.membership_id IS NOT NULL) THEN m.role
  END
  FROM auth_user u
  LEFT JOIN solvio_lab l ON l.id = workspace AND l.owner_id = creator
  LEFT JOIN solvio_membership m ON m.lab_id = l.id AND m.user_id = u.id
  LEFT JOIN solvio_projectrestriction r ON r.project_id = target AND r.lab_id = l.id
  LEFT JOIN solvio_projectrestriction_members g
    ON g.projectrestriction_id = r.project_id AND g.membership_id = m.id
  WHERE u.is_active AND u.id = nullif(current_setting('solvio.actor', true), '')::integer
    AND current_setting('solvio.workspace', true) = coalesce(workspace::text, 'personal')
$$;
REVOKE ALL ON FUNCTION public.solvio_project_role(uuid,uuid,integer) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION public.solvio_project_role(uuid,uuid,integer) TO solvio_web;

ALTER TABLE solvio_project ENABLE ROW LEVEL SECURITY;
ALTER TABLE solvio_project FORCE ROW LEVEL SECURITY;
CREATE POLICY project_read ON solvio_project FOR SELECT TO solvio_web
  USING (solvio_project_role(id, lab_id, owner_id) IS NOT NULL);
CREATE POLICY project_create ON solvio_project FOR INSERT TO solvio_web
  WITH CHECK (solvio_project_role(id, lab_id, owner_id) IN ('owner','editor'));
CREATE POLICY project_edit ON solvio_project FOR UPDATE TO solvio_web
  USING (solvio_project_role(id, lab_id, owner_id) IN ('owner','editor'))
  WITH CHECK (solvio_project_role(id, lab_id, owner_id) IN ('owner','editor'));
CREATE POLICY project_delete ON solvio_project FOR DELETE TO solvio_web
  USING (solvio_project_role(id, lab_id, owner_id) = 'owner');

-- Project reads below also pass through the project policy.
ALTER TABLE solvio_paper ENABLE ROW LEVEL SECURITY;
ALTER TABLE solvio_paper FORCE ROW LEVEL SECURITY;
CREATE POLICY paper_read ON solvio_paper FOR SELECT TO solvio_web
  USING (EXISTS (SELECT FROM solvio_project p WHERE p.id = project_id));
CREATE POLICY paper_add ON solvio_paper FOR INSERT TO solvio_web
  WITH CHECK (EXISTS (SELECT FROM solvio_project p WHERE p.id = project_id
    AND solvio_project_role(p.id, p.lab_id, p.owner_id) IN ('owner','editor')));
CREATE POLICY paper_remove ON solvio_paper FOR DELETE TO solvio_web
  USING (EXISTS (SELECT FROM solvio_project p WHERE p.id = project_id
    AND solvio_project_role(p.id, p.lab_id, p.owner_id) IN ('owner','editor')));

ALTER TABLE solvio_bookmark ENABLE ROW LEVEL SECURITY;
ALTER TABLE solvio_bookmark FORCE ROW LEVEL SECURITY;
CREATE POLICY bookmark_private ON solvio_bookmark FOR ALL TO solvio_web
  USING (
    owner_id = nullif(current_setting('solvio.actor', true), '')::integer
    AND current_setting('solvio.workspace', true) = coalesce(lab_id::text, 'personal')
    AND EXISTS (SELECT FROM auth_user u WHERE u.id = solvio_bookmark.owner_id AND u.is_active)
    AND (lab_id IS NULL OR EXISTS (
      SELECT FROM solvio_lab l WHERE l.id = solvio_bookmark.lab_id
        AND (l.owner_id = solvio_bookmark.owner_id OR EXISTS (
          SELECT FROM solvio_membership m WHERE m.lab_id = l.id
            AND m.user_id = solvio_bookmark.owner_id AND m.role IN ('reader','editor')
        ))
    ))
  );
COMMIT;
