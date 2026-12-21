-- Supabase-only hardening. The migration runner sets this transaction-local
-- flag when DATABASE_MODE=supabase; local Docker keeps its existing behavior.
DO $migration$
DECLARE
  target_schema text := current_schema();
  migration_owner text := current_user;
  table_record record;
  function_record record;
  constraint_record record;
  blocked_role text;
BEGIN
  IF current_setting('glucotwin.supabase_mode', true) IS DISTINCT FROM 'on' THEN
    RETURN;
  END IF;
  IF target_schema IS NULL OR target_schema = 'public' THEN
    RAISE EXCEPTION 'Supabase migrations must run with the private glucotwin schema first in search_path';
  END IF;

  IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'glucotwin_app') THEN
    CREATE ROLE glucotwin_app LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT NOREPLICATION NOBYPASSRLS;
  ELSE
    ALTER ROLE glucotwin_app LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT NOREPLICATION NOBYPASSRLS;
  END IF;

  EXECUTE format('ALTER ROLE glucotwin_app SET search_path TO %I, public', target_schema);
  EXECUTE format('GRANT CONNECT ON DATABASE %I TO glucotwin_app', current_database());
  EXECUTE format('REVOKE ALL ON SCHEMA %I FROM PUBLIC', target_schema);
  EXECUTE format('GRANT USAGE ON SCHEMA %I TO glucotwin_app', target_schema);
  EXECUTE format('REVOKE ALL ON ALL TABLES IN SCHEMA %I FROM PUBLIC', target_schema);
  EXECUTE format('REVOKE ALL ON ALL SEQUENCES IN SCHEMA %I FROM PUBLIC', target_schema);
  EXECUTE format('REVOKE ALL ON ALL FUNCTIONS IN SCHEMA %I FROM PUBLIC', target_schema);

  FOREACH blocked_role IN ARRAY ARRAY['anon', 'authenticated', 'service_role'] LOOP
    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = blocked_role) THEN
      EXECUTE format('REVOKE ALL ON SCHEMA %I FROM %I', target_schema, blocked_role);
      EXECUTE format('REVOKE ALL ON ALL TABLES IN SCHEMA %I FROM %I', target_schema, blocked_role);
      EXECUTE format('REVOKE ALL ON ALL SEQUENCES IN SCHEMA %I FROM %I', target_schema, blocked_role);
      EXECUTE format('REVOKE ALL ON ALL FUNCTIONS IN SCHEMA %I FROM %I', target_schema, blocked_role);
    END IF;
  END LOOP;

  FOR table_record IN
    SELECT c.relname
    FROM pg_class c
    JOIN pg_namespace n ON n.oid = c.relnamespace
    WHERE n.nspname = target_schema AND c.relkind IN ('r', 'p')
    ORDER BY c.relname
  LOOP
    EXECUTE format('ALTER TABLE %I.%I ENABLE ROW LEVEL SECURITY', target_schema, table_record.relname);
    EXECUTE format('REVOKE ALL ON TABLE %I.%I FROM glucotwin_app', target_schema, table_record.relname);
    IF table_record.relname <> 'schema_migrations' THEN
      EXECUTE format('GRANT SELECT, INSERT, UPDATE, DELETE ON TABLE %I.%I TO glucotwin_app', target_schema, table_record.relname);
      EXECUTE format('DROP POLICY IF EXISTS glucotwin_app_server_access ON %I.%I', target_schema, table_record.relname);
      EXECUTE format(
        'CREATE POLICY glucotwin_app_server_access ON %I.%I FOR ALL TO glucotwin_app USING (true) WITH CHECK (true)',
        target_schema, table_record.relname
      );
    END IF;
  END LOOP;

  -- Pin every application function to the private schema. This keeps the
  -- existing unqualified trigger SQL deterministic and avoids search_path
  -- substitution by a database client.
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

  -- A new hosted database has no legacy rows. Validate every deferred check
  -- so the Supabase schema starts with no unvalidated application constraints.
  FOR constraint_record IN
    SELECT c.conname, r.relname
    FROM pg_constraint c
    JOIN pg_class r ON r.oid = c.conrelid
    JOIN pg_namespace n ON n.oid = r.relnamespace
    WHERE n.nspname = target_schema AND c.contype = 'c' AND NOT c.convalidated
  LOOP
    EXECUTE format(
      'ALTER TABLE %I.%I VALIDATE CONSTRAINT %I',
      target_schema, constraint_record.relname, constraint_record.conname
    );
  END LOOP;

  EXECUTE format('ALTER DEFAULT PRIVILEGES FOR ROLE %I IN SCHEMA %I REVOKE ALL ON TABLES FROM PUBLIC', migration_owner, target_schema);
  EXECUTE format('ALTER DEFAULT PRIVILEGES FOR ROLE %I IN SCHEMA %I REVOKE ALL ON SEQUENCES FROM PUBLIC', migration_owner, target_schema);
  EXECUTE format('ALTER DEFAULT PRIVILEGES FOR ROLE %I IN SCHEMA %I REVOKE EXECUTE ON FUNCTIONS FROM PUBLIC', migration_owner, target_schema);
  EXECUTE format(
    'ALTER DEFAULT PRIVILEGES FOR ROLE %I IN SCHEMA %I GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO glucotwin_app',
    migration_owner, target_schema
  );
  EXECUTE format(
    'ALTER DEFAULT PRIVILEGES FOR ROLE %I IN SCHEMA %I GRANT USAGE, SELECT, UPDATE ON SEQUENCES TO glucotwin_app',
    migration_owner, target_schema
  );

  FOREACH blocked_role IN ARRAY ARRAY['anon', 'authenticated', 'service_role'] LOOP
    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = blocked_role) THEN
      EXECUTE format(
        'ALTER DEFAULT PRIVILEGES FOR ROLE %I IN SCHEMA %I REVOKE ALL ON TABLES FROM %I',
        migration_owner, target_schema, blocked_role
      );
      EXECUTE format(
        'ALTER DEFAULT PRIVILEGES FOR ROLE %I IN SCHEMA %I REVOKE ALL ON SEQUENCES FROM %I',
        migration_owner, target_schema, blocked_role
      );
      EXECUTE format(
        'ALTER DEFAULT PRIVILEGES FOR ROLE %I IN SCHEMA %I REVOKE EXECUTE ON FUNCTIONS FROM %I',
        migration_owner, target_schema, blocked_role
      );
    END IF;
  END LOOP;
END
$migration$;
