// Explicit end-to-end test. Requires the dedicated API test database and a
// Python interpreter with services/prediction/requirements.txt installed.
import assert from 'node:assert/strict';
import { spawn } from 'node:child_process';
import { test } from 'node:test';
import { once } from 'node:events';
import { performance } from 'node:perf_hooks';
import { fileURLToPath } from 'node:url';
import { createPool } from '../db.mjs';

const prediction = fileURLToPath(new URL('../../prediction/', import.meta.url));
const api = fileURLToPath(new URL('../index.mjs', import.meta.url));
const python = process.env.PREDICTION_TEST_PYTHON || 'python3';
const databaseUrl = process.env.TEST_DATABASE_URL;
const token = 'phase30-integration-test-only';
const apiPort = 49160 + Math.floor(Math.random()*500);
const predictionPort = apiPort+500;
const root = `http://127.0.0.1:${apiPort}/api/`;
const modelRoot = `http://127.0.0.1:${predictionPort}`;
const r6Hash = '2565a0fee59e6b4ded313dbbab63630fe7c47bf401b3e08744ef7476915138a9';
const a0Hash = '0b27f4da9cf6f5f9f9e038708c4878ae6e04a6d9347085d6d860dbbefec1a8ac';

function processOf(command, args, env, cwd) {
  const proc = spawn(command, args, { env, cwd, stdio: ['ignore','pipe','pipe'] });
  let output = '';
  proc.stdout.on('data', data => { output += data; });
  proc.stderr.on('data', data => { output += data; });
  return { proc, output: () => output };
}

async function stop(child) {
  if (!child || child.proc.exitCode != null) return;
  const done = once(child.proc, 'exit');
  child.proc.kill('SIGTERM');
  await done;
}

async function ready(child, url) {
  for (let i = 0; i < 900; i++) {
    if (child.proc.exitCode != null) throw Error(child.output());
    try { await fetch(url, { signal: AbortSignal.timeout(200) }); return; } catch {}
    await new Promise(resolve => setTimeout(resolve, 100));
  }
  throw Error('Service failed to start: '+child.output());
}

async function request(path, bearer, data) {
  const start = performance.now();
  const response = await fetch(root+path, { method: 'POST',
    headers: { 'Content-Type': 'application/json', ...(bearer ? { Authorization: 'Bearer '+bearer } : {}) },
    body: JSON.stringify(data || {}), signal: AbortSignal.timeout(15_000) });
  return { status: response.status, body: await response.json(), latencyMs: performance.now()-start };
}

function startPrediction(choice) {
  const env = { ...process.env, PREDICTION_PORT: String(predictionPort), PREDICTION_HOST: '127.0.0.1',
    PREDICTION_SERVICE_TOKEN: token };
  delete env.PREDICTION_MODEL;
  if (choice) env.PREDICTION_MODEL = choice;
  return processOf(python, ['forecast_server.py'], env, prediction);
}

