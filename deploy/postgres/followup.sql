-- Apply once as the migration owner after adaptive.sql.
BEGIN;
SET LOCAL search_path = pg_catalog, public, pg_temp;
DO $$
BEGIN
  IF NOT EXISTS (SELECT FROM pg_proc WHERE oid=to_regprocedure('public.solvio_approve_search(uuid)')
      AND proowner=current_user::regrole AND prosecdef)
    OR NOT EXISTS (SELECT FROM pg_policy WHERE polrelid='public.solvio_labusage'::regclass
      AND polname='usage_followup')
    OR EXISTS (SELECT FROM pg_roles WHERE rolname=current_user AND
      (rolsuper OR rolbypassrls OR rolcreaterole OR rolcreatedb OR rolreplication
       OR current_user IN ('solvio_web','solvio_worker'))) THEN
    RAISE EXCEPTION 'Apply as the migration owner after adaptive.sql';
  END IF;
END $$;

-- No general plan update grant. The worker verifies the generated preview again
-- before retrieval. A revision cannot grant approval or move the expiry.
CREATE FUNCTION public.solvio_revise_followup(job uuid, expected text, terms text[], preview text)
RETURNS boolean LANGUAGE plpgsql SECURITY DEFINER
SET search_path = pg_catalog, public, pg_temp AS $$
BEGIN
  IF terms IS NULL OR array_ndims(terms) IS DISTINCT FROM 1 OR cardinality(terms) <> 2
    OR array_lower(terms,1) <> 1 OR preview IS NULL OR length(preview) NOT BETWEEN 1 AND 256
    OR EXISTS (SELECT FROM unnest(terms) AS item WHERE item IS NULL OR length(item) NOT BETWEEN 1 AND 55)
    THEN RETURN false;
  END IF;
  UPDATE solvio_turn t SET plan=
    jsonb_set(jsonb_set(jsonb_set(t.plan,
      '{decision,terms}', to_jsonb(terms), false),
      '{steps,1,terms}', to_jsonb(terms), false),
      '{queries,1,query}', to_jsonb(preview), false)
    || jsonb_build_object('reviewId',replace(gen_random_uuid()::text,'-',''),
         'modelTerms',coalesce(t.plan->'modelTerms',t.plan#>'{decision,terms}'))
  FROM solvio_conversation c
  WHERE t.id=job AND t.thread_id=c.id AND t.status='awaiting' AND t.mode='investigation'
    AND t.started>statement_timestamp()-interval '24 hours'
    AND t.answer='' AND t.retrieval IS NULL
    AND t.plan->>'checkpoint'='ready' AND t.plan->>'reviewId'=expected
    AND t.plan->'adaptive'='true'::jsonb AND t.plan#>>'{decision,action}'='search'
    AND jsonb_array_length(t.plan->'steps')=2 AND jsonb_array_length(t.plan->'queries')=2
    AND jsonb_array_length(t.plan->'finished')=1
    AND solvio_my_chat(c.owner_id,c.lab_id,c.id,c.project_id);
  RETURN FOUND;
END $$;
REVOKE ALL ON FUNCTION public.solvio_revise_followup(uuid,text,text[],text) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION public.solvio_revise_followup(uuid,text,text[],text) TO solvio_web;
COMMIT;
