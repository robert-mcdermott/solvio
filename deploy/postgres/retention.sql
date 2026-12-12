-- Apply once after migration 0012 and budget.sql as the migration owner.
BEGIN;
SET LOCAL search_path = pg_catalog, public, pg_temp;
LOCK TABLE solvio_lab, solvio_conversation, solvio_turn IN ACCESS EXCLUSIVE MODE;
DO $$
BEGIN
  IF EXISTS (SELECT FROM pg_roles WHERE rolname=current_user AND
             (rolsuper OR rolbypassrls OR rolcreaterole OR rolcreatedb OR rolreplication
              OR current_user IN ('solvio_web','solvio_worker')))
     OR (SELECT count(*) FROM pg_class WHERE relnamespace='public'::regnamespace
         AND relname IN ('solvio_lab','solvio_turn','solvio_conversation')
         AND relowner=current_user::regrole) <> 3
     OR NOT EXISTS (SELECT FROM pg_attribute WHERE attrelid='public.solvio_lab'::regclass
                    AND attname='retention_days' AND NOT attisdropped)
     OR NOT EXISTS (SELECT FROM pg_policy WHERE polrelid='public.solvio_labbudget'::regclass
                    AND polname='budget_job')
     OR EXISTS (SELECT FROM solvio_turn WHERE status='running') THEN
    RAISE EXCEPTION 'Apply as the migration owner after budget.sql with no active jobs';
  END IF;
END $$;

-- Only the owner of the bound workspace may request aggregate counts. No private
-- chat IDs, authors, titles or contents leave this function.
CREATE FUNCTION public.solvio_retention(team uuid, cutoff timestamptz, expected text)
RETURNS TABLE(chats integer, turns bigint, attachments bigint, more boolean, digest text)
LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, public, pg_temp
SET timezone = 'UTC' AS $$
DECLARE
  selected uuid[];
  versions text;
  removed bigint;
BEGIN
  PERFORM 1 FROM solvio_lab l JOIN auth_user u ON u.id=l.owner_id
    WHERE l.id=team AND l.id::text=current_setting('solvio.workspace',true)
      AND u.id=nullif(current_setting('solvio.actor',true),'')::integer AND u.is_active
      AND l.retention_days BETWEEN 1 AND 36500
      AND cutoff=date_trunc('day',statement_timestamp()) - l.retention_days * interval '1 day'
    FOR UPDATE OF l;
  IF NOT FOUND THEN
    RAISE EXCEPTION 'Invalid lab retention scope or policy' USING ERRCODE='42501';
  END IF;
  WITH eligible AS (
    SELECT c.id, c.updated FROM solvio_conversation c
    WHERE c.lab_id=team AND c.updated<cutoff AND NOT EXISTS (
      SELECT FROM solvio_turn t WHERE t.thread_id=c.id AND
        (t.status='running' OR t.created>=cutoff OR t.started>=cutoff))
    ORDER BY c.updated,c.id LIMIT 101 FOR UPDATE OF c
  )
  SELECT (array_agg(id ORDER BY updated,id))[1:100],count(*)>100,
         string_agg(id::text || '/' || extract(epoch FROM updated)::text, ',' ORDER BY updated,id)
    INTO selected,more,versions FROM eligible;
  chats:=coalesce(cardinality(selected),0);
  SELECT count(*),count(t.attachment) INTO turns,attachments FROM solvio_turn t
    WHERE t.thread_id=ANY(selected);
  digest:=encode(sha256(convert_to(concat_ws('|',versions,turns,attachments),'UTF8')),'hex');
  IF expected IS NOT NULL AND expected=digest AND chats>0 THEN
    DELETE FROM solvio_turn WHERE thread_id=ANY(selected);
    GET DIAGNOSTICS removed = ROW_COUNT;
    IF removed<>turns THEN RAISE EXCEPTION 'Retention batch changed'; END IF;
    DELETE FROM solvio_conversation WHERE lab_id=team AND id=ANY(selected);
    GET DIAGNOSTICS removed = ROW_COUNT;
    IF removed<>chats THEN RAISE EXCEPTION 'Retention batch changed'; END IF;
  END IF;
  RETURN NEXT;
END $$;
REVOKE ALL ON FUNCTION public.solvio_retention(uuid,timestamptz,text) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION public.solvio_retention(uuid,timestamptz,text) TO solvio_web;
COMMIT;
