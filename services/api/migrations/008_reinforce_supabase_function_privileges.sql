-- Repair installations that recorded migration 007 before function hardening
-- was enforced after every migration. PostgreSQL grants EXECUTE on new
-- functions to PUBLIC by default, and a schema-specific ALTER DEFAULT
-- PRIVILEGES cannot subtract that global built-in grant.
DO $migration$
DECLARE
  target_schema text := current_schema();
  function_record record;
  blocked_role text;
BEGIN
  IF current_setting('glucotwin.supabase_mode', true) IS DISTINCT FROM 'on' THEN
    RETURN;
  END IF;
  IF target_schema IS NULL OR target_schema = 'public' THEN
    RAISE EXCEPTION 'Supabase migrations must run with the private glucotwin schema first in search_path';
  END IF;

  EXECUTE format('REVOKE EXECUTE ON ALL FUNCTIONS IN SCHEMA %I FROM PUBLIC', target_schema);
  FOREACH blocked_role IN ARRAY ARRAY['glucotwin_app', 'anon', 'authenticated', 'service_role'] LOOP
    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = blocked_role) THEN
      EXECUTE format('REVOKE EXECUTE ON ALL FUNCTIONS IN SCHEMA %I FROM %I', target_schema, blocked_role);
    END IF;
  END LOOP;

  FOR function_record IN
    SELECT p.proname, pg_get_function_identity_arguments(p.oid) AS arguments
    FROM pg_proc p
    JOIN pg_namespace n ON n.oid = p.pronamespace
    WHERE n.nspname = target_schema
  LOOP
    EXECUTE format(
      'ALTER FUNCTION %I.%I(%s) SET search_path TO %I, pg_temp',
      target_schema, function_record.proname, function_record.arguments, target_schema
    );
  END LOOP;
END
$migration$;
