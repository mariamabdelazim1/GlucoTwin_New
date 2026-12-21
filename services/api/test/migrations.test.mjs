import { test } from 'node:test';
import assert from 'node:assert/strict';
import { spawn } from 'node:child_process';
import { readFile } from 'node:fs/promises';
import { fileURLToPath } from 'node:url';
import pg from 'pg';

const connectionString = process.env.TEST_DATABASE_URL;
if (!connectionString || !new URL(connectionString).pathname.includes('_test')) {
  throw new Error('TEST_DATABASE_URL must point to a dedicated database whose name contains _test');
}
const migration = async (name) => readFile(new URL(`../migrations/${name}`, import.meta.url), 'utf8');
const seedFile = fileURLToPath(new URL('../scripts/seed.mjs', import.meta.url));

async function run(command, args, env) {
  const child = spawn(command, args, { env, stdio: ['ignore', 'pipe', 'pipe'] });
  let output = '';
  child.stdout.on('data', (chunk) => { output += chunk; });
  child.stderr.on('data', (chunk) => { output += chunk; });
  const code = await new Promise((resolve) => child.once('exit', resolve));
  assert.equal(code, 0, output);
}

async function inSchema(label, callback) {
  const client = new pg.Client({ connectionString });
  const schema = `gt_${label}_${Date.now()}_${Math.floor(Math.random() * 1e6)}`;
  await client.connect();
  try {
    await client.query(`CREATE SCHEMA "${schema}"`);
    await client.query(`SET search_path TO "${schema}", public`);
    await callback(client, schema);
  } finally {
    await client.query('SET search_path TO public');
    await client.query(`DROP SCHEMA "${schema}" CASCADE`);
    await client.end();
  }
}

async function exerciseTriggers(db) {
  await db.query(`INSERT INTO users(id,role,email,password_hash) VALUES
    ('p1','patient','p1@test.invalid','x'),('p2','patient','p2@test.invalid','x'),
    ('d1','doctor','d1@test.invalid','x')`);
  await db.query("INSERT INTO patient_profiles(user_id,full_name,selected_doctor_id) VALUES('p1','Patient','d1')");
  await db.query("INSERT INTO doctor_profiles(user_id,full_name) VALUES('d1','Doctor')");
  await db.query("INSERT INTO glucose_readings(id,patient_id,measured_at,glucose_mg_dl,source) VALUES('g1','p1',now(),100,'manual')");
  await db.query("UPDATE glucose_readings SET glucose_mg_dl=101 WHERE id='g1'");
  await db.query("INSERT INTO predictions(id,patient_id,requested_by_user_id,forecast_origin_at,input_snapshot,input_snapshot_sha256,status) VALUES('pred','p1','p1',now(),'{}','hash','completed')");
  await db.query("INSERT INTO recommendations(id,patient_id,prediction_id,recommendation_type) VALUES('rec','p1','pred','bolus')");
  await db.query("INSERT INTO recommendation_responses(id,recommendation_id,patient_id,response) VALUES('resp','rec','p1','accepted')");
  await db.query("INSERT INTO insulin_doses(id,patient_id,administered_units,administered_at,decision_source,recommendation_id) VALUES('dose','p1',1,now(),'ai_followed','rec')");
  await db.query("INSERT INTO meals(id,patient_id,announced_carbs_g,planned_eating_at,status,decision_source,recommendation_id) VALUES('meal','p1',30,now(),'planned','ai_followed','rec')");
  await db.query("UPDATE insulin_doses SET meal_id='meal' WHERE id='dose'");
  await db.query("INSERT INTO meals(id,patient_id,announced_carbs_g,planned_eating_at,status,decision_source) VALUES('other-meal','p2',20,now(),'planned','user_chosen')");
  await assert.rejects(db.query("UPDATE insulin_doses SET meal_id='other-meal' WHERE id='dose'"));
  await db.query("INSERT INTO care_assignments(id,patient_id,doctor_id,status) VALUES('assignment','p1','d1','accepted')");
  await db.query("INSERT INTO conversations(id,patient_id,doctor_id,assignment_id,status) VALUES('conversation','p1','d1','assignment','active')");
  await db.query("INSERT INTO messages(id,conversation_id,sender_id,body) VALUES('message','conversation','p1','hello')");
  await db.query("UPDATE patient_profiles SET full_name='Patient Updated' WHERE user_id='p1'");
  await db.query("UPDATE meals SET description='updated' WHERE id='meal'");
  await db.query("UPDATE insulin_doses SET administered_units=1.5 WHERE id='dose'");
  await db.query("UPDATE recommendations SET suggested_amount=2 WHERE id='rec'");
  await db.query("UPDATE recommendation_responses SET response='modified' WHERE id='resp'");
  await db.query("UPDATE care_assignments SET responded_at=now() WHERE id='assignment'");
  await db.query("INSERT INTO doctor_ratings(id,doctor_id,patient_id,score,source) VALUES('demo-rating','d1',NULL,5,'demo')");
  await db.query("INSERT INTO doctor_ratings(id,doctor_id,patient_id,score,source) VALUES('imported-rating','d1',NULL,4,'imported')");
  await db.query("INSERT INTO doctor_ratings(id,doctor_id,patient_id,score,source) VALUES('patient-rating','d1','p1',5,'patient')");
  await assert.rejects(db.query("INSERT INTO doctor_ratings(id,doctor_id,patient_id,score,source) VALUES('missing-patient','d1',NULL,5,'patient')"));
  await assert.rejects(db.query("INSERT INTO doctor_ratings(id,doctor_id,patient_id,score,source) VALUES('doctor-as-patient','d1','d1',5,'imported')"));
  await assert.rejects(db.query("INSERT INTO glucose_readings(id,patient_id,measured_at,glucose_mg_dl,source) VALUES('bad-role','d1',now(),100,'manual')"));
  await assert.rejects(db.query("INSERT INTO patient_profiles(user_id,full_name) VALUES('d1','Not Patient')"));
  await assert.rejects(db.query("INSERT INTO care_assignments(id,patient_id,doctor_id,status) VALUES('bad-doctor','p1','p2','pending')"));
  await assert.rejects(db.query("INSERT INTO recommendations(id,patient_id,prediction_id,recommendation_type) VALUES('bad-link','p2','pred','bolus')"));
  await assert.rejects(db.query("UPDATE insulin_doses SET patient_id='p2' WHERE id='dose'"));
  await assert.rejects(db.query("INSERT INTO messages(id,conversation_id,sender_id,body) VALUES('bad-sender','conversation','p2','no')"));
  await assert.rejects(db.query("INSERT INTO meals(id,patient_id,announced_carbs_g,planned_eating_at,status,decision_source) VALUES('bad-life','p1',10,now(),'eaten','user_chosen')"));
  await assert.rejects(db.query("INSERT INTO glucose_readings(id,patient_id,measured_at,glucose_mg_dl,source) VALUES('bad-nan','p1',now(),'NaN','manual')"));
}