test('actual authenticated API uses R6 by default, isolates patients, survives restart, and supports A0 rollback', async () => {
  assert.ok(databaseUrl && new URL(databaseUrl).pathname.includes('_test'));
  const pool = createPool({ connectionString: databaseUrl });
  let service, backend;
  const runId = Date.now();
  const idA = `phase30-a-${runId}`;
  const idB = `phase30-b-${runId}`;
  const measurements = [];
  async function register(id) {
    const response = await request('auth/bridge', null, { account: { id, role: 'patient', email: `${id}@example.test`,
      password: 'test-password', patientProfile: { fullName: id, age: '30', weight: '70', height: '170',
        diabetesType: 'Type 1 Diabetes', selectedDoctorId: 'DR-001' } } });
    assert.equal(response.status, 200, JSON.stringify(response.body));
    return response.body.token;
  }
  async function seed(id, origin, days, glucose) {
    const steps = days*288;
    await pool.query(`INSERT INTO glucose_readings(id,patient_id,measured_at,glucose_mg_dl,source)
      SELECT $1 || '-g-' || i,$1,$2::timestamptz - (i*interval '5 minutes'),$3::numeric+5*sin(i/30.0),'cgm'
      FROM generate_series(0,$4::int) AS i`, [id,origin,glucose,steps]);
    await pool.query(`INSERT INTO basal_schedule_entries(id,patient_id,rate_u_per_hour,effective_from,timezone,schedule_kind)
      VALUES($1||'-basal',$1,1,$2::timestamptz-($3::int*interval '1 day'),'UTC','confirmed_delivery')`, [id,origin,days]);
    // Completed, recorded meals and doses at separated times. No synthetic
    // patient data is shared between the two accounts.
    await pool.query(`INSERT INTO meals(id,patient_id,announced_carbs_g,planned_eating_at,status,actual_eating_at,consumed_carbs_g,decision_source)
      SELECT $1||'-meal-'||i,$1,40,$2::timestamptz-i*interval '8 hours','eaten',
      $2::timestamptz-i*interval '8 hours',40,'user_chosen' FROM generate_series(1,$3::int) AS i`, [id,origin,days*3-1]);
    await pool.query(`INSERT INTO insulin_doses(id,patient_id,administered_units,administered_at,decision_source)
      SELECT $1||'-dose-'||i,$1,2,$2::timestamptz-i*interval '8 hours','user_decided' FROM generate_series(1,$3::int) AS i`, [id,origin,days*3-1]);
  }
  async function forecast(bearer, expectedHash, label) {
    const r = await request('prediction/glucose', bearer);
    assert.equal(r.status, 200, JSON.stringify(r.body));
    assert.equal(r.body.forecast.checkpointVersion, expectedHash);
    assert.equal(r.body.forecast.points.length, 24);
    assert.ok(r.body.forecast.points.every(p => p.glucoseMgDl > 0 && Number.isFinite(p.glucoseMgDl)));
    measurements.push({ label, model: r.body.forecast.modelVersion, latencyMs: r.latencyMs });
    const stored = await pool.query('SELECT patient_id,model_version,checkpoint_version,input_snapshot FROM predictions WHERE id=$1',[r.body.forecast.id]);
    assert.equal(stored.rowCount,1);
    assert.equal(stored.rows[0].checkpoint_version,expectedHash);
    assert.equal(stored.rows[0].model_version,r.body.forecast.modelVersion);
    return { result: r.body.forecast, stored: stored.rows[0] };
  }
  try {
    service = startPrediction();
    await ready(service, modelRoot);
    backend = processOf(process.execPath, [api], { ...process.env, DATABASE_URL: databaseUrl, SYNC_PORT: String(apiPort),
      TOKEN_SECRET: 'phase30-integration-signing-secret', PREDICTION_SERVICE_URL: modelRoot, PREDICTION_SERVICE_TOKEN: token,
      NIGHTSCOUT_PATIENT_ID: '', NIGHTSCOUT_URL: '', NIGHTSCOUT_READ_TOKEN: '' });
    await ready(backend, root+'health');
    const a = await register(idA);
    const b = await register(idB);
    const origin = new Date(Date.now()-30_000).toISOString();
    await seed(idA,origin,51,145);
    assert.equal((await request('prediction/glucose', null)).status,401);
    assert.equal((await request('prediction/glucose', b)).status,422);
    const first = await forecast(a,r6Hash,'51-day history');
    assert.equal(first.stored.patient_id,idA);
    assert.equal(first.stored.input_snapshot.personalizationHistoryRows,14689);
    assert.equal(first.result.modelVersion,'gru-hovorka-r6-seed123-v1');
    await seed(idB,origin,1,195);
    const second = await forecast(b,r6Hash,'24-hour history');
    assert.equal(second.stored.patient_id,idB);
    assert.notDeepEqual(first.result.points,second.result.points);
    await stop(service);
    service = startPrediction();
    await ready(service,modelRoot);
    const restarted = await forecast(a,r6Hash,'after prediction restart');
    assert.deepEqual(restarted.result.points,first.result.points);
    // A0 is explicit, and reuses the protected checkpoint.
    await stop(service);
    service = startPrediction('a0');
    await ready(service,modelRoot);
    const rolledBack = await forecast(a,a0Hash,'configured A0 rollback');
    assert.equal(rolledBack.result.modelVersion,'gru-hovorka-final-v1');
    console.log(service.output());
    console.log('PHASE30_MEASUREMENTS '+JSON.stringify(measurements));
  } finally {
    await stop(backend);
    await stop(service);
    await pool.end();
  }
});
