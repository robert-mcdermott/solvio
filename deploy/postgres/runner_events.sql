-- As the migration owner after 0033 and execution_policy.sql.
BEGIN;
SET LOCAL search_path = pg_catalog, public, pg_temp;
DO $$
BEGIN
  IF NOT EXISTS (SELECT FROM pg_class WHERE oid='public.solvio_runnerevent'::regclass
        AND relowner=current_user::regrole)
     OR EXISTS (SELECT FROM pg_roles WHERE rolname=current_user AND
        (rolsuper OR rolbypassrls OR rolcreaterole OR rolcreatedb OR rolreplication
         OR current_user IN ('solvio_web','solvio_worker'))) THEN
    RAISE EXCEPTION 'Apply runner_events.sql as the migration owner';
  END IF;
END $$;
GRANT INSERT ON solvio_runnerevent TO solvio_web, solvio_worker;
GRANT SELECT ON solvio_runnerevent TO solvio_web;
COMMIT;
