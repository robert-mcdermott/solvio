-- Apply after migration 0021 and screening.sql as the migration owner.
BEGIN;
SET LOCAL search_path = pg_catalog, public, pg_temp;
DO $$
BEGIN
  IF NOT EXISTS (SELECT FROM pg_proc WHERE oid=to_regprocedure('public.solvio_screen_studies(uuid,text,text,jsonb)')
        AND proowner=current_user::regrole AND prosecdef)
     OR NOT EXISTS (SELECT FROM pg_class WHERE oid='public.solvio_branding'::regclass
        AND relowner=current_user::regrole)
     OR EXISTS (SELECT FROM pg_roles WHERE rolname=current_user AND
        (rolsuper OR rolbypassrls OR rolcreaterole OR rolcreatedb OR rolreplication
         OR current_user IN ('solvio_web','solvio_worker'))) THEN
    RAISE EXCEPTION 'Apply as the migration owner after screening.sql and migration 0021';
  END IF;
END $$;
GRANT SELECT, UPDATE ON solvio_branding TO solvio_web;
COMMIT;
