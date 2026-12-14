-- Apply once after project_collaboration.sql with services stopped and the queue drained.
BEGIN;
SET LOCAL search_path = pg_catalog, public, pg_temp;
LOCK TABLE solvio_turn, solvio_job_lease IN ACCESS EXCLUSIVE MODE;
DO $$
BEGIN
  IF NOT EXISTS (SELECT FROM pg_class WHERE oid='solvio_turn'::regclass AND relowner=current_user::regrole)
     OR NOT EXISTS (SELECT FROM pg_policy WHERE polrelid='solvio_sharedchat'::regclass AND polname='shared_read')
     OR EXISTS (SELECT FROM solvio_turn WHERE status='running') THEN
    RAISE EXCEPTION 'Apply as the migration owner after project_collaboration.sql with no active jobs';
  END IF;
END $$;

-- Release only the caller's current assignment, after the worker has saved
-- the next stage and any provider usage in this same transaction.
CREATE OR REPLACE FUNCTION public.solvio_yield_investigation(job uuid) RETURNS boolean
LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, public, pg_temp AS $$
BEGIN
  UPDATE solvio_turn t SET started=NULL
    WHERE t.id=job AND t.id=public.solvio_assigned('run')
      AND t.started IS NOT NULL AND t.status='running' AND t.mode='investigation'
      AND t.plan->>'checkpoint'='approved'
      AND (
        (t.answer='' AND jsonb_typeof(t.retrieval)='object' AND t.retrieval<>'{}'::jsonb
          AND (t.plan->>'resumeAt'='search'
            OR (t.plan->>'resumeAt'='synthesis' AND NOT (t.plan ? 'studyReview'))
            OR (t.plan->>'resumeAt'='extraction' AND t.plan->>'studyReview'='true'
              AND NOT (t.plan ? 'studyTable'))))
        OR
        (t.plan->>'resumeAt'='synthesis' AND t.plan->>'studyReview'='true'
          AND t.answer='' AND t.retrieval IS NULL AND jsonb_array_length(t.sources)>0
          AND jsonb_array_length(t.plan->'studyTable'->'rows') BETWEEN 1 AND 5)
        OR
        (t.answer='' AND t.retrieval IS NULL AND t.plan->>'studyReview'='true'
          AND jsonb_array_length(t.plan->'screeningReview'->'rounds') BETWEEN 2 AND 10
          AND jsonb_array_length(t.sources) BETWEEN 6 AND 15
          AND jsonb_array_length(t.sources)=jsonb_array_length(t.plan->'screeningReview'->'pmids')
          AND (
            (t.plan->>'resumeAt'='extraction' AND NOT (t.plan ? 'studyTable')
              AND jsonb_array_length(t.plan->'partialExtraction'->'fields') IN (5,10)
              AND jsonb_array_length(t.plan->'partialExtraction'->'fields')<jsonb_array_length(t.sources))
            OR (t.plan->>'resumeAt'='synthesis' AND NOT (t.plan ? 'partialExtraction')
              AND jsonb_array_length(t.plan->'studyTable'->'rows')=jsonb_array_length(t.sources))
          ))
        OR
        (t.plan->>'resumeAt'='review' AND t.plan->>'synthesisSaved'='true'
          AND t.retrieval IS NULL AND t.answer<>''
          AND jsonb_array_length(t.sources)>0)
      );
  IF NOT FOUND THEN RETURN false; END IF;
  DELETE FROM solvio_job_lease WHERE run_id=job;
  RETURN true;
END $$;
REVOKE ALL ON FUNCTION public.solvio_yield_investigation(uuid) FROM PUBLIC, solvio_web;
GRANT EXECUTE ON FUNCTION public.solvio_yield_investigation(uuid) TO solvio_worker;

-- Only subsequent calls on a leased, partially extracted screening can use these stages.
CREATE POLICY usage_screening_batches ON solvio_labusage FOR INSERT TO solvio_worker
  WITH CHECK (stage IN ('extraction2','extraction3') AND run_id=solvio_assigned('run')
    AND EXISTS (SELECT FROM solvio_turn t JOIN solvio_conversation c ON t.thread_id=c.id
        WHERE t.id=solvio_labusage.run_id AND c.lab_id=solvio_labusage.lab_id
          AND t.mode='investigation' AND t.plan->>'studyReview'='true'
          AND t.plan->>'checkpoint'='approved' AND t.retrieval IS NULL AND t.answer=''
          AND jsonb_array_length(t.plan->'screeningReview'->'rounds') BETWEEN 2 AND 10
          AND jsonb_array_length(t.sources) BETWEEN 6 AND 15
          AND jsonb_array_length(t.plan->'partialExtraction'->'fields')<jsonb_array_length(t.sources)
          AND jsonb_array_length(t.plan->'partialExtraction'->'fields')=
              CASE solvio_labusage.stage WHEN 'extraction2' THEN 5 ELSE 10 END
          AND t.route=solvio_labusage.route AND t.provider=solvio_labusage.provider
          AND t.model=solvio_labusage.model));
COMMIT;
