-- Apply once as the migration owner after investigations.sql.
BEGIN;
SET LOCAL search_path = pg_catalog, public, pg_temp;
CREATE POLICY usage_analysis ON solvio_labusage FOR INSERT TO solvio_web
  WITH CHECK (stage='analysis' AND run_id IS NULL
    AND lab_id::text=current_setting('solvio.workspace', true) AND EXISTS (
      SELECT FROM auth_user u JOIN solvio_lab l ON l.id=solvio_labusage.lab_id
      WHERE u.id=nullif(current_setting('solvio.actor', true),'')::integer
        AND u.is_active AND (u.id=l.owner_id OR EXISTS (
          SELECT FROM solvio_membership m WHERE m.lab_id=l.id AND m.user_id=u.id))));
COMMIT;
