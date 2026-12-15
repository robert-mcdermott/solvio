-- Optional local workflows. Run once as the migration owner after runner_events.sql.
BEGIN;
SET LOCAL search_path = pg_catalog, public, pg_temp;
GRANT SELECT (id, project_id, operation, series, version, rows, title, sha256, report, report_sha256)
  ON solvio_artifactrevision TO solvio_worker;
CREATE POLICY measurement_job ON solvio_artifactrevision FOR SELECT TO solvio_worker
  USING (operation='nf-mean' AND EXISTS (
    SELECT FROM solvio_turn t JOIN solvio_conversation c ON c.id=t.thread_id
    WHERE t.id=(SELECT solvio_assigned('run')) AND t.mode='chat' AND t.status='running'
      AND c.project_id=solvio_artifactrevision.project_id AND t.project_origin=c.project_id
      AND t.plan->'pipelineReview'->>'action'='runMean'
      AND t.plan->'pipelineReview'->'spec'->>'artifact'=solvio_artifactrevision.id::text
  ));

-- Only the migration owner can read a project here. Return just the active revision.
CREATE POLICY project_measurement_check ON solvio_project FOR SELECT TO CURRENT_USER
  USING (EXISTS (SELECT FROM solvio_turn t JOIN solvio_conversation c ON c.id=t.thread_id
    WHERE t.id=(SELECT solvio_assigned('run')) AND c.project_id=solvio_project.id
      AND c.lab_id IS NOT DISTINCT FROM solvio_project.lab_id AND t.project_origin=c.project_id
      AND t.plan->'pipelineReview'->>'action'='runMean'));
CREATE FUNCTION public.solvio_measurement_revision() RETURNS integer
LANGUAGE sql STABLE SECURITY DEFINER SET search_path=pg_catalog,public,pg_temp AS $$
  SELECT p.revision FROM solvio_project p JOIN solvio_conversation c ON p.id=c.project_id
    JOIN solvio_turn t ON t.thread_id=c.id AND t.project_origin=p.id
  WHERE t.id=(SELECT solvio_assigned('run')) AND t.mode='chat' AND t.status='running'
    AND t.plan->'pipelineReview'->>'action'='runMean'
    AND c.lab_id IS NOT DISTINCT FROM p.lab_id AND (p.lab_id IS NOT NULL OR p.owner_id=c.owner_id)
$$;
REVOKE ALL ON FUNCTION public.solvio_measurement_revision() FROM PUBLIC;
GRANT EXECUTE ON FUNCTION public.solvio_measurement_revision() TO solvio_worker;
COMMIT;
