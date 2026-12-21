import assert from 'node:assert/strict';
import { createPool, databaseSchema, databaseUrl } from '../db.mjs';
import { hardenSchemaObjects } from '../migration_security.mjs';

const schema = databaseSchema();
if (schema !== 'glucotwin') throw new Error('Supabase verification requires DATABASE_SCHEMA=glucotwin');
const expectedTables = [
  'audit_events', 'basal_schedule_entries', 'care_assignments', 'conversations', 'doctor_profiles',
  'doctor_ratings', 'glucose_readings', 'insulin_doses', 'linx_upload_connections', 'meal_revisions',
  'meals', 'messages', 'patient_emergency_contacts', 'patient_profiles', 'prediction_points',
  'predictions', 'recommendation_responses', 'recommendations', 'schema_migrations', 'users',
];
const applicationTables = expectedTables.filter((name) => name !== 'schema_migrations');
const requiredRuntimePrivileges = ['SELECT', 'INSERT', 'UPDATE', 'DELETE'];
const forbiddenTablePrivileges = ['TRUNCATE', 'REFERENCES', 'TRIGGER'];
const restrictedRoleNames = ['anon', 'authenticated', 'service_role'];
const migrationPool = createPool({ connectionString: databaseUrl({ migration: true }), migration: true });
const runtimePool = createPool();

async function tablePrivileges(db, role, tables, privileges) {
  return (await db.query(`SELECT c.relname, permission,
      has_table_privilege($1, format('%I.%I', n.nspname, c.relname), permission) AS allowed
    FROM pg_class c JOIN pg_namespace n ON n.oid=c.relnamespace
    CROSS JOIN unnest($3::text[]) permission
    WHERE n.nspname=$2 AND c.relname=ANY($4::text[]) AND c.relkind IN ('r','p')
    ORDER BY c.relname, permission`, [role, schema, privileges, tables])).rows;
}

function assertEvery(rows, expected, message) {
  assert.ok(rows.length > 0, `${message}: no privilege rows were returned`);
  for (const row of rows) assert.equal(row.allowed, expected, `${message}: ${row.relname}.${row.permission}`);
}

