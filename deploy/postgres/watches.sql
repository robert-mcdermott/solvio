-- Apply as migration owner after Django migration 0023 and templates.sql.
BEGIN;
SET LOCAL search_path = pg_catalog, public, pg_temp;
REVOKE ALL ON solvio_literaturewatch FROM PUBLIC, solvio_web, solvio_worker;
GRANT SELECT, INSERT, DELETE ON solvio_literaturewatch TO solvio_web;
GRANT UPDATE (next_run, started, version, authorized_by, policy) ON solvio_literaturewatch TO solvio_web;
GRANT SELECT ON solvio_literaturewatch TO solvio_worker;
GRANT UPDATE (started, version, success, last, seen, digest) ON solvio_literaturewatch TO solvio_worker;
-- On a fresh install Django may already have renamed unread in 0024.
DO $permissions$
BEGIN
  IF EXISTS (SELECT FROM pg_attribute WHERE attrelid='solvio_literaturewatch'::regclass
      AND attname='unread' AND NOT attisdropped) THEN
    GRANT UPDATE (unread) ON solvio_literaturewatch TO solvio_web, solvio_worker;
  END IF;
END $permissions$;
ALTER TABLE solvio_literaturewatch ENABLE ROW LEVEL SECURITY;
ALTER TABLE solvio_literaturewatch FORCE ROW LEVEL SECURITY;
CREATE POLICY watch_read ON solvio_literaturewatch FOR SELECT TO solvio_web
  USING (EXISTS (SELECT FROM solvio_project p WHERE p.id=project_id));
CREATE POLICY watch_add ON solvio_literaturewatch FOR INSERT TO solvio_web
  WITH CHECK (authorized_by=nullif(current_setting('solvio.actor',true),'')::integer
    AND EXISTS (SELECT FROM solvio_project p WHERE p.id=project_id
      AND p.lab_id IS NOT DISTINCT FROM solvio_literaturewatch.lab_id
      AND solvio_project_role(p.id,p.lab_id,p.owner_id) IN ('owner','editor')));
CREATE POLICY watch_edit ON solvio_literaturewatch FOR UPDATE TO solvio_web
  USING (EXISTS (SELECT FROM solvio_project p WHERE p.id=project_id
    AND solvio_project_role(p.id,p.lab_id,p.owner_id) IN ('owner','editor')));
CREATE POLICY watch_delete ON solvio_literaturewatch FOR DELETE TO solvio_web
  USING (EXISTS (SELECT FROM solvio_project p WHERE p.id=project_id
    AND solvio_project_role(p.id,p.lab_id,p.owner_id)='owner'));
CREATE POLICY watch_due ON solvio_literaturewatch FOR SELECT TO solvio_worker
  USING (next_run <= statement_timestamp());
CREATE POLICY watch_run ON solvio_literaturewatch FOR UPDATE TO solvio_worker
  USING (next_run <= statement_timestamp());
-- Finalizing a due watch removes it from the worker's visible rows. Only the
-- fixed transition below may advance its schedule, within the result transaction.
CREATE POLICY watch_internal ON solvio_literaturewatch FOR ALL TO CURRENT_USER
  USING (true) WITH CHECK (true);
CREATE FUNCTION public.solvio_advance_watch(target uuid, claimed timestamptz, pause boolean)
RETURNS boolean LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, public, pg_temp AS $watch$
BEGIN
  UPDATE solvio_literaturewatch SET started=NULL,
    next_run=CASE WHEN pause THEN NULL ELSE statement_timestamp()+days*interval '24 hours' END
    WHERE id=target AND started=claimed AND next_run<=statement_timestamp();
  RETURN FOUND;
END $watch$;
REVOKE ALL ON FUNCTION public.solvio_advance_watch(uuid,timestamptz,boolean) FROM PUBLIC, solvio_web;
GRANT EXECUTE ON FUNCTION public.solvio_advance_watch(uuid,timestamptz,boolean) TO solvio_worker;
COMMIT;
