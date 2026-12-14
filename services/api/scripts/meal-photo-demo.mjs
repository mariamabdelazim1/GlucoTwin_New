// Isolated PostgreSQL database and API process. No connection to the user's database.
import { readFile, readdir } from 'node:fs/promises';
import { spawn } from 'node:child_process';
import { randomUUID } from 'node:crypto';
import { once } from 'node:events';
import assert from 'node:assert/strict';
import { PGlite } from '@electric-sql/pglite';
import { PGLiteSocketServer } from '@electric-sql/pglite-socket';
import { passwordHash } from '../lib.mjs';

const image = await readFile(process.argv[2], 'base64');
const db = await PGlite.create();
const migrations = new URL('../migrations/', import.meta.url);
for (const filename of (await readdir(migrations)).sort()) {
  await db.exec(await readFile(new URL(filename, migrations), 'utf8'));
}
const password = randomUUID();
const email = 'synthetic@example.test';
await db.query("INSERT INTO users(id,role,email,password_hash) VALUES ('synthetic','patient',$1,$2)",
  [email, passwordHash(password)]);
const server = new PGLiteSocketServer({ db, host: '127.0.0.1', port: 55491 });
await server.start();
const api = spawn(process.execPath, ['index.mjs'], {
  cwd: new URL('../', import.meta.url), windowsHide: true,
  env: { ...process.env, SYNC_HOST:'127.0.0.1', SYNC_PORT:'18787', DB_POOL_SIZE:'1',
    TOKEN_SECRET:randomUUID(), DATABASE_URL:'postgres://postgres@127.0.0.1:55491/postgres' },
  stdio: ['ignore', 'pipe', 'inherit'],
});
async function post(path, data, token, status = 200) {
  const response = await fetch('http://127.0.0.1:18787/api/' + path, {
    method:'POST', headers:{'Content-Type':'application/json', Authorization:'Bearer ' + token},
    body:JSON.stringify(data),
  });
  const result = await response.json();
  assert.equal(response.status, status, result.error);
  return result;
}
try {
  const [line] = await once(api.stdout, 'data', {signal:AbortSignal.timeout(30000)});
  assert.match(line.toString(), /API listening/);
  const { token } = await post('auth/login', {email,password});
  await post('meal-preview/estimate', {image:'Zm9v'}, token, 422);
  const estimate = await post('meal-preview/estimate', {image}, token);
  console.error('Whole photo', estimate.carbs_g);
  await post('meal-preview/forecast', {confirmed_g:estimate.carbs_g.value}, token, 422);
  await db.exec(`
    INSERT INTO glucose_readings(id,patient_id,measured_at,glucose_mg_dl,source)
      SELECT i::text,'synthetic',now()-interval '5 minutes'*i,120,'cgm' FROM generate_series(0,288) i;
    INSERT INTO basal_schedule_entries(id,patient_id,rate_u_per_hour,effective_from,timezone,schedule_kind)
      VALUES ('b','synthetic',1,now()-interval '24 hours','UTC','confirmed_delivery');
    INSERT INTO meals(id,patient_id,announced_carbs_g,planned_eating_at,status,decision_source)
      VALUES ('later','synthetic',90,now()+interval '1 minute','planned','user_chosen');`);
  const runs = [];
  for (const confirmed_g of [estimate.carbs_g.value, estimate.carbs_g.value / 2]) {
    const result = await post('meal-preview/forecast', {confirmed_g}, token);
    assert.equal(result.confirmed_g, confirmed_g);
    assert.equal(result.glucose_mg_dl[0], 120);
    runs.push(result);
  }
  assert.equal(runs[0].meal_at, runs[1].meal_at);
  assert.equal(runs[0].assumptions, runs[1].assumptions);
  assert.equal((await db.query('SELECT count(*)::int n FROM meals')).rows[0].n, 1);
  console.log(JSON.stringify({ history:'synthetic', estimate, runs }, null, 2));
} finally {
  api.kill();
  await server.stop();
  await db.close();
}
