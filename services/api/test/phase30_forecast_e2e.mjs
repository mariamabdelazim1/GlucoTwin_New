// Explicit end-to-end test. Requires the dedicated API test database and a
// Python interpreter with services/prediction/requirements.txt installed.
import assert from 'node:assert/strict';
import { execFileSync, spawn } from 'node:child_process';
import { createHash } from 'node:crypto';
import { test } from 'node:test';
import { once } from 'node:events';
import { performance } from 'node:perf_hooks';
import { fileURLToPath } from 'node:url';
import { createPool } from '../db.mjs';
import { buildPersonalizedForecastInput, intervalMs, personalizationDurationMs } from '../forecast_input.mjs';
import { contentHash } from '../lib.mjs';

const prediction = fileURLToPath(new URL('../../prediction/', import.meta.url));
const api = fileURLToPath(new URL('../index.mjs', import.meta.url));
const python = process.env.PREDICTION_TEST_PYTHON || 'python3';
let databaseUrl = process.env.TEST_DATABASE_URL;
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
  if (!child || child.proc.exitCode != null || child.proc.signalCode != null) return;
  const done = once(child.proc, 'exit');
  child.proc.kill('SIGTERM');
  await done;
}

async function ready(child, url) {
  for (let i = 0; i < 900; i++) {
    if (child.proc.exitCode != null || child.proc.signalCode != null) throw Error(child.output());
    try { await fetch(url, { signal: AbortSignal.timeout(200) }); return; } catch {}
    await new Promise(resolve => setTimeout(resolve, 100));
  }
  throw Error('Service failed to start: '+child.output());
}

async function request(path, bearer, data, method = 'POST', extraHeaders = {}) {
  const start = performance.now();
  const response = await fetch(root+path, { method,
    headers: { 'Content-Type': 'application/json', ...(bearer ? { Authorization: 'Bearer '+bearer } : {}), ...extraHeaders },
    body: method === 'GET' ? undefined : JSON.stringify(data ?? {}), signal: AbortSignal.timeout(15_000) });
  return { status: response.status, body: await response.json(), latencyMs: performance.now()-start };
}

function startPrediction(choice) {
  const env = { ...process.env, PREDICTION_PORT: String(predictionPort), PREDICTION_HOST: '127.0.0.1',
    PREDICTION_SERVICE_TOKEN: token };
  delete env.PREDICTION_MODEL;
  if (choice) env.PREDICTION_MODEL = choice;
  return processOf(python, ['forecast_server.py'], env, prediction);
}

// Compare the HTTP output with the packaged R6 model invoked directly in a
// separate Python process, using the reconstructed, digest-checked inputs.
function directInference(inputs) {
  const program = `
import json, sys
import numpy as np
import torch
from r6_model import R6Model
torch.set_num_threads(1)
data = json.load(sys.stdin)
model = R6Model()
past = data.get("personalizationHistory")
values, detail = model.forecast(
    np.asarray(data["history"], dtype=np.float32),
    np.asarray(data["consumed"], dtype=np.float32),
    np.asarray(data["future"], dtype=np.float32),
    None if past is None else np.asarray(past, dtype=np.float32),
    data["originAt"])
print(json.dumps({"values": values.tolist(), "personalization": detail}, allow_nan=False))
`;
  return JSON.parse(execFileSync(python, ['-c', program], {
    cwd: prediction, input: JSON.stringify(inputs), encoding: 'utf8',
    timeout: 90_000, maxBuffer: 2_000_000,
  }));
}

function startBackend() {
  return processOf(process.execPath, [api], { ...process.env, DATABASE_URL: databaseUrl, SYNC_PORT: String(apiPort),
    TOKEN_SECRET: 'phase30-integration-signing-secret', PREDICTION_SERVICE_URL: modelRoot, PREDICTION_SERVICE_TOKEN: token,
    NIGHTSCOUT_PATIENT_ID: '', NIGHTSCOUT_URL: '', NIGHTSCOUT_READ_TOKEN: '',
    LINX_UPLOAD_BASE_URL: 'https://linx.example.test', LINX_UPLOAD_SAMPLE_LOG: '0', LINX_UPLOAD_DIAGNOSTICS: '0' });
}

