-- Optional restricted profile, after migration 0062 and library_papers.sql.
-- Records of public studies carry no user, lab or question. The worker reads them from
-- NCBI, cBioPortal or CELLxGENE and stores them. It also keeps the lists of everything that
-- the last two hold, and searches there. The web service shows the records and can only ask
-- for a study by its number: a row that it adds has no contents, and it can't change the
-- contents of any row.
-- The worker can't open library files with this profile, so no study is saved to Files.
-- Django looks at that table when it deletes a project or an account.
BEGIN;
SET LOCAL search_path = pg_catalog, public, pg_temp;
REVOKE ALL ON solvio_publicdataset, solvio_datasetcopy, solvio_studylist
  FROM PUBLIC, solvio_web, solvio_worker;
GRANT SELECT, INSERT, UPDATE (asked, used) ON solvio_publicdataset TO solvio_web;
GRANT SELECT, INSERT, UPDATE, DELETE ON solvio_publicdataset TO solvio_worker;
ALTER TABLE solvio_publicdataset ENABLE ROW LEVEL SECURITY;
CREATE POLICY public_dataset_read ON solvio_publicdataset FOR SELECT TO solvio_web USING (true);
CREATE POLICY public_dataset_use ON solvio_publicdataset FOR UPDATE TO solvio_web
  USING (true) WITH CHECK (true);
CREATE POLICY public_dataset_ask ON solvio_publicdataset FOR INSERT TO solvio_web
  WITH CHECK (content IS NULL AND fetched IS NULL AND claimed IS NULL AND problem = '');
CREATE POLICY public_dataset_job ON solvio_publicdataset FOR ALL TO solvio_worker
  USING (true) WITH CHECK (true);
GRANT SELECT, DELETE ON solvio_datasetcopy TO solvio_web;
GRANT SELECT, UPDATE (used) ON solvio_studylist TO solvio_web;
GRANT SELECT, INSERT, UPDATE, DELETE ON solvio_studylist TO solvio_worker;
COMMIT;
