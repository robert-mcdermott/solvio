-- Optional development rehearsal after trial_assessments.sql. Apply once as migration owner.
BEGIN;
SET LOCAL search_path = pg_catalog, public, pg_temp;
GRANT SELECT (id, project_id, operation, series, version, rows, title, sha256, report, report_sha256)
  ON solvio_artifactrevision TO solvio_worker;
CREATE POLICY artifact_job ON solvio_artifactrevision FOR SELECT TO solvio_worker
  USING (operation = 'slurm-bootstrap' AND EXISTS (
    SELECT FROM solvio_turn t JOIN solvio_conversation c ON c.id = t.thread_id
    WHERE t.id = (SELECT solvio_assigned('run')) AND t.mode = 'chat'
      AND c.project_id = solvio_artifactrevision.project_id
      AND t.project_origin = c.project_id
      AND t.plan->'recoveredRef'->>'artifact' = solvio_artifactrevision.id::text
  ));
COMMIT;