// Optional, strictly scoped to the ephemeral Phase 30.1 container created for
// this test. Ordinary invocations still restart the two application services.
function restartTestPostgres() {
  const name = process.env.PHASE301_TEST_POSTGRES_CONTAINER;
  if (!name) return false;
  assert.match(name, /^glucotwin-phase301-test-\d+$/);
  const [container] = JSON.parse(execFileSync('docker', ['inspect', name], { encoding: 'utf8' }));
  const url = new URL(databaseUrl);
  assert.equal(container.Name, '/' + name);
  assert.equal(container.Config.Image, 'postgres:17-alpine');
  assert.ok(container.HostConfig.AutoRemove);
  assert.ok(container.Config.Env.includes('POSTGRES_DB=glucotwin_phase301_test'));
  assert.equal(url.pathname, '/glucotwin_phase301_test');
  assert.ok(container.NetworkSettings.Ports['5432/tcp'].some(binding =>
    binding.HostIp === '127.0.0.1' && binding.HostPort === url.port));
  execFileSync('docker', ['restart', name], { timeout: 60_000 });
  // Docker may assign a different ephemeral host port after restart.
  const [running] = JSON.parse(execFileSync('docker', ['inspect', name], { encoding: 'utf8' }));
  const binding = running.NetworkSettings.Ports['5432/tcp'].find(item => item.HostIp === '127.0.0.1');
  assert.ok(binding);
  url.port = binding.HostPort;
  databaseUrl = url.toString();
  return true;
}

async function waitForDatabase(pool) {
  for (let i = 0; i < 120; i++) {
    try { await pool.query('SELECT 1'); return; } catch {}
    await new Promise(resolve => setTimeout(resolve, 250));
  }
  throw Error('Dedicated test PostgreSQL did not become ready');
}