test('fresh database applies all migrations and trigger invariants permit real writes', async () => {
  await inSchema('fresh', async (db) => {
    await db.query(await migration('001_initial.sql'));
    await db.query(await migration('002_repair_triggers_and_meals.sql'));
    await db.query(await migration('003_rating_patient_role.sql'));
    await db.query(await migration('004_insulin_optional_carbs.sql'));
    await db.query(await migration('005_insulin_meal_link.sql'));
    await db.query(await migration('006_linx_upload_connections.sql'));
    await db.query(await migration('007_supabase_private_schema_security.sql'));
    await db.query(await migration('008_reinforce_supabase_function_privileges.sql'));
    await exerciseTriggers(db);
    await db.query("INSERT INTO insulin_doses(id,patient_id,administered_units,carbs_g,administered_at,decision_source) VALUES('zero-carbs','p1',1,0,now(),'user_decided')");
    await assert.rejects(db.query("INSERT INTO insulin_doses(id,patient_id,administered_units,carbs_g,administered_at,decision_source) VALUES('negative-carbs','p1',1,-1,now(),'user_decided')"));
  });
});

test('database with 001 through 003 upgrades and preserves historical insulin context', async () => {
  await inSchema('upgrade', async (db) => {
    await db.query(await migration('001_initial.sql'));
    await db.query(await migration('002_repair_triggers_and_meals.sql'));
    await db.query(await migration('003_rating_patient_role.sql'));
    await db.query("INSERT INTO users(id,role,email,password_hash) VALUES('legacy-p','patient','legacy-p@test.invalid','x')");
    await db.query("INSERT INTO insulin_doses(id,patient_id,administered_units,administered_at,decision_source,legacy_payload) VALUES('legacy-dose','legacy-p',2,now(),'user_decided',$1)", [{ carbs: '42g', preMeal: '131 mg/dL' }]);
    await db.query(await migration('004_insulin_optional_carbs.sql'));
    await db.query(await migration('005_insulin_meal_link.sql'));
    await db.query(await migration('006_linx_upload_connections.sql'));
    await db.query(await migration('007_supabase_private_schema_security.sql'));
    await db.query(await migration('008_reinforce_supabase_function_privileges.sql'));
    const legacy = (await db.query("SELECT carbs_g,legacy_payload FROM insulin_doses WHERE id='legacy-dose'")).rows[0];
    assert.equal(Number(legacy.carbs_g), 42);
    assert.equal(legacy.legacy_payload.preMeal, '131 mg/dL');
    assert.equal((await db.query("SELECT meal_id FROM insulin_doses WHERE id='legacy-dose'")).rows[0].meal_id, null);
    await exerciseTriggers(db);
  });
});