try {
  const owner = (await migrationPool.query(`SELECT r.rolname, r.rolsuper, r.rolcreaterole
    FROM pg_roles r WHERE r.rolname=current_user`)).rows[0];
  assert.equal(owner.rolsuper, false, 'Migrations must be rehearsed with a non-superuser owner');
  assert.equal(owner.rolcreaterole, true, 'The migration owner needs CREATEROLE for glucotwin_app provisioning');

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
    (SELECT count(*)::integer FROM pg_policies WHERE schemaname=$1
      AND policyname='glucotwin_app_server_access') AS runtime_policies`, [schema])).rows[0];
  assert.equal(catalog.unvalidated_constraints, 0, 'Every hosted constraint must be validated');
  assert.equal(catalog.rls_tables, 20, 'RLS must be enabled on every table');
  assert.equal(catalog.runtime_policies, 19, 'Every application table must have the runtime role policy');
  assert.ok(catalog.indexes >= 20, 'Expected indexes are missing');
  assert.ok(catalog.triggers > 20, 'Expected application triggers are missing');
  assert.ok(catalog.foreign_keys > 20, 'Expected relationships are missing');

  const runtimeIdentity = (await runtimePool.query(`SELECT current_user, current_schema(), n.nspname AS resolved_schema
    FROM pg_class c JOIN pg_namespace n ON n.oid=c.relnamespace WHERE c.oid=to_regclass('users')`)).rows[0];
  assert.equal(runtimeIdentity.current_user, 'glucotwin_app', 'DATABASE_URL must authenticate as glucotwin_app');
  assert.equal(runtimeIdentity.current_schema, schema, 'Runtime search_path must resolve the private schema first');
  assert.equal(runtimeIdentity.resolved_schema, schema, 'Unqualified runtime queries must resolve glucotwin objects');

  const runtimeSchema = (await migrationPool.query(`SELECT
    has_schema_privilege('glucotwin_app',$1,'USAGE') AS schema_usage,
    has_schema_privilege('glucotwin_app',$1,'CREATE') AS schema_create`, [schema])).rows[0];
  assert.equal(runtimeSchema.schema_usage, true, 'Runtime must be able to use the glucotwin schema');
  assert.equal(runtimeSchema.schema_create, false, 'Runtime must not create glucotwin objects');
  assertEvery(await tablePrivileges(migrationPool, 'glucotwin_app', applicationTables, requiredRuntimePrivileges), true,
    'Runtime is missing a required table privilege');
  assertEvery(await tablePrivileges(migrationPool, 'glucotwin_app', applicationTables, forbiddenTablePrivileges), false,
    'Runtime has a forbidden table privilege');
  assertEvery(await tablePrivileges(migrationPool, 'glucotwin_app', ['schema_migrations'], [
    ...requiredRuntimePrivileges, ...forbiddenTablePrivileges,
  ]), false, 'Runtime can access schema_migrations');
  await assert.rejects(runtimePool.query('SELECT * FROM schema_migrations'), /permission denied/);
  const runtimeClient = await runtimePool.connect();
  try {
    await runtimeClient.query('BEGIN');
    await assert.rejects(runtimeClient.query(`CREATE TABLE "${schema}".__runtime_create_must_fail(id integer)`), /permission denied/);
    await runtimeClient.query('ROLLBACK');
  } finally {
    runtimeClient.release();
  }

  const restrictedRoles = (await migrationPool.query(
    'SELECT rolname FROM pg_roles WHERE rolname=ANY($1::text[]) ORDER BY rolname', [restrictedRoleNames]
  )).rows.map((row) => row.rolname);
  assert.deepEqual(restrictedRoles, [...restrictedRoleNames].sort(), 'Expected Supabase restricted roles are missing');
  for (const role of restrictedRoles) {
    assert.equal((await migrationPool.query('SELECT has_schema_privilege($1,$2,$3) allowed', [role, schema, 'USAGE'])).rows[0].allowed,
      false, `${role} can use the private schema`);
    assertEvery(await tablePrivileges(migrationPool, role, expectedTables, [
      ...requiredRuntimePrivileges, ...forbiddenTablePrivileges,
    ]), false, `${role} can access an application table`);
  }

  const existingFunctions = await migrationPool.query(`SELECT p.oid, p.oid::regprocedure::text AS identity
    FROM pg_proc p JOIN pg_namespace n ON n.oid=p.pronamespace WHERE n.nspname=$1`, [schema]);
  for (const fn of existingFunctions.rows) {
    for (const role of ['glucotwin_app', ...restrictedRoles]) {
      const allowed = (await migrationPool.query('SELECT has_function_privilege($1,$2::oid,$3) allowed', [
        role, fn.oid, 'EXECUTE',
      ])).rows[0].allowed;
      assert.equal(allowed, false, `${role} can execute ${fn.identity}`);
    }
  }

  // Create real future objects as the migration owner, enforce the same
  // post-migration hardening hook, inspect effective privileges, then roll back.
  const migrationClient = await migrationPool.connect();
  try {
    await migrationClient.query('BEGIN');
    await migrationClient.query(`SET LOCAL search_path TO "${schema}", public`);
    await migrationClient.query(`CREATE TABLE "${schema}".__verify_future_table(id bigint PRIMARY KEY)`);
    await migrationClient.query(`CREATE SEQUENCE "${schema}".__verify_future_sequence`);
    await migrationClient.query(`CREATE FUNCTION "${schema}".__verify_future_function() RETURNS integer
      LANGUAGE sql AS 'SELECT 1'`);

    // Tables and sequences can be secured with schema-specific default ACLs.
    // Check those defaults before the post-migration hardening hook can mask a
    // missing grant or revoke.
    assertEvery(await tablePrivileges(migrationClient, 'glucotwin_app', ['__verify_future_table'], requiredRuntimePrivileges), true,
      'Future table default ACL is missing a required runtime privilege');
    assertEvery(await tablePrivileges(migrationClient, 'glucotwin_app', ['__verify_future_table'], forbiddenTablePrivileges), false,
      'Future table default ACL has a forbidden runtime privilege');
    for (const role of restrictedRoles) {
      assertEvery(await tablePrivileges(migrationClient, role, ['__verify_future_table'], [
        ...requiredRuntimePrivileges, ...forbiddenTablePrivileges,
      ]), false, `${role} receives future-table privileges by default`);
    }
    for (const permission of ['USAGE', 'SELECT', 'UPDATE']) {
      const allowed = (await migrationClient.query(`SELECT has_sequence_privilege(
        'glucotwin_app',$1,$2) allowed`, [`${schema}.__verify_future_sequence`, permission])).rows[0].allowed;
      assert.equal(allowed, true, `Runtime default ACL is missing ${permission} on a future sequence`);
    }
    for (const role of restrictedRoles) {
      const sequenceUsage = (await migrationClient.query(
        'SELECT has_sequence_privilege($1,$2,$3) allowed', [role, `${schema}.__verify_future_sequence`, 'USAGE']
      )).rows[0].allowed;
      assert.equal(sequenceUsage, false, `${role} receives future-sequence usage by default`);
    }
    const functionBeforeHardening = (await migrationClient.query(`SELECT p.oid,
        EXISTS (SELECT 1 FROM aclexplode(COALESCE(p.proacl,acldefault('f',p.proowner))) a
          WHERE a.grantee=0 AND a.privilege_type='EXECUTE') AS public_execute
      FROM pg_proc p JOIN pg_namespace n ON n.oid=p.pronamespace
      WHERE n.nspname=$1 AND p.proname='__verify_future_function'`, [schema])).rows[0];
    assert.equal(functionBeforeHardening.public_execute, true,
      'The rehearsal must demonstrate PostgreSQL global PUBLIC execute before transactional hardening');

    await hardenSchemaObjects(migrationClient, schema);

    const futureTable = (await migrationClient.query(`SELECT c.relrowsecurity,
        EXISTS (SELECT 1 FROM pg_policies p WHERE p.schemaname=$1 AND p.tablename=c.relname
          AND p.policyname='glucotwin_app_server_access') AS runtime_policy
      FROM pg_class c JOIN pg_namespace n ON n.oid=c.relnamespace
      WHERE n.nspname=$1 AND c.relname='__verify_future_table'`, [schema])).rows[0];
    assert.equal(futureTable.relrowsecurity, true, 'Future tables must have RLS enabled');
    assert.equal(futureTable.runtime_policy, true, 'Future tables must receive the runtime policy');

    const futureFunction = (await migrationClient.query(`SELECT p.oid,
        EXISTS (SELECT 1 FROM aclexplode(COALESCE(p.proacl,acldefault('f',p.proowner))) a
          WHERE a.grantee=0 AND a.privilege_type='EXECUTE') AS public_execute
      FROM pg_proc p JOIN pg_namespace n ON n.oid=p.pronamespace
      WHERE n.nspname=$1 AND p.proname='__verify_future_function'`, [schema])).rows[0];
    assert.equal(futureFunction.public_execute, false, 'Future functions must not grant PUBLIC execute');
    for (const role of ['glucotwin_app', ...restrictedRoles]) {
      const allowed = (await migrationClient.query('SELECT has_function_privilege($1,$2::oid,$3) allowed', [
        role, futureFunction.oid, 'EXECUTE',
      ])).rows[0].allowed;
      assert.equal(allowed, false, `${role} can execute a future function`);
    }
    await migrationClient.query('ROLLBACK');
  } catch (error) {
    await migrationClient.query('ROLLBACK');
    throw error;
  } finally {
    migrationClient.release();
  }

  console.log(JSON.stringify({
    status: 'verified', schema, migrationOwner: owner.rolname, migrationOwnerSuperuser: owner.rolsuper,
    tables: tables.length, constraints: catalog.constraints, foreignKeys: catalog.foreign_keys,
    indexes: catalog.indexes, triggers: catalog.triggers, rlsTables: catalog.rls_tables,
    runtimePolicies: catalog.runtime_policies, futureObjects: 'verified-and-rolled-back',
  }, null, 2));
} finally {
  await Promise.allSettled([runtimePool.end(), migrationPool.end()]);
}
