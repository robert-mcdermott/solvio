-- Second, additive stage. Apply once as the non-superuser migration owner
-- after workspace.sql, with services stopped and the queue drained.
BEGIN;
SET LOCAL search_path = pg_catalog, public, pg_temp;
LOCK TABLE solvio_turn IN ACCESS EXCLUSIVE MODE;
DO $$
BEGIN
  IF EXISTS (SELECT FROM pg_roles WHERE rolname = current_user AND
             (rolsuper OR rolbypassrls OR rolcreaterole OR rolcreatedb OR rolreplication OR current_user IN ('solvio_web','solvio_worker')))
     OR (SELECT count(*) FROM pg_class WHERE relnamespace = 'public'::regnamespace
         AND relname IN ('solvio_conversation','solvio_turn','solvio_labevent','solvio_project','solvio_lab')
         AND relowner = current_user::regrole) <> 5
     OR EXISTS (SELECT FROM pg_class WHERE relnamespace='public'::regnamespace AND relrowsecurity
                AND relname IN ('solvio_conversation','solvio_turn','solvio_labevent'))
     OR NOT EXISTS (SELECT FROM pg_policies WHERE schemaname='public'
                    AND tablename='solvio_project' AND policyname='project_read')
     OR EXISTS (SELECT FROM pg_policies WHERE schemaname='public'
                AND tablename IN ('solvio_conversation','solvio_turn','solvio_labevent'))
     OR EXISTS (SELECT FROM solvio_turn WHERE status='running') THEN
    RAISE EXCEPTION 'Use the migration owner after workspace.sql with no active jobs or existing research policies';
  END IF;
END $$;

-- Internal helpers run with a fixed search path and no PUBLIC privileges.
-- Explicit owner policies let them check historical origins without recursive RLS.
ALTER TABLE solvio_conversation ENABLE ROW LEVEL SECURITY;
ALTER TABLE solvio_conversation FORCE ROW LEVEL SECURITY;
ALTER TABLE solvio_turn ENABLE ROW LEVEL SECURITY;
ALTER TABLE solvio_turn FORCE ROW LEVEL SECURITY;
CREATE POLICY conversation_internal ON solvio_conversation TO CURRENT_USER USING (true);
CREATE POLICY turn_internal ON solvio_turn TO CURRENT_USER USING (true);

CREATE FUNCTION public.solvio_chat_access(actor_id integer, team uuid, chat uuid, project uuid)
RETURNS boolean LANGUAGE sql STABLE SET search_path = pg_catalog, public, pg_temp AS $$
  SELECT EXISTS (SELECT FROM auth_user u WHERE u.id=actor_id AND u.is_active)
    AND (team IS NULL OR EXISTS (SELECT FROM solvio_lab l WHERE l.id=team AND l.owner_id=actor_id)
      OR EXISTS (
        SELECT FROM solvio_membership m WHERE m.lab_id=team AND m.user_id=actor_id
        AND m.role IN ('editor','reader')
        AND NOT EXISTS (
          SELECT FROM solvio_projectrestriction r WHERE r.lab_id=team
          AND (r.project_id=project OR EXISTS (
            SELECT FROM solvio_turn t WHERE t.thread_id=chat AND t.project_origin=r.project_id))
          AND NOT EXISTS (
            SELECT FROM solvio_projectrestriction_members g
            WHERE g.projectrestriction_id=r.project_id AND g.membership_id=m.id)
        )
      ))
$$;
REVOKE ALL ON FUNCTION public.solvio_chat_access(integer,uuid,uuid,uuid) FROM PUBLIC;

CREATE FUNCTION public.solvio_my_chat(actor_id integer, team uuid, chat uuid, project uuid)
RETURNS boolean LANGUAGE sql STABLE SECURITY DEFINER
SET search_path = pg_catalog, public, pg_temp AS $$
  SELECT actor_id = nullif(current_setting('solvio.actor', true), '')::integer
    AND coalesce(team::text, 'personal') = current_setting('solvio.workspace', true)
    AND solvio_chat_access(actor_id, team, chat, project)
$$;
REVOKE ALL ON FUNCTION public.solvio_my_chat(integer,uuid,uuid,uuid) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION public.solvio_my_chat(integer,uuid,uuid,uuid) TO solvio_web;