test('complete development seed succeeds twice without duplicate records', async () => {
  await inSchema('seed', async (db, schema) => {
    await db.query(await migration('001_initial.sql'));
    await db.query(await migration('002_repair_triggers_and_meals.sql'));
    await db.query(await migration('003_rating_patient_role.sql'));
    await db.query(await migration('004_insulin_optional_carbs.sql'));
    await db.query(await migration('005_insulin_meal_link.sql'));
    await db.query(await migration('006_linx_upload_connections.sql'));
    await db.query(await migration('007_supabase_private_schema_security.sql'));
    await db.query(await migration('008_reinforce_supabase_function_privileges.sql'));
    const url = new URL(connectionString);
    url.searchParams.set('options', `-csearch_path=${schema},public`);
    const env = { ...process.env, TEST_DATABASE_URL: url.toString() };
    await run(process.execPath, [seedFile, '--test'], env);
    await run(process.execPath, [seedFile, '--test'], env);
    assert.equal(Number((await db.query('SELECT count(*) FROM doctor_ratings')).rows[0].count), 11);
    assert.equal(Number((await db.query("SELECT count(*) FROM users WHERE id IN ('omar-hassan','DR-001','DR-002','DR-003','DR-004')")).rows[0].count), 5);
    assert.equal(Number((await db.query("SELECT count(*) FROM meals WHERE id IN ('f1','f2','f3','f4')")).rows[0].count), 4);
  });
});

