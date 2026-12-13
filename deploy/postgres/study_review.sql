-- Apply after evidence.sql as the migration owner, with the queue drained.
BEGIN;
SET LOCAL search_path = pg_catalog, public, pg_temp;
LOCK TABLE solvio_conversation, solvio_turn, solvio_queuedispatch IN ACCESS EXCLUSIVE MODE;
DO $$
BEGIN
  IF EXISTS (SELECT FROM pg_roles WHERE rolname=current_user AND
             (rolsuper OR rolbypassrls OR rolcreaterole OR rolcreatedb OR rolreplication
              OR current_user IN ('solvio_web','solvio_worker')))
     OR (SELECT count(*) FROM pg_class WHERE relnamespace='public'::regnamespace
         AND relname IN ('solvio_turn','solvio_conversation','solvio_queuedispatch','solvio_job_lease')
         AND relowner=current_user::regrole) <> 4
     OR NOT EXISTS (SELECT FROM pg_indexes WHERE schemaname='public' AND tablename='solvio_turn'
                    AND indexname='running_queue')
     OR NOT EXISTS (SELECT FROM pg_proc WHERE oid=to_regprocedure('public.solvio_claim(integer)')
                    AND proowner=current_user::regrole AND prosecdef)
     OR NOT EXISTS (SELECT FROM pg_policy WHERE polrelid='solvio_paper'::regclass
                    AND polname='paper_evidence')
     OR EXISTS (SELECT FROM solvio_turn WHERE status='running') THEN
    RAISE EXCEPTION 'Apply as the migration owner after evidence.sql with no active jobs';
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

CREATE POLICY usage_study_review ON solvio_labusage FOR INSERT TO solvio_worker
  WITH CHECK (stage='extraction' AND run_id=solvio_assigned('run')
    AND EXISTS (SELECT FROM solvio_turn t JOIN solvio_conversation c ON t.thread_id=c.id
        WHERE t.id=solvio_labusage.run_id AND c.lab_id=solvio_labusage.lab_id
          AND t.mode='investigation' AND t.plan->>'studyReview'='true'
          AND t.plan->>'checkpoint'='approved'
          AND t.route=solvio_labusage.route AND t.provider=solvio_labusage.provider
          AND t.model=solvio_labusage.model));
COMMIT;
