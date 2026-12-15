-- Apply after migration 0030 and multi_step.sql as the migration owner.
BEGIN;
SET LOCAL search_path = pg_catalog, public, pg_temp;

REVOKE ALL ON solvio_trialassessment FROM PUBLIC, solvio_web, solvio_worker;
GRANT SELECT, INSERT, DELETE ON solvio_trialassessment TO solvio_web;

-- Lab retention deletes turns directly in SQL, outside the Django collector.
DO $$
DECLARE fk name;
BEGIN
  SELECT conname INTO STRICT fk FROM pg_constraint
    WHERE conrelid='solvio_trialassessment'::regclass AND contype='f'
      AND confrelid='solvio_turn'::regclass;
  EXECUTE format('ALTER TABLE solvio_trialassessment DROP CONSTRAINT %I',fk);
  ALTER TABLE solvio_trialassessment ADD CONSTRAINT trial_review_turn
    FOREIGN KEY (turn_id) REFERENCES solvio_turn(id)
    ON DELETE CASCADE DEFERRABLE INITIALLY DEFERRED;
END $$;

-- Visibility inherits the owner's workspace and project restrictions on the parent turn.
ALTER TABLE solvio_trialassessment ENABLE ROW LEVEL SECURITY;
ALTER TABLE solvio_trialassessment FORCE ROW LEVEL SECURITY;
CREATE POLICY trial_read ON solvio_trialassessment FOR SELECT TO solvio_web
  USING (EXISTS (SELECT FROM solvio_turn t WHERE t.id=turn_id));
CREATE POLICY trial_add ON solvio_trialassessment FOR INSERT TO solvio_web
  WITH CHECK (EXISTS (SELECT FROM solvio_turn t WHERE t.id=turn_id AND t.status='complete'
    AND t.mode='investigation' AND t.plan ? 'registration' AND t.plan->>'checkpoint'='approved'));
CREATE POLICY trial_remove ON solvio_trialassessment FOR DELETE TO solvio_web
  USING (EXISTS (SELECT FROM solvio_turn t WHERE t.id=turn_id));
COMMIT;