test('authenticated PostgreSQL forecasting, input parity, rolling CGM, restart and rollback', async () => {
  assert.ok(databaseUrl && new URL(databaseUrl).pathname.includes('_test'));
  assert.ok(['127.0.0.1', 'localhost', '[::1]'].includes(new URL(databaseUrl).hostname),
    'E2E requires an isolated loopback PostgreSQL test database');
  let pool = createPool({ connectionString: databaseUrl });
  let service, backend;
  const runId = Date.now();
  const idA = `phase30-a-${runId}`;
  const idB = `phase30-b-${runId}`;
  const measurements = [];
  let databaseRestarted = false;
  let mobileClientVerified = false;
  async function register(id) {
    const response = await request('auth/bridge', null, { account: { id, role: 'patient', email: `${id}@example.test`,
      password: 'test-password', patientProfile: { fullName: id, age: '30', weight: '70', height: '170',
        diabetesType: 'Type 1 Diabetes', selectedDoctorId: 'DR-001' } } });
    assert.equal(response.status, 200, JSON.stringify(response.body));
    const login = await request('auth/login', null, { email: `${id}@example.test`, password: 'test-password', role: 'patient' });
    assert.equal(login.status, 200);
    return login.body.token;
  }
  async function seed(id, origin, days, glucose) {
    const steps = days*288;
    // Reverse chronological insertion; the API must read the actual timestamp order.
    await pool.query(`INSERT INTO glucose_readings(id,patient_id,measured_at,glucose_mg_dl,source)
      SELECT $1 || '-g-' || i,$1,$2::timestamptz - (i*interval '5 minutes'),$3::numeric+5*sin(i/30.0),'cgm'
      FROM generate_series(0,$4::int) AS i`, [id,origin,glucose,steps]);
    await pool.query(`INSERT INTO basal_schedule_entries(id,patient_id,rate_u_per_hour,effective_from,effective_to,timezone,schedule_kind)
      VALUES($1||'-basal',$1,0.75,$2::timestamptz-($3::int*interval '1 day'),$2::timestamptz-interval '7 minutes 30 seconds','UTC','confirmed_delivery'),
      ($1||'-basal-new',$1,1.25,$2::timestamptz-interval '7 minutes 30 seconds',NULL,'UTC','confirmed_delivery'),
      ($1||'-basal-planned',$1,9,$2::timestamptz-interval '3 hours',NULL,'UTC','prescribed_planned')`, [id,origin,days]);
    await pool.query(`INSERT INTO meals(id,patient_id,announced_carbs_g,planned_eating_at,status,actual_eating_at,consumed_carbs_g,decision_source)
      SELECT $1||'-meal-'||i,$1,40,$2::timestamptz-i*interval '8 hours','eaten',
      $2::timestamptz-i*interval '8 hours',35,'user_chosen' FROM generate_series(1,$3::int) AS i`, [id,origin,days*3-1]);
    await pool.query(`INSERT INTO insulin_doses(id,patient_id,administered_units,administered_at,decision_source)
      SELECT $1||'-dose-'||i,$1,2,$2::timestamptz-i*interval '8 hours','user_decided' FROM generate_series(1,$3::int) AS i`, [id,origin,days*3-1]);
    // The existing origin event is retained, but planned events and manual
    // glucose must never change the deployment forecast controls or origin.
    await pool.query(`INSERT INTO meals(id,patient_id,announced_carbs_g,planned_eating_at,status,actual_eating_at,consumed_carbs_g,decision_source)
      VALUES ($1||'-meal-origin',$1,15,$2,'eaten',$2,12,'user_chosen'),
      ($1||'-meal-future',$1,200,$2::timestamptz+interval '1 hour','planned',NULL,NULL,'user_chosen')`,[id,origin]);
    await pool.query(`INSERT INTO insulin_doses(id,patient_id,administered_units,administered_at,decision_source)
      VALUES ($1||'-dose-origin',$1,1.25,$2,'user_decided')`, [id,origin]);
    await pool.query(`INSERT INTO glucose_readings(id,patient_id,measured_at,glucose_mg_dl,source)
      VALUES ($1||'-manual',$1,$2::timestamptz+interval '15 seconds',300,'manual')`, [id,origin]);
  }

  async function reconstructedInput(patient, originAt, snapshot) {
    // Re-read independent table records from the test database. The primary
    // window and long-history digest must match the actual saved API input.
    const origin = new Date(originAt);
    const start = new Date(+origin-personalizationDurationMs);
    const glucose = (await pool.query(`SELECT measured_at AS at, glucose_mg_dl AS value FROM glucose_readings
      WHERE patient_id=$1 AND source='cgm' AND measured_at <= $2 AND measured_at >= $3 ORDER BY measured_at,id`,
    [patient,origin,new Date(+start-intervalMs)])).rows;
    const meals = (await pool.query(`SELECT actual_eating_at AS at, announced_carbs_g AS announced, consumed_carbs_g AS consumed
      FROM meals WHERE patient_id=$1 AND status='eaten' AND actual_eating_at BETWEEN $2 AND $3 ORDER BY actual_eating_at,id`,
    [patient,start,origin])).rows;
    const doses = (await pool.query(`SELECT administered_at AS at, administered_units AS units FROM insulin_doses
      WHERE patient_id=$1 AND administered_at BETWEEN $2 AND $3 ORDER BY administered_at,id`,[patient,start,origin])).rows;
    const basal = (await pool.query(`SELECT effective_from AS start,effective_to AS end,rate_u_per_hour AS rate
      FROM basal_schedule_entries WHERE patient_id=$1 AND schedule_kind='confirmed_delivery' AND effective_from <= $2
      AND (effective_to IS NULL OR effective_to > $3) ORDER BY effective_from`,[patient,origin,start])).rows;
    const input = buildPersonalizedForecastInput({glucose,meals,doses,basal}, +origin);
    assert.equal(input.origin,+origin);
    for (const field of ['history','consumed','future','glucoseTimes']) {
      assert.deepEqual(JSON.parse(JSON.stringify(input[field])),snapshot[field]);
    }
    if (input.personalizationHistory) {
      assert.equal(contentHash(input.personalizationHistory),snapshot.personalizationHistorySha256);
      assert.equal(input.personalizationHistory.length,snapshot.personalizationHistoryRows);
    } else {
      assert.equal(snapshot.personalizationHistoryRows,undefined);
    }
    assert.ok(input.glucoseTimes.every((at, i) => +new Date(at) <= +origin-(288-i)*intervalMs));
    assert.ok(input.glucoseTimes.every((at,i) => i===0 || +new Date(at)>+new Date(input.glucoseTimes[i-1])));
    assert.ok(input.future.every((row,i) => row[0]===input.history.at(-1)[1] &&
      (i===0 || row[1]===0 && row[2]===0)));
    assert.equal(input.future[0][1],input.history.at(-1)[2]);
    assert.equal(input.future[0][2],input.consumed.at(-1));
    return {originAt,history:input.history,consumed:input.consumed,future:input.future,
      ...(input.personalizationHistory ? {personalizationHistory:input.personalizationHistory}: {})};
  }

  async function forecast(bearer, patient, expectedHash, label, compare = true, body) {
    const r = await request('prediction/glucose', bearer,body);
    assert.equal(r.status, 200, JSON.stringify(r.body));
    const result = r.body.forecast;
    assert.equal(result.checkpointVersion, expectedHash);
    assert.equal(result.modelVersion,expectedHash===r6Hash?'gru-hovorka-r6-seed123-v1':'gru-hovorka-final-v1');
    assert.equal(result.points.length, 24);
    assert.ok(result.points.every((point,i) => point.glucoseMgDl>0 && Number.isFinite(point.glucoseMgDl) &&
      point.minutes === (i+1)*5 && Date.parse(point.predictedAt) === Date.parse(result.originAt)+(i+1)*intervalMs));
    const stored = await pool.query('SELECT * FROM predictions WHERE id=$1',[result.id]);
    assert.equal(stored.rowCount,1);
    const row=stored.rows[0];
    assert.equal(row.patient_id,patient);
    assert.equal(row.requested_by_user_id,patient);
    assert.equal(row.checkpoint_version,expectedHash);
    assert.equal(row.model_version,result.modelVersion);
    assert.equal(row.forecast_origin_at.toISOString(),result.originAt);
    assert.equal(row.status,'completed');
    assert.equal(row.horizon_minutes,120);
    assert.equal(row.interval_minutes,5);
    assert.deepEqual(row.future_input_assumptions,result.assumptions);
    const persisted = await pool.query('SELECT point_index,predicted_at,glucose_mg_dl FROM prediction_points WHERE prediction_id=$1 ORDER BY point_index',[result.id]);
    assert.deepEqual(persisted.rows.map(point=>({minutes:(point.point_index+1)*5,predictedAt:point.predicted_at.toISOString(),
      glucoseMgDl:Number(point.glucose_mg_dl)})),result.points);
    const audit = await pool.query("SELECT actor_user_id FROM audit_events WHERE entity_id=$1 AND event_type='glucose_forecast.generated'",[result.id]);
    assert.deepEqual(audit.rows,[{actor_user_id:patient}]);
    const inputs = await reconstructedInput(patient,result.originAt,row.input_snapshot);
    let maxDirectDelta = null;
    let personalization = null;
    if (expectedHash === r6Hash && compare) {
      const direct = directInference(inputs);
      assert.equal(direct.values.length,24);
      maxDirectDelta = Math.max(...result.points.map((point,i)=>Math.abs(point.glucoseMgDl-direct.values[i])));
      assert.ok(maxDirectDelta<=0.003,`Direct R6 difference ${maxDirectDelta} mg/dL`);
      personalization = direct.personalization;
    }
    measurements.push({label,model:result.modelVersion,latencyMs:r.latencyMs,historyRows:inputs.personalizationHistory?.length||289,
      endpoints:[30,60,120].map(h=>({minutes:h,glucoseMgDl:result.points[h/5-1].glucoseMgDl})),maxDirectDelta,personalization});
    return {result,stored:row,inputs};
  }
  const restartApplications = async (choice) => {
    await stop(backend);
    await stop(service);
    backend=null;
    service=startPrediction(choice);
    await ready(service,modelRoot);
    backend=startBackend();
    await ready(backend,root+'health');
    const health=await request('health',null,undefined,'GET');
    assert.deepEqual(health.body,{status:'ok',database:'postgresql'});
  };

  try {
    service = startPrediction();
    await ready(service, modelRoot);
    backend=startBackend();
    await ready(backend,root+'health');
    const a = await register(idA);
    const b = await register(idB);
    const origin = new Date(Date.now()-90_000).toISOString();
    await seed(idA,origin,51,145);
    assert.equal((await request('prediction/glucose', null)).status,401);
    assert.equal((await request('prediction/glucose', b)).status,422);
    const doctor=await request('auth/login',null,{email:'sarah.ahmed@clinic.example',password:'password',role:'doctor'});
    assert.equal(doctor.status,200);
    assert.equal((await request('prediction/glucose',doctor.body.token)).status,403);
    const privateUnauthorized=await fetch(modelRoot+'/internal/forecast',{method:'POST',headers:{'Content-Type':'application/json'},body:'{}'});
    assert.equal(privateUnauthorized.status,401);
    const first = await forecast(a,idA,r6Hash,'51-day history');
    assert.equal(first.result.originAt,origin);
    assert.equal(first.stored.input_snapshot.personalizationHistoryRows,14689);
    assert.deepEqual(first.inputs.history.at(-1),[145,1.25,1.25,15]);
    assert.equal(first.inputs.consumed.at(-1),12);
    assert.equal(first.inputs.history[286][1],1.0);
    assert.equal(first.inputs.history[287][1],1.25);
    assert.deepEqual(first.inputs.history[192].slice(2),[2,40]);
    assert.equal(first.inputs.consumed[192],35);
    assert.deepEqual(first.inputs.future[0],[1.25,1.25,12]);
    assert.deepEqual(first.inputs.future.slice(1),Array.from({length:23},()=>[1.25,0,0]));
    await seed(idB,origin,1,195);
    const second = await forecast(b,idB,r6Hash,'24-hour history');
    assert.equal(second.inputs.personalizationHistory,undefined);
    assert.notDeepEqual(first.result.points,second.result.points);
    const claimedOther=await forecast(a,idA,r6Hash,'ignored other-patient request body',false,{patientId:idB});
    assert.deepEqual(claimedOther.result,first.result);
    const snapshots=await Promise.all([request('snapshot',a,undefined,'GET'),request('snapshot',b,undefined,'GET')]);
    for (const [i,snapshot] of snapshots.entries()) {
      const patient=[idA,idB][i];
      assert.equal(snapshot.status,200);
      assert.equal(snapshot.body.glucoseForecastEnabled,true);
      assert.equal(snapshot.body.account.id,patient);
      for (const field of ['glucose','food','bolus']) {
        assert.ok(snapshot.body[field].length>0);
        assert.ok(snapshot.body[field].every(row=>row.patientSlug===patient));
      }
    }
    // Insufficient contiguous CGM and missing confirmed basal must be rejected
    // even when the other patient has a full 51 days of data.
    const gap=(await pool.query("DELETE FROM glucose_readings WHERE id=$1 RETURNING *",[idB+'-g-100'])).rows[0];
    assert.ok(gap);
    const missingCgm=await request('prediction/glucose',b);
    assert.equal(missingCgm.status,422);
    assert.match(missingCgm.body.error,/complete 24-hour CGM history/);
    await pool.query("INSERT INTO glucose_readings(id,patient_id,measured_at,glucose_mg_dl,source) VALUES($1,$2,$3,$4,$5)",
      [gap.id,gap.patient_id,gap.measured_at,gap.glucose_mg_dl,gap.source]);
    await pool.query("UPDATE basal_schedule_entries SET effective_from=effective_from+interval '5 minutes' WHERE id=$1",[idB+'-basal']);
    const missingBasal=await request('prediction/glucose',b);
    assert.equal(missingBasal.status,422);
    assert.match(missingBasal.body.error,/Confirmed basal delivery/);
    await pool.query("UPDATE basal_schedule_entries SET effective_from=effective_from-interval '5 minutes' WHERE id=$1",[idB+'-basal']);

    // Restart both actual application processes and, when the dedicated
    // ephemeral container is provided, also restart PostgreSQL itself.
    await stop(backend); backend=null;
    await stop(service); service=null;
    if (process.env.PHASE301_TEST_POSTGRES_CONTAINER) {
      await pool.end();
      databaseRestarted=restartTestPostgres();
      pool=createPool({connectionString:databaseUrl});
      await waitForDatabase(pool);
    }
    await restartApplications();
    const restarted=await forecast(a,idA,r6Hash,'after service restart',false);
    assert.deepEqual(restarted.result,first.result);
    await restartApplications('a0');
    const rolledBack=await forecast(a,idA,a0Hash,'configured A0 rollback',false);
    assert.notEqual(rolledBack.result.id,first.result.id);
    await restartApplications();
    const restored=await forecast(a,idA,r6Hash,'restored default R6',false);
    assert.deepEqual(restored.result,first.result);

    // Upload a new measurement through the actual authenticated LinX endpoint.
    // A therapy event recorded since the old CGM boundary must first cause 422.
    const nextAt=Date.parse(origin)+60_000;
    await pool.query(`INSERT INTO insulin_doses(id,patient_id,administered_units,administered_at,decision_source)
      VALUES ($1||'-dose-new',$1,0.5,$2,'user_decided')`,[idA,new Date(nextAt-30_000)]);
    const newerLog=await request('prediction/glucose',a);
    assert.equal(newerLog.status,422);
    assert.match(newerLog.body.error,/after the latest medical log/);
    const connection=await request('cgm/linx',a);
    assert.equal(connection.status,201);
    const apiSecret=createHash('sha1').update(connection.body.apiSecret).digest('hex');
    const uploaded=await request('v1/entries.json',null,[{type:'sgv',date:nextAt,sgv:170}],'POST',{'api-secret':apiSecret});
    assert.equal(uploaded.status,200,JSON.stringify(uploaded.body));
    const rolled=await forecast(a,idA,r6Hash,'after actual LinX CGM upload');
    assert.equal(rolled.result.originAt,new Date(nextAt).toISOString());
    assert.equal(rolled.inputs.history.at(-1)[0],170);
    assert.equal(rolled.inputs.history.at(-2)[2],1.75);
    assert.deepEqual(rolled.inputs.future[0],[1.25,0,0]);
    assert.notEqual(rolled.result.id,first.result.id);
    assert.notDeepEqual(rolled.result.points,first.result.points);
    const otherUnchanged=await forecast(b,idB,r6Hash,'other patient unchanged after upload',false);
    assert.deepEqual(otherUnchanged.result,second.result);
    const flutter=process.env.PHASE301_TEST_FLUTTER;
    if (flutter) {
      const mobile=fileURLToPath(new URL('../../../apps/mobile/',import.meta.url));
      const endpoints=[30,60,120].map(h=>({minutes:h,glucoseMgDl:rolled.result.points[h/5-1].glucoseMgDl}));
      const output=execFileSync(flutter,['--no-version-check','test','--no-pub','test/live_forecast_api_test.dart',
        `--dart-define=API_BASE_URL=${root.replace(/\/api\/$/,'')}`,
        `--dart-define=PHASE301_TEST_EMAIL=${idA}@example.test`,
        `--dart-define=PHASE301_EXPECTED_FORECAST_ID=${rolled.result.id}`,
        `--dart-define=PHASE301_EXPECTED_ENDPOINTS=${JSON.stringify(endpoints)}`],
        {cwd:mobile,timeout:120_000,encoding:'utf8',maxBuffer:2_000_000,
          env:{...process.env,CI:'true',FLUTTER_SUPPRESS_ANALYTICS:'true',DART_SUPPRESS_ANALYTICS:'true'}});
      console.log(output);
      mobileClientVerified=true;
    }
    const counts=await pool.query("SELECT patient_id,count(*)::int AS count FROM predictions WHERE patient_id=ANY($1::text[]) GROUP BY patient_id ORDER BY patient_id",[[idA,idB]]);
    assert.deepEqual(counts.rows,[{patient_id:idA,count:3},{patient_id:idB,count:1}]);
    console.log(service.output());
    console.log('PHASE301_MEASUREMENTS '+JSON.stringify({databaseRestarted,mobileClientVerified,measurements}));
  } finally {
    await stop(backend);
    await stop(service);
    await pool.end();
  }
});
