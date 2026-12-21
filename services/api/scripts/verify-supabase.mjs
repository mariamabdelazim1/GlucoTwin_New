import assert from 'node:assert/strict';
import { createPool, databaseSchema, databaseUrl } from '../db.mjs';

const schema = databaseSchema();
if (schema !== 'glucotwin') throw new Error('Supabase verification requires DATABASE_SCHEMA=glucotwin');
const qualified = (name) => `"${schema}"."${name}"`;
const expectedTables = [
  'audit_events', 'basal_schedule_entries', 'care_assignments', 'conversations', 'doctor_profiles',
  'doctor_ratings', 'glucose_readings', 'insulin_doses', 'linx_upload_connections', 'meal_revisions',
  'meals', 'messages', 'patient_emergency_contacts', 'patient_profiles', 'prediction_points',
  'predictions', 'recommendation_responses', 'recommendations', 'schema_migrations', 'users',
];

const migrationPool = createPool({ connectionString: databaseUrl({ migration: true }), migration: true });
const runtimePool = createPool();

try {
  const tables = (await migrationPool.query(
    'SELECT tablename FROM pg_tables WHERE schemaname=$1 ORDER BY tablename', [schema]
  )).rows.map((row) => row.tablename);
  assert.deepEqual(tables, expectedTables, 'Supabase table set does not match the 20-table GlucoTwin schema');

  const catalog = (await migrationPool.query(`SELECT
    (SELECT count(*)::integer FROM pg_constraint c JOIN pg_namespace n ON n.oid=c.connamespace
      WHERE n.nspname=$1) AS constraints,
    (SELECT count(*)::integer FROM pg_constraint c JOIN pg_namespace n ON n.oid=c.connamespace
      WHERE n.nspname=$1 AND c.contype='f') AS foreign_keys,
    (SELECT count(*)::integer FROM pg_constraint c JOIN pg_namespace n ON n.oid=c.connamespace
      WHERE n.nspname=$1 AND NOT c.convalidated) AS unvalidated_constraints,
    (SELECT count(*)::integer FROM pg_indexes WHERE schemaname=$1) AS indexes,
    (SELECT count(*)::integer FROM pg_trigger t JOIN pg_class r ON r.oid=t.tgrelid
      JOIN pg_namespace n ON n.oid=r.relnamespace WHERE n.nspname=$1 AND NOT t.tgisinternal) AS triggers,
    (SELECT count(*)::integer FROM pg_class r JOIN pg_namespace n ON n.oid=r.relnamespace
      WHERE n.nspname=$1 AND r.relkind='r' AND r.relrowsecurity) AS rls_tables,
    (SELECT count(*)::integer FROM pg_policies WHERE schemaname=$1 AND policyname='glucotwin_app_server_access') AS runtime_policies,
    (SELECT count(*)::integer FROM pg_default_acl d JOIN pg_namespace n ON n.oid=d.defaclnamespace
      WHERE n.nspname=$1) AS default_acl_entries`, [schema])).rows[0];
  assert.equal(catalog.unvalidated_constraints, 0, 'Every hosted constraint must be validated');
  assert.equal(catalog.rls_tables, 20, 'RLS must be enabled on every table');
  assert.equal(catalog.runtime_policies, 19, 'Every application table must have the runtime role policy');
  assert.ok(catalog.indexes >= 20, 'Expected indexes are missing');
  assert.ok(catalog.triggers > 20, 'Expected application triggers are missing');
  assert.ok(catalog.foreign_keys > 20, 'Expected relationships are missing');
  assert.ok(catalog.default_acl_entries >= 3, 'Expected default privileges are missing');

  const runtime = (await runtimePool.query(`SELECT current_user,
    has_schema_privilege(current_user,$1,'USAGE') AS schema_usage,
    has_schema_privilege(current_user,$1,'CREATE') AS schema_create,
    has_table_privilege(current_user,$2,'SELECT,INSERT,UPDATE,DELETE') AS app_dml,
    has_table_privilege(current_user,$3,'SELECT') AS migration_read,
    has_table_privilege(current_user,$2,'TRUNCATE') AS app_truncate`, [
    schema, `${schema}.users`, `${schema}.schema_migrations`,
  ])).rows[0];
  assert.equal(runtime.current_user, 'glucotwin_app', 'DATABASE_URL must authenticate as glucotwin_app');
  assert.equal(runtime.schema_usage, true);
  assert.equal(runtime.schema_create, false);
  assert.equal(runtime.app_dml, true);
  assert.equal(runtime.migration_read, false);
  assert.equal(runtime.app_truncate, false);
  await runtimePool.query(`SELECT 1 FROM ${qualified('users')} LIMIT 1`);

  const blocked = await migrationPool.query(`SELECT rolname,
      has_schema_privilege(rolname,$1,'USAGE') AS schema_usage,
      has_table_privilege(rolname,$2,'SELECT,INSERT,UPDATE,DELETE') AS app_dml
    FROM pg_roles WHERE rolname=ANY($3::text[])`, [
    schema, `${schema}.users`, ['anon', 'authenticated', 'service_role'],
  ]);
  for (const role of blocked.rows) {
    assert.equal(role.schema_usage, false, `${role.rolname} must not use the private schema`);
    assert.equal(role.app_dml, false, `${role.rolname} must not access application tables`);
  }

  console.log(JSON.stringify({
    status: 'verified', schema, tables: tables.length, constraints: catalog.constraints,
    foreignKeys: catalog.foreign_keys, indexes: catalog.indexes, triggers: catalog.triggers,
    rlsTables: catalog.rls_tables, runtimePolicies: catalog.runtime_policies,
  }, null, 2));
} finally {
  await Promise.allSettled([runtimePool.end(), migrationPool.end()]);
}
