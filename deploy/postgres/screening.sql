-- Apply once as the migration owner after study_review.sql.
BEGIN;
SET LOCAL search_path = pg_catalog, public, pg_temp;
DO $$
BEGIN
  IF NOT EXISTS (SELECT FROM pg_proc WHERE oid=to_regprocedure('public.solvio_approve_search(uuid)')
      AND proowner=current_user::regrole AND prosecdef)
    OR NOT EXISTS (SELECT FROM pg_policy WHERE polrelid='public.solvio_labusage'::regclass
      AND polname='usage_study_review')
    OR EXISTS (SELECT FROM pg_roles WHERE rolname=current_user AND
      (rolsuper OR rolbypassrls OR rolcreaterole OR rolcreatedb OR rolreplication
       OR current_user IN ('solvio_web','solvio_worker'))) THEN
    RAISE EXCEPTION 'Apply as the migration owner after study_review.sql';
  END IF;
END $$;

-- A plain search approval cannot release the second checkpoint.
CREATE OR REPLACE FUNCTION public.solvio_approve_search(job uuid) RETURNS boolean LANGUAGE plpgsql SECURITY DEFINER
SET search_path = pg_catalog, public, pg_temp AS $$
BEGIN
  UPDATE solvio_turn t SET status='running', started=NULL, stage='Queued',
    plan=t.plan || '{"checkpoint":"approved"}'::jsonb
  FROM solvio_conversation c WHERE t.id=job AND t.thread_id=c.id AND t.status='awaiting'
    AND NOT (t.plan ? 'screening') AND t.plan->>'checkpoint'='ready' AND t.started>statement_timestamp()-interval '24 hours'
    AND solvio_my_chat(c.owner_id,c.lab_id,c.id,c.project_id);
  RETURN FOUND;
END $$;
REVOKE ALL ON FUNCTION public.solvio_approve_search(uuid) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION public.solvio_approve_search(uuid) TO solvio_web;

CREATE FUNCTION public.solvio_screen_studies(job uuid, expected text, criteria text, choices jsonb)
RETURNS boolean LANGUAGE plpgsql SECURITY DEFINER
SET search_path = pg_catalog, public, pg_temp AS $$
DECLARE
  included integer;
BEGIN
  IF criteria IS NULL OR length(criteria)>500 OR jsonb_typeof(choices) IS DISTINCT FROM 'object'
    OR choices='{}'::jsonb THEN RETURN false; END IF;
  SELECT count(*) INTO included FROM jsonb_each_text(choices) WHERE value='Include';
  IF included>5 THEN RETURN false; END IF;
  UPDATE solvio_turn t SET
    status=CASE WHEN included=0 THEN 'stopped' ELSE 'running' END,
    started=CASE WHEN included=0 THEN t.started ELSE NULL END,
    stage=CASE WHEN included=0 THEN t.stage ELSE 'Queued' END,
    notice=CASE WHEN included=0 THEN 'No studies included. Screening saved.' ELSE t.notice END,
    plan=jsonb_set(t.plan,'{screening}',(t.plan->'screening') ||
      jsonb_build_object('criteria',criteria,'choices',choices),false)
      || '{"checkpoint":"approved"}'::jsonb
      || CASE WHEN included=0 THEN '{}'::jsonb ELSE '{"resumeAt":"extraction"}'::jsonb END
  FROM solvio_conversation c
  WHERE t.id=job AND t.thread_id=c.id AND t.status='awaiting' AND t.mode='investigation'
    AND t.started>statement_timestamp()-interval '24 hours'
    AND t.answer='' AND t.retrieval IS NULL
    AND t.plan->>'checkpoint'='ready' AND t.plan->>'reviewId'=expected
    AND t.plan @> '{"studyReview":true,"screenStudies":true}'::jsonb
    AND NOT (t.plan->'screening' ? 'choices') AND NOT (t.plan ? 'studyTable')
    AND (SELECT count(*) FROM jsonb_object_keys(choices)) =
        jsonb_array_length(t.plan#>'{screening,eligible}')
    AND NOT EXISTS (
      SELECT FROM jsonb_array_elements_text(t.plan#>'{screening,eligible}') AS n
      WHERE jsonb_typeof(choices->n) IS DISTINCT FROM 'string'
        OR (choices->>n <> 'Include' AND NOT ((t.plan#>'{screening,exclusions}') ? (choices->>n)))
    )
    AND solvio_my_chat(c.owner_id,c.lab_id,c.id,c.project_id);
  RETURN FOUND;
END $$;
REVOKE ALL ON FUNCTION public.solvio_screen_studies(uuid,text,text,jsonb) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION public.solvio_screen_studies(uuid,text,text,jsonb) TO solvio_web;
COMMIT;
