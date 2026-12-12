-- Apply once after migration 0009 and research.sql as the migration owner.
BEGIN;
SET LOCAL search_path = pg_catalog, public, pg_temp;
LOCK TABLE solvio_lab, solvio_turn IN ACCESS EXCLUSIVE MODE;
DO $$
BEGIN
  IF EXISTS (SELECT FROM pg_roles WHERE rolname=current_user AND
             (rolsuper OR rolbypassrls OR rolcreaterole OR rolcreatedb OR rolreplication
              OR current_user IN ('solvio_web','solvio_worker')))
     OR (SELECT count(*) FROM pg_class WHERE relnamespace='public'::regnamespace
         AND relname IN ('solvio_lab','solvio_turn','solvio_conversation')
         AND relowner=current_user::regrole) <> 3
     OR NOT EXISTS (SELECT FROM pg_trigger WHERE tgrelid='public.solvio_lab'::regclass
                    AND tgname='review_runs' AND tgenabled IN ('O','A'))
     OR EXISTS (SELECT FROM solvio_turn WHERE status='running') THEN
    RAISE EXCEPTION 'Apply as the migration owner after research.sql with no active jobs';
  END IF;
END $$;

-- An owner can cancel searches through a policy change without reading private chats.
CREATE FUNCTION public.solvio_stop_searches() RETURNS trigger LANGUAGE plpgsql SECURITY DEFINER
SET search_path = pg_catalog, public, pg_temp AS $$
BEGIN
  UPDATE solvio_turn t SET status='stopped', notice='Lab search permissions changed.'
  FROM solvio_conversation c WHERE t.thread_id=c.id AND c.lab_id=NEW.id
    AND t.status='running' AND t.mode NOT IN ('chat','collection');
  RETURN NEW;
END $$;
REVOKE ALL ON FUNCTION public.solvio_stop_searches() FROM PUBLIC;
CREATE TRIGGER stop_searches AFTER UPDATE OF search_policy ON solvio_lab
  FOR EACH ROW WHEN (OLD.search_policy IS DISTINCT FROM NEW.search_policy)
  EXECUTE FUNCTION public.solvio_stop_searches();
COMMIT;
