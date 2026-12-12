-- Apply once after migration 0014 and holds.sql, as the migration owner.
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
     OR EXISTS (SELECT FROM solvio_turn WHERE status IN ('running','awaiting')) THEN
    RAISE EXCEPTION 'Apply as the migration owner after holds.sql with no active jobs';
  END IF;
END $$;

ALTER POLICY turn_job_write ON solvio_turn
  WITH CHECK (id=(SELECT solvio_assigned('run')) AND status IN ('running','awaiting','complete','stopped','failed'));
ALTER POLICY turn_stop ON solvio_turn
  USING (status IN ('running','awaiting') AND EXISTS (SELECT FROM solvio_conversation c WHERE c.id=thread_id));

-- No web UPDATE privileges on plan, started or stage. Only the original private
-- chat owner can requeue the same unexpired, worker-produced plan.
CREATE FUNCTION public.solvio_approve_search(job uuid) RETURNS boolean LANGUAGE plpgsql SECURITY DEFINER
SET search_path = pg_catalog, public, pg_temp AS $$
BEGIN
  UPDATE solvio_turn t SET status='running', started=NULL, stage='Queued',
    plan=t.plan || '{"checkpoint":"approved"}'::jsonb
  FROM solvio_conversation c WHERE t.id=job AND t.thread_id=c.id AND t.status='awaiting'
    AND t.plan->>'checkpoint'='ready' AND t.started>statement_timestamp()-interval '24 hours'
    AND solvio_my_chat(c.owner_id,c.lab_id,c.id,c.project_id);
  RETURN FOUND;
END $$;
REVOKE ALL ON FUNCTION public.solvio_approve_search(uuid) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION public.solvio_approve_search(uuid) TO solvio_web;

CREATE OR REPLACE FUNCTION public.solvio_review_runs() RETURNS trigger LANGUAGE plpgsql SECURITY DEFINER
SET search_path = pg_catalog, public, pg_temp AS $$
BEGIN
  UPDATE solvio_turn t SET status='stopped', notice='Workspace access or model policy changed.'
  FROM solvio_conversation c WHERE t.thread_id=c.id AND c.lab_id=NEW.id AND t.status IN ('running','awaiting')
    AND (NOT solvio_chat_access(c.owner_id, c.lab_id, c.id, c.project_id)
      OR NEW.policy -> t.route ->> 'fingerprint' IS DISTINCT FROM t.route_fingerprint
      OR (t.reasoning <> 'default' AND
          NOT coalesce((NEW.policy -> t.route -> 'levels') ? t.reasoning, false)));
  RETURN NEW;
END $$;

CREATE OR REPLACE FUNCTION public.solvio_stop_searches() RETURNS trigger LANGUAGE plpgsql SECURITY DEFINER
SET search_path = pg_catalog, public, pg_temp AS $$
BEGIN
  UPDATE solvio_turn t SET status='stopped', notice='Lab search permissions changed.'
  FROM solvio_conversation c WHERE t.thread_id=c.id AND c.lab_id=NEW.id
    AND t.status IN ('running','awaiting') AND t.mode NOT IN ('chat','collection');
  RETURN NEW;
END $$;

CREATE OR REPLACE FUNCTION public.solvio_expire_jobs() RETURNS void LANGUAGE sql SECURITY DEFINER
SET search_path = pg_catalog, public, pg_temp AS $$
  UPDATE solvio_turn SET status='failed',notice='The worker was interrupted. Review the partial output and retry.'
    WHERE status='running' AND started < statement_timestamp()-interval '4 minutes';
  UPDATE solvio_turn SET status='stopped',notice='Search approval expired. Submit the question again to start a new search.'
    WHERE status='awaiting' AND started <= statement_timestamp()-interval '24 hours'
$$;
COMMIT;
