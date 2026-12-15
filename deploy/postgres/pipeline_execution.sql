-- Optional local synthetic pilot. Apply as the migration owner after expression_results.sql.
-- Renew only the caller's active project job. Never grant workers access to project notes.
BEGIN;
-- Forced RLS also applies to the migration owner inside this function.
CREATE POLICY project_pipeline_check ON solvio_project FOR SELECT TO CURRENT_USER
USING (EXISTS (SELECT FROM solvio_turn t JOIN solvio_conversation c ON c.id=t.thread_id
    WHERE t.id=(SELECT solvio_assigned('run')) AND c.project_id=solvio_project.id
        AND c.lab_id=solvio_project.lab_id AND t.project_origin=c.project_id
        AND t.plan->'pipelineReview'->>'action'='execute'));

CREATE OR REPLACE FUNCTION public.solvio_pipeline_tick(expected_revision integer, result jsonb)
RETURNS timestamptz LANGUAGE plpgsql SECURITY DEFINER
SET search_path = pg_catalog, public, pg_temp AS $$
DECLARE
    job uuid := solvio_assigned('run');
    tick timestamptz := statement_timestamp();
BEGIN
    IF result IS NOT NULL AND (result->'pipelineResult'->>'comparison' IS DISTINCT FROM 'forward'
        OR result->'figure'->>'kind' IS DISTINCT FROM 'volcano'
        OR octet_length(result::text) > 250000) THEN
        RETURN NULL;
    END IF;
    UPDATE solvio_turn t SET started=tick, attachment=result
    FROM solvio_conversation c JOIN solvio_project p ON p.id=c.project_id AND p.lab_id=c.lab_id
    WHERE t.id=job AND c.id=t.thread_id AND t.project_origin=p.id
        AND p.revision=expected_revision AND t.status='running' AND t.mode='chat'
        AND t.attachment IS NULL AND t.created > tick-interval '100 minutes'
        AND t.plan->'pipelineReview'->>'action'='execute'
        AND t.plan->'savedAnalysis'='true'::jsonb;
    IF NOT FOUND THEN RETURN NULL; END IF;
    UPDATE solvio_job_lease SET deadline=tick+interval '4 minutes' WHERE run_id=job;
    RETURN tick;
END $$;
REVOKE ALL ON FUNCTION public.solvio_pipeline_tick(integer,jsonb) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION public.solvio_pipeline_tick(integer,jsonb) TO solvio_worker;
COMMIT;
