-- Apply once after migration 0016 and recovery.sql, as the migration owner.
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
     OR NOT EXISTS (SELECT FROM pg_constraint WHERE conrelid='public.solvio_lab'::regclass
                    AND conname='scheduled_cleanup_requires_policy')
     OR NOT EXISTS (SELECT FROM pg_proc WHERE oid=to_regprocedure('public.solvio_retention(uuid,timestamptz,text)')
                    AND proowner=current_user::regrole AND prosecdef)
     OR NOT EXISTS (SELECT FROM pg_trigger WHERE tgrelid='public.solvio_turn'::regclass
                    AND tgname='protect_held_turn')
     OR NOT EXISTS (SELECT FROM pg_indexes WHERE schemaname='public'
                    AND indexname='one_running_turn' AND indexdef LIKE '%awaiting%')
     OR NOT EXISTS (SELECT FROM pg_proc WHERE oid=to_regprocedure('public.solvio_approve_search(uuid)')
                    AND proowner=current_user::regrole AND prosecdef)
     OR NOT EXISTS (SELECT FROM pg_indexes WHERE schemaname='public' AND tablename='solvio_turn'
                    AND indexname='active_retrieval')
     OR NOT has_column_privilege('solvio_worker','public.solvio_turn','retrieval','UPDATE')
     OR NOT EXISTS (SELECT FROM pg_indexes WHERE schemaname='public' AND tablename='solvio_turn'
                    AND indexname='unread_turns')
     OR EXISTS (SELECT FROM solvio_turn WHERE status='running') THEN
    RAISE EXCEPTION 'Apply as the migration owner after recovery.sql with no active jobs';
  END IF;
END $$;

GRANT UPDATE (unread_since) ON solvio_turn TO solvio_worker;

-- Restricted web sessions may clear only the matching notification on a
-- visible turn. An old approval alert cannot dismiss the subsequent result.
CREATE FUNCTION public.solvio_acknowledge(jobs uuid[], expected text[]) RETURNS void
LANGUAGE sql SECURITY DEFINER SET search_path = pg_catalog, public, pg_temp AS $$
  UPDATE solvio_turn t SET unread_since=NULL
  FROM solvio_conversation c, unnest(jobs,expected) AS item(job,state)
  WHERE t.id=item.job AND t.thread_id=c.id AND t.status=item.state
    AND cardinality(jobs) BETWEEN 1 AND 20 AND cardinality(jobs)=cardinality(expected)
    AND t.status IN ('awaiting','complete','failed') AND t.unread_since IS NOT NULL
    AND solvio_my_chat(c.owner_id,c.lab_id,c.id,c.project_id)
$$;
REVOKE ALL ON FUNCTION public.solvio_acknowledge(uuid[],text[]) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION public.solvio_acknowledge(uuid[],text[]) TO solvio_web;

-- Record worker-loss failures in the same transaction as the terminal state.
CREATE OR REPLACE FUNCTION public.solvio_expire_jobs() RETURNS void LANGUAGE sql SECURITY DEFINER
SET search_path = pg_catalog, public, pg_temp AS $$
  WITH resumed AS (
    UPDATE solvio_turn SET started=NULL, stage='Resuming saved search',
      plan=plan || '{"recovered":true}'::jsonb
    WHERE status='running' AND retrieval IS NOT NULL AND answer='' AND NOT (plan ? 'recovered')
      AND started < statement_timestamp()-interval '4 minutes'
      AND started >= statement_timestamp()-interval '24 hours'
    RETURNING id
  )
  DELETE FROM solvio_job_lease j USING resumed WHERE j.run_id=resumed.id;

  UPDATE solvio_turn SET status='failed',unread_since=statement_timestamp(),
    notice='The worker was interrupted. Review the partial output and retry.'
    WHERE status='running' AND started < statement_timestamp()-interval '4 minutes';
  UPDATE solvio_turn SET status='stopped',notice='Search approval expired. Submit the question again to start a new search.'
    WHERE status='awaiting' AND started <= statement_timestamp()-interval '24 hours';
  UPDATE solvio_turn SET retrieval=NULL WHERE retrieval IS NOT NULL AND status<>'running'
$$;
COMMIT;
