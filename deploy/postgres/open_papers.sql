-- Optional restricted profile, after migration 0059 and file_spaces.sql.
-- Texts of open-access papers are public and carry no user, lab or question. The
-- worker stores and removes them. The web service shows a text behind an answer
-- that the researcher can open, and records that it is still in use.
BEGIN;
SET LOCAL search_path = pg_catalog, public, pg_temp;
REVOKE ALL ON solvio_openarticle FROM PUBLIC, solvio_web, solvio_worker;
GRANT SELECT, UPDATE (used) ON solvio_openarticle TO solvio_web;
GRANT SELECT, INSERT, UPDATE, DELETE ON solvio_openarticle TO solvio_worker;
COMMIT;
