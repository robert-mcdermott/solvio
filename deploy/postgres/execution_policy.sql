-- As the migration owner after 0032 and trial_assessments.sql.
BEGIN;
SET LOCAL search_path = pg_catalog, public, pg_temp;
DO $$
BEGIN
  IF NOT EXISTS (SELECT FROM pg_class WHERE oid='public.solvio_pipelineexecutionpolicy'::regclass
        AND relowner=current_user::regrole)
     OR EXISTS (SELECT FROM pg_roles WHERE rolname=current_user AND
        (rolsuper OR rolbypassrls OR rolcreaterole OR rolcreatedb OR rolreplication
         OR current_user IN ('solvio_web','solvio_worker'))) THEN
    RAISE EXCEPTION 'Apply execution_policy.sql as the migration owner';
  END IF;
END $$;
GRANT SELECT ON solvio_pipelineexecutionpolicy TO solvio_web, solvio_worker;
GRANT UPDATE ON solvio_pipelineexecutionpolicy TO solvio_web;
COMMIT;
