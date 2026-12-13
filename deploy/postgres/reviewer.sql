-- Apply as migration owner after 0025 and watch_digests.sql with the queue drained.
BEGIN;
SET LOCAL search_path = pg_catalog, public, pg_temp;
LOCK TABLE solvio_lab, solvio_turn IN ACCESS EXCLUSIVE MODE;
DO $$
BEGIN
  IF EXISTS (SELECT FROM solvio_turn WHERE status IN ('running','awaiting')) THEN
    RAISE EXCEPTION 'Drain active searches before enabling citation reviewers';
  END IF;
END $$;

-- The answer route cannot claim a separate review charge. Pre-upgrade runs
-- without a saved reviewer used the answer route for all model stages.
ALTER POLICY usage_job ON solvio_labusage WITH CHECK (
    stage IN ('planning','answer') AND run_id=solvio_assigned('run')
    AND EXISTS (SELECT FROM solvio_turn t JOIN solvio_conversation c ON t.thread_id=c.id
        WHERE t.id=solvio_labusage.run_id AND c.lab_id=solvio_labusage.lab_id
          AND t.route=solvio_labusage.route AND t.provider=solvio_labusage.provider
          AND t.model=solvio_labusage.model));

CREATE POLICY usage_reviewer ON solvio_labusage FOR INSERT TO solvio_worker
  WITH CHECK (stage='review' AND run_id=solvio_assigned('run')
    AND EXISTS (SELECT FROM solvio_turn t JOIN solvio_conversation c ON t.thread_id=c.id
        WHERE t.id=solvio_labusage.run_id AND c.lab_id=solvio_labusage.lab_id
          AND t.mode IN ('deep','investigation')
          AND CASE WHEN t.reviewer IS NULL THEN
            t.route=solvio_labusage.route AND t.provider=solvio_labusage.provider
            AND t.model=solvio_labusage.model
          ELSE t.reviewer->>'route'=solvio_labusage.route
            AND t.reviewer->>'provider'=solvio_labusage.provider
            AND t.reviewer->>'model'=solvio_labusage.model END));

CREATE OR REPLACE FUNCTION public.solvio_review_runs() RETURNS trigger LANGUAGE plpgsql SECURITY DEFINER
SET search_path = pg_catalog, public, pg_temp AS $$
BEGIN
  UPDATE solvio_turn t SET status='stopped', notice='Workspace access or model policy changed.'
  FROM solvio_conversation c WHERE t.thread_id=c.id AND c.lab_id=NEW.id AND t.status IN ('running','awaiting')
    AND (NOT solvio_chat_access(c.owner_id, c.lab_id, c.id, c.project_id)
      OR (t.reviewer IS NOT NULL AND (
          NEW.policy -> (t.reviewer->>'route') ->> 'fingerprint' IS DISTINCT FROM t.reviewer->>'version'
          OR (t.reviewer->>'reasoning' <> 'default' AND NOT coalesce(
              (NEW.policy -> (t.reviewer->>'route') -> 'levels') ? (t.reviewer->>'reasoning'), false))))
      OR NEW.policy -> t.route ->> 'fingerprint' IS DISTINCT FROM t.route_fingerprint
      OR (t.reasoning <> 'default' AND
          NOT coalesce((NEW.policy -> t.route -> 'levels') ? t.reasoning, false)));
  RETURN NEW;
END $$;

COMMIT;
