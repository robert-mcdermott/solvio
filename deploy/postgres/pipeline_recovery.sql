-- Optional recovery of interrupted project observers. Apply after pipeline_execution.sql.
BEGIN;
CREATE OR REPLACE FUNCTION public.solvio_recover_pipelines()
RETURNS void LANGUAGE sql SECURITY DEFINER
SET search_path = pg_catalog, public, pg_temp AS $$
    WITH recovered AS (
        UPDATE solvio_turn SET started=NULL, stage='Reconnecting to existing workflow',
            plan=plan || '{"pipelineRecovered":true}'::jsonb
        WHERE status='running' AND started<statement_timestamp()-interval '4 minutes'
            AND attachment IS NULL AND retrieval IS NULL AND NOT (plan ? 'pipelineRecovered')
            AND plan->'pipelineReview'->>'action'='execute'
            AND plan->'pipelineReview' ? 'observed'
        RETURNING id
    )
    DELETE FROM solvio_job_lease j USING recovered WHERE j.run_id=recovered.id
$$;
REVOKE ALL ON FUNCTION public.solvio_recover_pipelines() FROM PUBLIC;
GRANT EXECUTE ON FUNCTION public.solvio_recover_pipelines() TO solvio_worker;
COMMIT;
