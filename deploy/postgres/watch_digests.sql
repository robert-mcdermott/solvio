-- Apply as migration owner after 0024 and watches.sql.
BEGIN;
SET LOCAL search_path = pg_catalog, public, pg_temp;
REVOKE UPDATE (delivered) ON solvio_literaturewatch FROM solvio_web;
GRANT UPDATE (delivered, through, last_match) ON solvio_literaturewatch TO solvio_worker;

-- Django cannot collect another person's private receipts on project deletion.
-- Cascade inside PostgreSQL even for rows invisible to the deleting role.
DO $cascade$
DECLARE fk record;
BEGIN
  FOR fk IN SELECT conname, pg_get_constraintdef(oid) AS definition
    FROM pg_constraint WHERE conrelid='solvio_watchread'::regclass AND contype='f'
  LOOP
    EXECUTE format('ALTER TABLE solvio_watchread DROP CONSTRAINT %I, ADD CONSTRAINT %I %s',
      fk.conname, fk.conname,
      replace(fk.definition,' DEFERRABLE',' ON DELETE CASCADE DEFERRABLE'));
  END LOOP;
END $cascade$;

REVOKE ALL ON solvio_watchread FROM PUBLIC, solvio_web, solvio_worker;
GRANT SELECT, INSERT, DELETE, UPDATE (delivered) ON solvio_watchread TO solvio_web;
ALTER TABLE solvio_watchread ENABLE ROW LEVEL SECURITY;
ALTER TABLE solvio_watchread FORCE ROW LEVEL SECURITY;
CREATE POLICY receipt_private ON solvio_watchread FOR ALL TO solvio_web
  USING (user_id=nullif(current_setting('solvio.actor',true),'')::integer
    AND EXISTS (SELECT FROM solvio_literaturewatch w WHERE w.id=watch_id))
  WITH CHECK (user_id=nullif(current_setting('solvio.actor',true),'')::integer
    AND EXISTS (SELECT FROM solvio_literaturewatch w WHERE w.id=watch_id
      AND solvio_watchread.delivered<=w.delivered));

CREATE OR REPLACE FUNCTION public.solvio_advance_watch(target uuid, claimed timestamptz, pause boolean)
RETURNS boolean LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, public, pg_temp AS $watch$
BEGIN
  UPDATE solvio_literaturewatch SET started=NULL,
    next_run=CASE WHEN pause THEN NULL
      WHEN last->>'catchingUp'='true' THEN statement_timestamp()+interval '15 minutes'
      ELSE statement_timestamp()+days*interval '24 hours' END
    WHERE id=target AND started=claimed AND next_run<=statement_timestamp();
  RETURN FOUND;
END $watch$;
COMMIT;
