-- Apply once after migration 0010 and search.sql as the migration owner.
BEGIN;
SET LOCAL search_path = pg_catalog, public, pg_temp;
LOCK TABLE solvio_turn, solvio_labusage IN ACCESS EXCLUSIVE MODE;
DO $$
BEGIN
  IF EXISTS (SELECT FROM pg_roles WHERE rolname=current_user AND
             (rolsuper OR rolbypassrls OR rolcreaterole OR rolcreatedb OR rolreplication
              OR current_user IN ('solvio_web','solvio_worker')))
     OR (SELECT count(*) FROM pg_class WHERE relnamespace='public'::regnamespace
         AND relname IN ('solvio_labusage','solvio_turn','solvio_conversation')
         AND relowner=current_user::regrole) <> 3
     OR NOT EXISTS (SELECT FROM pg_trigger WHERE tgrelid='public.solvio_lab'::regclass
                    AND tgname='stop_searches' AND tgenabled IN ('O','A'))
     OR EXISTS (SELECT FROM solvio_turn WHERE status='running') THEN
    RAISE EXCEPTION 'Apply as the migration owner after search.sql with no active jobs';
  END IF;
END $$;

GRANT UPDATE (usage) ON solvio_turn TO solvio_worker;
ALTER TABLE solvio_labusage ENABLE ROW LEVEL SECURITY;
ALTER TABLE solvio_labusage FORCE ROW LEVEL SECURITY;
GRANT SELECT, INSERT ON solvio_labusage TO solvio_web;
GRANT INSERT ON solvio_labusage TO solvio_worker;
CREATE POLICY usage_owner ON solvio_labusage FOR SELECT TO solvio_web
  USING (lab_id::text=current_setting('solvio.workspace', true) AND EXISTS (
    SELECT FROM solvio_lab l JOIN auth_user u ON u.id=l.owner_id
    WHERE l.id=solvio_labusage.lab_id AND u.is_active
      AND u.id=nullif(current_setting('solvio.actor', true),'')::integer));
CREATE POLICY usage_terms ON solvio_labusage FOR INSERT TO solvio_web
  WITH CHECK (stage='terms' AND run_id IS NULL
    AND lab_id::text=current_setting('solvio.workspace', true) AND EXISTS (
      SELECT FROM auth_user u JOIN solvio_lab l ON l.id=solvio_labusage.lab_id
      WHERE u.id=nullif(current_setting('solvio.actor', true),'')::integer
        AND u.is_active AND (u.id=l.owner_id OR EXISTS (
          SELECT FROM solvio_membership m WHERE m.lab_id=l.id AND m.user_id=u.id))));
CREATE POLICY usage_job ON solvio_labusage FOR INSERT TO solvio_worker
  WITH CHECK (stage IN ('planning','answer','review') AND run_id=solvio_assigned('run')
    AND EXISTS (SELECT FROM solvio_turn t JOIN solvio_conversation c ON t.thread_id=c.id
        WHERE t.id=solvio_labusage.run_id AND c.lab_id=solvio_labusage.lab_id
          AND t.route=solvio_labusage.route AND t.provider=solvio_labusage.provider
          AND t.model=solvio_labusage.model));
COMMIT;