test('Supabase hardening secures all 20 tables while the runtime role preserves application behavior', async () => {
  await inSchema('supabase', async (db, schema) => {
    for (const role of ['anon', 'authenticated', 'service_role']) {
      await db.query(`DO $$ BEGIN IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname='${role}') THEN CREATE ROLE ${role} NOLOGIN; END IF; END $$`);
    }
    for (const name of [
      '001_initial.sql', '002_repair_triggers_and_meals.sql', '003_rating_patient_role.sql',
      '004_insulin_optional_carbs.sql', '005_insulin_meal_link.sql', '006_linx_upload_connections.sql',
    ]) await db.query(await migration(name));
    await db.query("SELECT set_config('glucotwin.supabase_mode', 'on', false)");
    await db.query(await migration('007_supabase_private_schema_security.sql'));
    await db.query(`CREATE FUNCTION "${schema}".created_after_007() RETURNS integer LANGUAGE sql AS 'SELECT 1'`);
    assert.equal((await db.query(`SELECT has_function_privilege('anon',$1::text,'EXECUTE') allowed`, [
      `${schema}.created_after_007()`,
    ])).rows[0].allowed, true);
    await db.query(await migration('008_reinforce_supabase_function_privileges.sql'));
    assert.equal((await db.query(`SELECT has_function_privilege('anon',$1::text,'EXECUTE') allowed`, [
      `${schema}.created_after_007()`,
    ])).rows[0].allowed, false);
    assert.equal((await db.query(`SELECT has_function_privilege('glucotwin_app',$1::text,'EXECUTE') allowed`, [
      `${schema}.created_after_007()`,
    ])).rows[0].allowed, false);
    await db.query("SELECT set_config('glucotwin.supabase_mode', 'off', false)");

    const expectedTables = [
      'audit_events', 'basal_schedule_entries', 'care_assignments', 'conversations', 'doctor_profiles',
      'doctor_ratings', 'glucose_readings', 'insulin_doses', 'linx_upload_connections', 'meal_revisions',
      'meals', 'messages', 'patient_emergency_contacts', 'patient_profiles', 'prediction_points',
      'predictions', 'recommendation_responses', 'recommendations', 'schema_migrations', 'users',
    ];
    const tables = (await db.query(`SELECT tablename FROM pg_tables WHERE schemaname=$1 ORDER BY tablename`, [schema])).rows.map((row) => row.tablename);
    assert.deepEqual(tables, expectedTables);
    const unvalidated = await db.query(`SELECT conname FROM pg_constraint c JOIN pg_namespace n ON n.oid=c.connamespace
      WHERE n.nspname=$1 AND NOT c.convalidated`, [schema]);
    assert.equal(unvalidated.rowCount, 0);
    const indexes = await db.query('SELECT indexname FROM pg_indexes WHERE schemaname=$1', [schema]);
    assert.ok(indexes.rowCount >= expectedTables.length);
    const disabledTriggers = await db.query(`SELECT t.tgname FROM pg_trigger t JOIN pg_class c ON c.oid=t.tgrelid
      JOIN pg_namespace n ON n.oid=c.relnamespace WHERE n.nspname=$1 AND NOT t.tgisinternal AND t.tgenabled <> 'O'`, [schema]);
    assert.equal(disabledTriggers.rowCount, 0);
    const triggers = await db.query(`SELECT t.tgname FROM pg_trigger t JOIN pg_class c ON c.oid=t.tgrelid
      JOIN pg_namespace n ON n.oid=c.relnamespace WHERE n.nspname=$1 AND NOT t.tgisinternal`, [schema]);
    assert.ok(triggers.rowCount > 20);
    const unsecured = await db.query(`SELECT c.relname FROM pg_class c JOIN pg_namespace n ON n.oid=c.relnamespace
      WHERE n.nspname=$1 AND c.relkind='r' AND NOT c.relrowsecurity`, [schema]);
    assert.equal(unsecured.rowCount, 0);
    const policies = await db.query(`SELECT tablename FROM pg_policies WHERE schemaname=$1 AND policyname='glucotwin_app_server_access'`, [schema]);
    assert.equal(policies.rowCount, 19);
    const functions = await db.query(`SELECT p.proname, p.proconfig FROM pg_proc p JOIN pg_namespace n ON n.oid=p.pronamespace
      WHERE n.nspname=$1`, [schema]);
    assert.ok(functions.rowCount > 0);
    assert.ok(functions.rows.every((row) => row.proconfig?.some((entry) => entry === `search_path=${schema}, pg_temp`)));

    for (const role of ['anon', 'authenticated', 'service_role']) {
      assert.equal((await db.query('SELECT has_schema_privilege($1,$2,$3) allowed', [role, schema, 'USAGE'])).rows[0].allowed, false);
      assert.equal((await db.query(`SELECT has_table_privilege($1,$2,$3) allowed`, [role, `${schema}.users`, 'SELECT'])).rows[0].allowed, false);
    }
    assert.equal((await db.query(`SELECT has_schema_privilege('glucotwin_app',$1,'USAGE') allowed`, [schema])).rows[0].allowed, true);
    assert.equal((await db.query(`SELECT has_schema_privilege('glucotwin_app',$1,'CREATE') allowed`, [schema])).rows[0].allowed, false);
    assert.equal((await db.query(`SELECT has_table_privilege('glucotwin_app',$1,'SELECT') allowed`, [`${schema}.users`])).rows[0].allowed, true);
    assert.equal((await db.query(`SELECT has_table_privilege('glucotwin_app',$1,'SELECT') allowed`, [`${schema}.schema_migrations`])).rows[0].allowed, false);
    assert.equal((await db.query(`SELECT has_table_privilege('glucotwin_app',$1,'TRUNCATE') allowed`, [`${schema}.users`])).rows[0].allowed, false);

    const migrationOwner = (await db.query('SELECT current_user')).rows[0].current_user;
    await db.query(`GRANT glucotwin_app TO "${migrationOwner}"`);
    await db.query('SET ROLE glucotwin_app');
    try {
      await exerciseTriggers(db);
      await db.query("INSERT INTO linx_upload_connections(patient_id,credential_digest) VALUES('p1','test-digest')");
      await assert.rejects(db.query('SELECT * FROM schema_migrations'));
      await assert.rejects(db.query(`CREATE TABLE ${schema}.forbidden(id integer)`));
    } finally {
      await db.query('RESET ROLE');
    }
  });
});
