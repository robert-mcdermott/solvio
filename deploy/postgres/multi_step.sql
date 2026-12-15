-- Apply once after screening_conflicts.sql as the migration owner.
BEGIN;
SET LOCAL search_path = pg_catalog, public, pg_temp;
DO $$
BEGIN
  IF NOT EXISTS (SELECT FROM pg_policy WHERE polrelid='solvio_screeningconflictreview'::regclass
                 AND polname='conflict_read')
     OR NOT EXISTS (SELECT FROM pg_class WHERE oid='solvio_labusage'::regclass
                    AND relowner=current_user::regrole) THEN
    RAISE EXCEPTION 'Apply as the migration owner after screening_conflicts.sql';
  END IF;
END $$;

-- The second decision is metered before the next proposal is written.
CREATE POLICY usage_multi_step ON solvio_labusage FOR INSERT TO solvio_worker
  WITH CHECK (stage='followup2' AND run_id=solvio_assigned('run')
    AND EXISTS (SELECT FROM solvio_turn t JOIN solvio_conversation c ON t.thread_id=c.id
        WHERE t.id=solvio_labusage.run_id AND c.lab_id=solvio_labusage.lab_id
          AND t.mode='investigation' AND t.plan->'adaptive'='true'::jsonb
          AND t.plan->'multiStep'='true'::jsonb AND t.plan->>'checkpoint'='approved'
          AND t.plan#>>'{decision,action}'='search' AND NOT (t.plan ? 'nextDecision')
          AND jsonb_array_length(t.plan->'finished')=2 AND t.retrieval IS NULL
          AND t.answer='' AND t.status='running'
          AND t.route=solvio_labusage.route AND t.provider=solvio_labusage.provider
          AND t.model=solvio_labusage.model));
COMMIT;
