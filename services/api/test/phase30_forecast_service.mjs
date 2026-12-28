// Uses the real Node forecast entry point and real authenticated Python HTTP
// service. The storage fixture substitutes for PostgreSQL when unavailable.
import assert from 'node:assert/strict';
import { spawn } from 'node:child_process';
import { once } from 'node:events';
import { test } from 'node:test';
import { performance } from 'node:perf_hooks';
import { fileURLToPath } from 'node:url';
import { runForecast } from '../forecast.mjs';

const token = 'phase30-local-integration';
const prediction = process.env.PREDICTION_TEST_ROOT || fileURLToPath(new URL('../../prediction/', import.meta.url));
const port = 49500 + Math.floor(Math.random()*400);
const url = `http://127.0.0.1:${port}/internal/forecast`;
const python = process.env.PREDICTION_TEST_PYTHON || 'python3';
const expected = '2565a0fee59e6b4ded313dbbab63630fe7c47bf401b3e08744ef7476915138a9';

async function start(choice) {
  const env = {...process.env, PREDICTION_SERVICE_TOKEN:token, PREDICTION_PORT:String(port), PREDICTION_HOST:'127.0.0.1'};
  delete env.PREDICTION_MODEL;
  if (choice) env.PREDICTION_MODEL = choice;
  const proc = spawn(python, ['forecast_server.py'], {cwd:prediction,env,stdio:['ignore','pipe','pipe']});
  let output = '';
  proc.stdout.on('data',d=>{output+=d;});
  proc.stderr.on('data',d=>{output+=d;});
  for (let i=0;i<900;i++) {
    if (proc.exitCode != null) throw Error(output);
    try {
      const r=await fetch(url,{method:'POST',signal:AbortSignal.timeout(200)});
      assert.equal(r.status,401);
      return {proc, log:()=>output};
    } catch {}
    await new Promise(resolve=>setTimeout(resolve,100));
  }
  proc.kill();
  throw Error(output);
}

async function stop(server) {
  const end=once(server.proc,'exit');
  server.proc.kill();
  await end;
}

function fixture(origin) {
  const rows = new Map();
  const saved = new Map();
  const points = new Map();
  function seed(id, days, level) {
    const from = new Date(origin-days*86400000);
    const glucose = Array.from({length:288*days+1},(_,i)=>({at:new Date(+from+i*300000),value:level+5*Math.sin(i/30)}));
    const meals = Array.from({length:days*3-1},(_,i)=>({at:new Date(origin-(i+1)*8*3600000),announced:40,consumed:40})).reverse();
    rows.set(id,{glucose,meals,doses:meals.map(m=>({at:m.at,units:2})),basal:[{start:from,end:null,rate:1}]});
  }
  return { saved, seed, pool: {
    async connect() {
      return {release(){},async query(sql,params=[]){
        if (/^(BEGIN|COMMIT|ROLLBACK|SET TRANSACTION)/.test(sql)) return {rows:[]};
        if (/SELECT measured_at/.test(sql)) return {rows:rows.get(params[0])?.glucose||[]};
        if (/SELECT administered_at/.test(sql)) return {rows:rows.get(params[0])?.doses||[]};
        if (/SELECT actual_eating_at/.test(sql)) return {rows:rows.get(params[0])?.meals||[]};
        if (/SELECT effective_from/.test(sql)) return {rows:rows.get(params[0])?.basal||[]};
        if (/INSERT INTO predictions/.test(sql)) {
          if (saved.has(params[0])) return {rowCount:0};
          saved.set(params[0],{patient:params[1],model:params[3],checkpoint:params[4],snapshot:JSON.parse(params[7])});
          return {rowCount:1};
        }
        if (/INSERT INTO prediction_points/.test(sql)) {
          points.set(params[0],JSON.parse(params[1]));
          return {rowCount:24};
        }
        if (/SELECT point_index/.test(sql)) return {rows:points.get(params[0]).map((p,i)=>({point_index:i,predicted_at:new Date(p.predictedAt),glucose_mg_dl:p.glucoseMgDl}))};
        if (/INSERT INTO audit_events/.test(sql)) return {rowCount:1};
        throw Error('Unexpected SQL '+sql);
      }};
    }
  }};
}

test('real Node-to-Python forecast, private token, default restart, and A0 rollback', async()=>{
  let service;
  const db=fixture(Date.now()-30000);
  db.seed('patient-a',51,145);
  const measures=[];
  async function forecast(patient,label) {
    const start=performance.now();
    const result=await runForecast(db.pool,{url,token},patient);
    assert.equal(result.points.length,24);
    const stored=db.saved.get(result.id);
    assert.equal(stored.patient,patient);
    assert.equal(stored.checkpoint,result.checkpointVersion);
    measures.push({label,model:result.modelVersion,roundTripMs:performance.now()-start});
    return result;
  }
  try {
    service=await start();
    await assert.rejects(()=>runForecast(db.pool,{url,token},'patient-b'),{status:422});
    const first=await forecast('patient-a','51 days');
    assert.equal(first.checkpointVersion,expected);
    assert.equal(db.saved.get(first.id).snapshot.personalizationHistoryRows,14689);
    db.seed('patient-b',1,195);
    const other=await forecast('patient-b','24 hours');
    assert.equal(other.checkpointVersion,expected);
    assert.notDeepEqual(first.points,other.points);
    console.log(service.log());
    await stop(service);
    service=await start();
    const restarted=await forecast('patient-a','restart');
    assert.equal(restarted.checkpointVersion,expected);
    assert.deepEqual(first.points,restarted.points);
    console.log(service.log());
    await stop(service);
    service=await start('a0');
    const rollback=await forecast('patient-a','A0 rollback');
    assert.equal(rollback.modelVersion,'gru-hovorka-final-v1');
    assert.notEqual(rollback.checkpointVersion,expected);
    console.log(service.log());
    console.log('PHASE30_HTTP_MEASUREMENTS '+JSON.stringify(measures));
  } finally { if (service) await stop(service); }
});