REVOKE UPDATE ON solvio_conversation, solvio_turn FROM solvio_web;
GRANT UPDATE (title, updated, project_id) ON solvio_conversation TO solvio_web;
GRANT UPDATE (status, notice) ON solvio_turn TO solvio_web;
CREATE POLICY conversation_private ON solvio_conversation TO solvio_web
  USING (solvio_my_chat(owner_id, lab_id, id, project_id))
  WITH CHECK (solvio_my_chat(owner_id, lab_id, id, project_id)
    AND (project_id IS NULL OR EXISTS (SELECT FROM solvio_project p WHERE p.id=project_id)));

CREATE POLICY turn_read ON solvio_turn FOR SELECT TO solvio_web
  USING (EXISTS (SELECT FROM solvio_conversation c WHERE c.id=thread_id));
CREATE POLICY turn_create ON solvio_turn FOR INSERT TO solvio_web
  WITH CHECK (status='running' AND started IS NULL AND EXISTS (
    SELECT FROM solvio_conversation c WHERE c.id=thread_id
      AND c.project_id IS NOT DISTINCT FROM project_origin));
CREATE POLICY turn_stop ON solvio_turn FOR UPDATE TO solvio_web
  USING (status='running' AND EXISTS (SELECT FROM solvio_conversation c WHERE c.id=thread_id))
  WITH CHECK (status='stopped' AND EXISTS (SELECT FROM solvio_conversation c WHERE c.id=thread_id));
CREATE POLICY turn_delete ON solvio_turn FOR DELETE TO solvio_web
  USING (EXISTS (SELECT FROM solvio_conversation c WHERE c.id=thread_id));

ALTER TABLE solvio_labevent ENABLE ROW LEVEL SECURITY;
ALTER TABLE solvio_labevent FORCE ROW LEVEL SECURITY;
CREATE POLICY event_owner ON solvio_labevent FOR SELECT TO solvio_web
  USING (lab_id::text=current_setting('solvio.workspace', true) AND EXISTS (
    SELECT FROM solvio_lab l JOIN auth_user u ON u.id=l.owner_id
    WHERE l.id=lab_id AND u.is_active AND u.id=nullif(current_setting('solvio.actor', true),'')::integer));
CREATE POLICY event_record ON solvio_labevent FOR INSERT TO solvio_web
  WITH CHECK (lab_id::text=current_setting('solvio.workspace', true) AND EXISTS (
    SELECT FROM auth_user u JOIN solvio_lab l ON l.id=solvio_labevent.lab_id
    WHERE u.id=nullif(current_setting('solvio.actor', true),'')::integer
      AND u.is_active AND u.username=actor AND (u.id=l.owner_id OR EXISTS (
        SELECT FROM solvio_membership m WHERE m.lab_id=l.id AND m.user_id=u.id))));

-- Owner actions must still affect other members without exposing their chats.
CREATE FUNCTION public.solvio_detach_project() RETURNS trigger LANGUAGE plpgsql SECURITY DEFINER
SET search_path = pg_catalog, public, pg_temp AS $$
BEGIN
  UPDATE solvio_conversation SET project_id=NULL WHERE project_id=OLD.id;
  RETURN OLD;
END $$;
REVOKE ALL ON FUNCTION public.solvio_detach_project() FROM PUBLIC;
CREATE TRIGGER detach_chats BEFORE DELETE ON solvio_project
  FOR EACH ROW EXECUTE FUNCTION public.solvio_detach_project();

-- Lab edits update the revision last, after membership, grants and policy changes.
CREATE FUNCTION public.solvio_review_runs() RETURNS trigger LANGUAGE plpgsql SECURITY DEFINER
SET search_path = pg_catalog, public, pg_temp AS $$
BEGIN
  UPDATE solvio_turn t SET status='stopped', notice='Workspace access or model policy changed.'
  FROM solvio_conversation c WHERE t.thread_id=c.id AND c.lab_id=NEW.id AND t.status='running'
    AND (NOT solvio_chat_access(c.owner_id, c.lab_id, c.id, c.project_id)
      OR NEW.policy -> t.route ->> 'fingerprint' IS DISTINCT FROM t.route_fingerprint
      OR (t.reasoning <> 'default' AND
          NOT coalesce((NEW.policy -> t.route -> 'levels') ? t.reasoning, false)));
  RETURN NEW;
END $$;
REVOKE ALL ON FUNCTION public.solvio_review_runs() FROM PUBLIC;
CREATE TRIGGER review_runs AFTER UPDATE OF revision ON solvio_lab
  FOR EACH ROW EXECUTE FUNCTION public.solvio_review_runs();

