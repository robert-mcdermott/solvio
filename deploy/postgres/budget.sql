-- Apply once as the migration owner after migration 0011 and usage.sql.
BEGIN;
SET LOCAL search_path = pg_catalog, public, pg_temp;
LOCK TABLE solvio_turn, solvio_labbudget IN ACCESS EXCLUSIVE MODE;
DO $$
BEGIN
  IF EXISTS (SELECT FROM pg_roles WHERE rolname=current_user AND
             (rolsuper OR rolbypassrls OR rolcreaterole OR rolcreatedb OR rolreplication
              OR current_user IN ('solvio_web','solvio_worker')))
     OR (SELECT count(*) FROM pg_class WHERE relnamespace='public'::regnamespace
         AND relname IN ('solvio_labbudget','solvio_turn','solvio_lab')
         AND relowner=current_user::regrole) <> 3
     OR NOT EXISTS (SELECT FROM pg_policy WHERE polrelid='public.solvio_labusage'::regclass
                    AND polname='usage_job')
     OR EXISTS (SELECT FROM solvio_turn WHERE status='running') THEN
    RAISE EXCEPTION 'Apply as the migration owner after usage.sql with no active jobs';
  END IF;
END $$;

ALTER TABLE solvio_labbudget ENABLE ROW LEVEL SECURITY;
ALTER TABLE solvio_labbudget FORCE ROW LEVEL SECURITY;
GRANT SELECT, INSERT, UPDATE ON solvio_labbudget TO solvio_web;
GRANT SELECT, UPDATE (day, held, spent) ON solvio_labbudget TO solvio_worker;
-- The web service serializes member admissions. Only owner requests configure limits.
CREATE POLICY budget_workspace ON solvio_labbudget FOR ALL TO solvio_web
  USING (lab_id::text=current_setting('solvio.workspace', true) AND EXISTS (
    SELECT FROM auth_user u JOIN solvio_lab l ON l.id=solvio_labbudget.lab_id
    WHERE u.id=nullif(current_setting('solvio.actor', true),'')::integer
      AND u.is_active AND (u.id=l.owner_id OR EXISTS (
        SELECT FROM solvio_membership m WHERE m.lab_id=l.id AND m.user_id=u.id))));
-- The worker can update only the counters of the lab attached to its live lease.
CREATE POLICY budget_job ON solvio_labbudget FOR ALL TO solvio_worker
  USING (lab_id=(SELECT c.lab_id FROM solvio_conversation c WHERE c.id=solvio_assigned('thread')));
COMMIT;
