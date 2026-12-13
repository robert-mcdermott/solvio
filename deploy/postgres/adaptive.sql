-- Apply once as the migration owner after analysis.sql.
BEGIN;
SET LOCAL search_path = pg_catalog, public, pg_temp;
CREATE POLICY usage_followup ON solvio_labusage FOR INSERT TO solvio_worker
  WITH CHECK (stage='followup' AND run_id=solvio_assigned('run')
    AND EXISTS (SELECT FROM solvio_turn t JOIN solvio_conversation c ON t.thread_id=c.id
        WHERE t.id=solvio_labusage.run_id AND c.lab_id=solvio_labusage.lab_id
          AND t.mode='investigation' AND t.plan->>'adaptive'='true'
          AND t.route=solvio_labusage.route AND t.provider=solvio_labusage.provider
          AND t.model=solvio_labusage.model));
COMMIT;
