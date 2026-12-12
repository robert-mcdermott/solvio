-- Apply once after migration 0013 and retention.sql, as the migration owner.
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
     OR EXISTS (SELECT FROM solvio_turn WHERE status='running') THEN
    RAISE EXCEPTION 'Apply as the migration owner after retention.sql with no active jobs';
  END IF;
END $$;

-- Guard both author deletes and cross-author cleanup, including attempts
-- to delete individual turns without deleting the conversation.
CREATE FUNCTION public.solvio_guard_chat_delete() RETURNS trigger
LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, public, pg_temp AS $$
DECLARE
  team uuid;
  held boolean;
BEGIN
  IF TG_TABLE_NAME='solvio_turn' THEN
    SELECT lab_id INTO team FROM solvio_conversation WHERE id=OLD.thread_id;
  ELSE
    team:=OLD.lab_id;
  END IF;
  IF team IS NOT NULL THEN
    SELECT chat_hold INTO held FROM solvio_lab WHERE id=team FOR SHARE;
    IF held THEN
      RAISE EXCEPTION 'Lab chat deletion is on hold' USING ERRCODE='42501';
    END IF;
  END IF;
  RETURN OLD;
END $$;
REVOKE ALL ON FUNCTION public.solvio_guard_chat_delete() FROM PUBLIC;
CREATE TRIGGER protect_held_chat BEFORE DELETE ON solvio_conversation
  FOR EACH ROW EXECUTE FUNCTION public.solvio_guard_chat_delete();
CREATE TRIGGER protect_held_turn BEFORE DELETE ON solvio_turn
  FOR EACH ROW EXECUTE FUNCTION public.solvio_guard_chat_delete();
COMMIT;
