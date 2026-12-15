-- Optional access to one signed comparison for the assigned chat job.
-- Apply as migration owner after trial_assessments.sql.
BEGIN;
SET LOCAL search_path = pg_catalog, public, pg_temp;
GRANT SELECT (id, project_id, operation, series, version, rows, title, sha256, report, report_sha256)
  ON solvio_artifactrevision TO solvio_worker;
CREATE POLICY expression_job ON solvio_artifactrevision FOR SELECT TO solvio_worker
  USING (operation = 'nfcore-limma' AND EXISTS (
    SELECT FROM solvio_turn t JOIN solvio_conversation c ON c.id = t.thread_id
    WHERE t.id = (SELECT solvio_assigned('run')) AND t.mode = 'chat'
      AND c.project_id = solvio_artifactrevision.project_id
      AND t.project_origin = c.project_id
      AND t.plan->'recoveredRef'->>'kind' = 'expression'
      AND t.plan->'recoveredRef'->>'artifact' = solvio_artifactrevision.id::text
      AND t.plan->'recoveredRef'->>'manifest' = solvio_artifactrevision.report_sha256
  ));
COMMIT;
