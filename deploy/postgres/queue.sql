-- Apply once after migration 0017 and notifications.sql as the migration owner.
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
     OR NOT EXISTS (SELECT FROM pg_proc WHERE oid=to_regprocedure('public.solvio_acknowledge(uuid[],text[])')
                    AND proowner=current_user::regrole AND prosecdef)
     OR EXISTS (SELECT FROM solvio_turn WHERE status='running') THEN
    RAISE EXCEPTION 'Apply as the migration owner after notifications.sql with no active jobs';
  END IF;
END $$;

REVOKE ALL ON solvio_queuedispatch FROM PUBLIC, solvio_web, solvio_worker;
-- Keep the original profile marker but close the previous FIFO entry point.
REVOKE ALL ON FUNCTION public.solvio_claim() FROM PUBLIC, solvio_web, solvio_worker;

CREATE FUNCTION public.solvio_claim(workspace_limit integer) RETURNS TABLE (job uuid, secret uuid)
LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, public, pg_temp AS $$
DECLARE
  candidate uuid;
  scope_key text;
  claimed_at timestamptz;
BEGIN
  IF workspace_limit IS NULL OR workspace_limit < 0 THEN
    RAISE EXCEPTION 'Invalid workspace concurrency';
  END IF;
  IF NOT EXISTS (SELECT FROM solvio_turn WHERE status='running' AND started IS NULL) THEN
    RETURN;
  END IF;
  -- Only claims serialize. Each selection sees the previous committed allocation.
  PERFORM pg_advisory_xact_lock(1936682092, 1);
  LOOP
    WITH live AS (
        SELECT t.id, t.created, t.started,
               COALESCE('lab:' || c.lab_id, 'user:' || c.owner_id) AS workspace
        FROM solvio_turn t JOIN solvio_conversation c ON c.id=t.thread_id
        WHERE t.status='running'
    ), ranked AS (
        SELECT live.*, count(started) OVER (PARTITION BY workspace) AS active
        FROM live
    )
    SELECT q.id, q.workspace INTO candidate, scope_key
    FROM ranked q
    LEFT JOIN solvio_queuedispatch d ON d.workspace=q.workspace
    JOIN solvio_turn t ON t.id=q.id
    WHERE q.started IS NULL AND t.status='running' AND t.started IS NULL
      AND (workspace_limit=0 OR q.active<workspace_limit)
    ORDER BY q.active,
             CASE WHEN d.served>q.created THEN d.served ELSE q.created END,
             q.created, q.id
    LIMIT 1 FOR UPDATE OF t SKIP LOCKED;
    IF NOT FOUND THEN RETURN; END IF;
    IF EXISTS (SELECT FROM solvio_turn t JOIN solvio_conversation c ON c.id=t.thread_id
               WHERE t.id=candidate AND solvio_chat_access(c.owner_id,c.lab_id,c.id,c.project_id)) THEN
      claimed_at := clock_timestamp();
      UPDATE solvio_turn SET started=claimed_at WHERE id=candidate;
      INSERT INTO solvio_queuedispatch (workspace,served) VALUES (scope_key,claimed_at)
        ON CONFLICT (workspace) DO UPDATE SET served=excluded.served;
      RETURN QUERY INSERT INTO solvio_job_lease (run_id,deadline)
        VALUES (candidate,claimed_at+interval '4 minutes') RETURNING run_id,token;
      RETURN;
    END IF;
    UPDATE solvio_turn SET status='stopped',notice='Workspace access changed.' WHERE id=candidate;
  END LOOP;
END $$;
REVOKE ALL ON FUNCTION public.solvio_claim(integer) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION public.solvio_claim(integer) TO solvio_worker;

ALTER FUNCTION public.solvio_expire_jobs() RENAME TO solvio_expire_runs;
REVOKE ALL ON FUNCTION public.solvio_expire_runs() FROM PUBLIC, solvio_web, solvio_worker;
CREATE FUNCTION public.solvio_expire_jobs() RETURNS void LANGUAGE sql SECURITY DEFINER
SET search_path = pg_catalog, public, pg_temp AS $$
  SELECT public.solvio_expire_runs();
  DELETE FROM solvio_queuedispatch WHERE workspace NOT IN (
      SELECT COALESCE('lab:' || c.lab_id, 'user:' || c.owner_id)
      FROM solvio_turn t JOIN solvio_conversation c ON c.id=t.thread_id
      WHERE t.status='running' AND t.started IS NULL
  );
$$;
REVOKE ALL ON FUNCTION public.solvio_expire_jobs() FROM PUBLIC;
GRANT EXECUTE ON FUNCTION public.solvio_expire_jobs() TO solvio_worker;
COMMIT;
