-- Apply after migration 0018 as the migration owner. Permit records contain only
-- one-way fingerprints and expiry times. Workers cannot approve public imports.
BEGIN;
SET LOCAL search_path = pg_catalog, public, pg_temp;
REVOKE ALL ON public.solvio_datasetpermit FROM PUBLIC, solvio_worker, solvio_web;
GRANT SELECT, INSERT, DELETE ON public.solvio_datasetpermit TO solvio_web;
COMMIT;
