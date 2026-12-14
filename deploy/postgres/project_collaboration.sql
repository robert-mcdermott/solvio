-- Apply once after migration 0027 and screening_rounds.sql, with services stopped.
BEGIN;
SET LOCAL search_path = pg_catalog, public, pg_temp;

REVOKE ALL ON solvio_screeningresolution, solvio_sharedchat FROM PUBLIC, solvio_web, solvio_worker;
GRANT SELECT, INSERT, DELETE ON solvio_screeningresolution, solvio_sharedchat TO solvio_web;
ALTER TABLE solvio_screeningresolution ENABLE ROW LEVEL SECURITY;
ALTER TABLE solvio_screeningresolution FORCE ROW LEVEL SECURITY;
CREATE POLICY resolution_read ON solvio_screeningresolution FOR SELECT TO solvio_web
  USING (EXISTS (SELECT FROM solvio_screeninground r WHERE r.id=screening_id));
CREATE POLICY resolution_add ON solvio_screeningresolution FOR INSERT TO solvio_web
  WITH CHECK (EXISTS (SELECT FROM solvio_screeninground r
                       WHERE r.id=screening_id AND r.submitted IS NOT NULL));
CREATE POLICY resolution_remove ON solvio_screeningresolution FOR DELETE TO solvio_web
  USING (EXISTS (SELECT FROM solvio_screeninground r JOIN solvio_project p ON p.id=r.project_id
                 WHERE r.id=screening_id AND solvio_project_role(p.id,p.lab_id,p.owner_id)='owner'));

-- Restricted retention uses SQL to remove original conversations, outside Django's collector.
DO $$
DECLARE fk name;
BEGIN
  SELECT conname INTO STRICT fk FROM pg_constraint
    WHERE conrelid='solvio_sharedchat'::regclass AND contype='f'
      AND confrelid='solvio_conversation'::regclass;
  EXECUTE format('ALTER TABLE solvio_sharedchat DROP CONSTRAINT %I',fk);
  ALTER TABLE solvio_sharedchat ADD CONSTRAINT shared_original
    FOREIGN KEY (thread_id) REFERENCES solvio_conversation(id)
    ON DELETE CASCADE DEFERRABLE INITIALLY DEFERRED;
END $$;

ALTER TABLE solvio_sharedchat ENABLE ROW LEVEL SECURITY;
ALTER TABLE solvio_sharedchat FORCE ROW LEVEL SECURITY;
CREATE POLICY shared_read ON solvio_sharedchat FOR SELECT TO solvio_web
  USING (EXISTS (SELECT FROM solvio_project p WHERE p.id=project_id AND p.lab_id IS NOT NULL));
CREATE POLICY shared_add ON solvio_sharedchat FOR INSERT TO solvio_web
  WITH CHECK (author=nullif(current_setting('solvio.actor',true),'')::integer
    AND EXISTS (SELECT FROM solvio_project p JOIN solvio_conversation c ON c.project_id=p.id
       WHERE p.id=solvio_sharedchat.project_id AND c.id=thread_id AND c.owner_id=author
         AND p.lab_id=c.lab_id AND solvio_project_role(p.id,p.lab_id,p.owner_id) IN ('owner','editor')));
CREATE POLICY shared_remove ON solvio_sharedchat FOR DELETE TO solvio_web
  USING (EXISTS (SELECT FROM solvio_project p WHERE p.id=project_id AND p.lab_id IS NOT NULL
     AND (author=nullif(current_setting('solvio.actor',true),'')::integer
       OR solvio_project_role(p.id,p.lab_id,p.owner_id)='owner')));
COMMIT;