-- A lease is unique to one claimed run. Neither login can read the lease table.
CREATE TABLE public.solvio_job_lease (
  run_id uuid PRIMARY KEY REFERENCES solvio_turn(id) ON DELETE CASCADE,
  token uuid UNIQUE NOT NULL DEFAULT gen_random_uuid(),
  deadline timestamptz NOT NULL
);
REVOKE ALL ON solvio_job_lease FROM PUBLIC, solvio_web, solvio_worker;
CREATE FUNCTION public.solvio_claim() RETURNS TABLE (job uuid, secret uuid)
LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, public, pg_temp AS $$
DECLARE candidate uuid;
BEGIN
  LOOP
    SELECT t.id INTO candidate FROM solvio_turn t
    WHERE t.status='running' AND t.started IS NULL ORDER BY t.created,t.id
    LIMIT 1 FOR UPDATE SKIP LOCKED;
    IF NOT FOUND THEN RETURN; END IF;
    IF EXISTS (SELECT FROM solvio_turn t JOIN solvio_conversation c ON c.id=t.thread_id
               WHERE t.id=candidate AND solvio_chat_access(c.owner_id,c.lab_id,c.id,c.project_id)) THEN
      UPDATE solvio_turn SET started=statement_timestamp() WHERE id=candidate;
      RETURN QUERY INSERT INTO solvio_job_lease (run_id,deadline)
        VALUES (candidate,statement_timestamp()+interval '4 minutes') RETURNING run_id,token;
      RETURN;
    END IF;
    UPDATE solvio_turn SET status='stopped',notice='Workspace access changed.' WHERE id=candidate;
  END LOOP;
END $$;
REVOKE ALL ON FUNCTION public.solvio_claim() FROM PUBLIC;
GRANT EXECUTE ON FUNCTION public.solvio_claim() TO solvio_worker;

CREATE FUNCTION public.solvio_expire_jobs() RETURNS void LANGUAGE sql SECURITY DEFINER
SET search_path = pg_catalog, public, pg_temp AS $$
  UPDATE solvio_turn SET status='failed',notice='The worker was interrupted. Review the partial output and retry.'
    WHERE status='running' AND started < statement_timestamp()-interval '4 minutes'
$$;
REVOKE ALL ON FUNCTION public.solvio_expire_jobs() FROM PUBLIC;
GRANT EXECUTE ON FUNCTION public.solvio_expire_jobs() TO solvio_worker;

CREATE FUNCTION public.solvio_finish_job() RETURNS trigger LANGUAGE plpgsql SECURITY DEFINER
SET search_path = pg_catalog, public, pg_temp AS $$
BEGIN
  DELETE FROM solvio_job_lease WHERE run_id=NEW.id;
  RETURN NEW;
END $$;
REVOKE ALL ON FUNCTION public.solvio_finish_job() FROM PUBLIC;
CREATE TRIGGER finish_job AFTER UPDATE OF status ON solvio_turn
  FOR EACH ROW WHEN (NEW.status <> 'running') EXECUTE FUNCTION public.solvio_finish_job();

CREATE FUNCTION public.solvio_assigned(field text) RETURNS uuid LANGUAGE sql STABLE SECURITY DEFINER
SET search_path = pg_catalog, public, pg_temp AS $$
  SELECT CASE field WHEN 'run' THEN t.id WHEN 'thread' THEN t.thread_id END
  FROM solvio_job_lease j JOIN solvio_turn t ON t.id=j.run_id
  JOIN solvio_conversation c ON c.id=t.thread_id
  WHERE j.token=nullif(current_setting('solvio.lease',true),'')::uuid
    AND j.deadline>statement_timestamp() AND t.status='running'
    AND solvio_chat_access(c.owner_id,c.lab_id,c.id,c.project_id)
$$;
REVOKE ALL ON FUNCTION public.solvio_assigned(text) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION public.solvio_assigned(text) TO solvio_worker;
REVOKE UPDATE (started) ON solvio_turn FROM solvio_worker;
CREATE POLICY conversation_job ON solvio_conversation FOR SELECT TO solvio_worker
  USING (id=(SELECT solvio_assigned('thread')));
CREATE POLICY turn_job_read ON solvio_turn FOR SELECT TO solvio_worker
  USING (id=(SELECT solvio_assigned('run'))
      OR (status='complete' AND thread_id=(SELECT solvio_assigned('thread'))));
CREATE POLICY turn_job_write ON solvio_turn FOR UPDATE TO solvio_worker
  USING (id=(SELECT solvio_assigned('run')) AND status='running')
  WITH CHECK (id=(SELECT solvio_assigned('run')) AND status IN ('running','complete','stopped','failed'));
COMMIT;
