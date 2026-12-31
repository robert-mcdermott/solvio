-- Optional restricted profile, after migration 0060 and open_papers.sql.
-- The worker can't open library files with this profile, so no text of a PDF is ever
-- stored. Django looks at this table when it deletes a file, a project or an account.
BEGIN;
SET LOCAL search_path = pg_catalog, public, pg_temp;
REVOKE ALL ON solvio_librarypaper FROM PUBLIC, solvio_web, solvio_worker;
GRANT SELECT, DELETE ON solvio_librarypaper TO solvio_web;
COMMIT;
