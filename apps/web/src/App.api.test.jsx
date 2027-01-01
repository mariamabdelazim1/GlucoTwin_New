// @vitest-environment jsdom
import React from 'react';
import { act, cleanup, fireEvent, render, screen } from '@testing-library/react';
import { BrowserRouter } from 'react-router-dom';
import { afterAll, afterEach, beforeAll, describe, expect, test, vi } from 'vitest';
import { spawn } from 'node:child_process';
import { resolve } from 'node:path';
import pg from 'pg';
import App from './App';

const databaseUrl = process.env.TEST_DATABASE_URL;
const databaseName = databaseUrl ? new URL(databaseUrl).pathname : '';
const enabled = Boolean(databaseUrl && databaseName.includes('_test'));
const predictionPython = process.env.PREDICTION_TEST_PYTHON;
const predictionPort = 49000 + Math.floor(Math.random() * 900);
const predictionOrigin = `http://127.0.0.1:${predictionPort}`;
const predictionToken = 'react-phase301-test-only';
const port = 41000 + Math.floor(Math.random() * 8000);
const apiOrigin = `http://127.0.0.1:${port}`;
const nativeFetch = globalThis.fetch;
const nativeSetTimeout = globalThis.setTimeout.bind(globalThis);
let server;
let predictionService;
let pool;
let patient;
let apiStderr = '';
let apiExit = null;
let registrationStatus = null;
let activeDiagnostics = () => '';

const safeError = (value) => value instanceof Error
  ? `${value.name}: ${value.message}`
  : typeof value === 'string' ? value : typeof value;

function sanitizedApiStderr() {
  return apiStderr.replace(/Bearer\s+\S+/gi, 'Bearer [redacted]').slice(-2000);
}

async function api(path, init) {
  const response = await nativeFetch(`${apiOrigin}/api/${path}`, {
    ...init,
    headers: { 'Content-Type': 'application/json', ...init?.headers },
  });
  return { status: response.status, body: await response.json() };
}

async function eventually(label, assertion, attempts = 200) {
  let lastError;
  for (let attempt = 0; attempt < attempts; attempt++) {
    try { return assertion(); } catch (error) { lastError = error; }
    await act(async () => {
      await new Promise((resolveWait) => nativeSetTimeout(resolveWait, 10));
    });
  }
  throw new Error(`Timed out waiting for ${label} after ${attempts * 10} ms: ${lastError?.message || lastError}\n${activeDiagnostics()}`);
}

describe.skipIf(!enabled)('React synchronization against PostgreSQL', () => {
  beforeAll(async () => {
    if (predictionPython) {
      expect(['127.0.0.1','localhost','[::1]']).toContain(new URL(databaseUrl).hostname);
      const env = { ...process.env, PREDICTION_HOST: '127.0.0.1', PREDICTION_PORT: String(predictionPort),
        PREDICTION_SERVICE_TOKEN: predictionToken };
      delete env.PREDICTION_MODEL;
      predictionService=spawn(predictionPython,['forecast_server.py'],{
        cwd:resolve(process.cwd(),'../../services/prediction'),env,stdio:['ignore','pipe','pipe']
      });
      let output='';
      predictionService.stdout.on('data',chunk=>{output+=chunk;});
      predictionService.stderr.on('data',chunk=>{output+=chunk;});
      for (let attempt=0;attempt<900;attempt++) {
        if (predictionService.exitCode!==null) throw new Error(output);
        try {
          const response=await nativeFetch(predictionOrigin+'/internal/forecast',{method:'POST',signal:AbortSignal.timeout(200)});
          if (response.status===401) break;
        } catch {}
        await new Promise(resolveWait=>nativeSetTimeout(resolveWait,100));
        if (attempt===899) throw new Error('Python prediction service did not start: '+output);
      }
    }
    const apiFile = resolve(process.cwd(), '../../services/api/index.mjs');
    server = spawn(process.execPath, [apiFile], {
      env: { ...process.env, DATABASE_URL: databaseUrl, SYNC_PORT: String(port), TOKEN_SECRET: 'react-integration-test-secret',
        PREDICTION_SERVICE_URL: predictionPython ? predictionOrigin : '', PREDICTION_SERVICE_TOKEN: predictionPython ? predictionToken : '',
        NIGHTSCOUT_PATIENT_ID:'',NIGHTSCOUT_URL:'',NIGHTSCOUT_READ_TOKEN:'',LINX_UPLOAD_BASE_URL:'' },
      stdio: ['ignore', 'pipe', 'pipe'],
    });
    let startupOutput = '';
    server.stdout.on('data', (chunk) => { startupOutput += chunk; });
    server.stderr.on('data', (chunk) => { apiStderr += chunk; });
    server.on('exit', (code, signal) => { apiExit = { code, signal }; });
    for (let attempt = 0; attempt < 100; attempt++) {
      if (server.exitCode !== null) throw new Error(`API exited during startup (${JSON.stringify(apiExit)}): ${sanitizedApiStderr() || startupOutput.slice(-2000)}`);
      try { if ((await api('health')).status === 200) break; } catch {}
      await new Promise((resolveWait) => nativeSetTimeout(resolveWait, 25));
      if (attempt === 99) throw new Error(`API did not become ready (${JSON.stringify(apiExit)}): ${sanitizedApiStderr() || startupOutput.slice(-2000)}`);
    }
    const suffix = `${Date.now()}-${Math.floor(Math.random() * 1e6)}`;
    patient = { id: `react-sync-${suffix}`, email: `react-sync-${suffix}@example.test`, password: 'test-password' };
    const registered = await api('auth/bridge', { method: 'POST', body: JSON.stringify({ account: {
      id: patient.id, role: 'patient', email: patient.email, password: patient.password,
      patientProfile: { fullName: 'React Sync Patient', age: '30', weight: '70', height: '170', diabetesType: 'Type 1 Diabetes', selectedDoctorId: 'DR-001' },
    } }) });
    registrationStatus = registered.status;
    expect(registered.status).toBe(200);
    pool = new pg.Pool({ connectionString: databaseUrl });
  }, 120000);

  afterEach(() => {
    cleanup();
    vi.restoreAllMocks();
    globalThis.fetch = nativeFetch;
    activeDiagnostics = () => '';
    localStorage.clear();
    sessionStorage.clear();
  });

  afterAll(async () => {
    await pool?.end();
    if (server && server.exitCode === null) {
      server.kill('SIGTERM');
      await new Promise((resolveExit) => server.once('exit', resolveExit));
    }
    if (predictionService && predictionService.exitCode === null && predictionService.signalCode === null) {
      predictionService.kill('SIGTERM');
      await new Promise((resolveExit)=>predictionService.once('exit',resolveExit));
    }
  });

  test('a form-created manual bolus uploads once across repeated polling cycles', async () => {
    const phases = {
      formSubmitted: false,
      loginRequestsStarted: 0,
      bridgeRequestsStarted: 0,
      loginResponseStatus: null,
      loginResponsesParsed: 0,
      bridgeResponseStatus: null,
      bridgeResponsesParsed: 0,
      snapshotRequestsStarted: 0,
      snapshotResponseStatus: null,
      snapshotResponsesParsed: 0,
      bolusPosts: 0,
      bolusResponseStatuses: [],
      completedPollingCycles: 0,
    };
    let uploadedId;
    let pollingInterval;
    let intervalId = 1;
    const reactErrors = [];
    const originalConsoleError = console.error;
    vi.spyOn(console, 'error').mockImplementation((...args) => {
      reactErrors.push(args.map(safeError).join(' | '));
      originalConsoleError(...args);
    });
    vi.spyOn(window, 'setInterval').mockImplementation((callback, delay) => {
      const id = intervalId++;
      if (delay === 4000) pollingInterval = callback;
      return id;
    });
    vi.spyOn(window, 'clearInterval').mockImplementation(() => {});
    activeDiagnostics = () => JSON.stringify({
      apiExit,
      apiStderr: sanitizedApiStderr(),
      registrationStatus,
      ...phases,
      sessionStored: Boolean(sessionStorage.getItem('ddt.session.v1')),
      tokenStored: Boolean(sessionStorage.getItem('ddt.sync.token')),
      route: window.location.pathname,
      pollingIntervalRegistered: typeof pollingInterval === 'function',
      reactErrors,
    });

    const forwardJsonResponse = async (response, onParsed) => {
      const body = await response.text();
      const forwarded = new Response(body, { status: response.status, statusText: response.statusText, headers: response.headers });
      forwarded.json = async () => {
        const parsed = JSON.parse(body);
        onParsed();
        return parsed;
      };
      return forwarded;
    };
    globalThis.fetch = vi.fn(async (input, init) => {
      const raw = typeof input === 'string' ? input : input.url;
      const url = raw.startsWith('/api/') ? `${apiOrigin}${raw}` : raw;
      if (url.endsWith('/api/bolus') && init?.method === 'POST') {
        phases.bolusPosts += 1;
        uploadedId = JSON.parse(init.body).id;
        try {
          const response = await nativeFetch(url, init);
          phases.bolusResponseStatuses.push(response.status);
          return response;
        } catch (error) {
          reactErrors.push(`bolus request: ${safeError(error)}`);
          throw error;
        }
      }
      const isLogin = url.endsWith('/api/auth/login') && init?.method === 'POST';
      const isBridge = url.endsWith('/api/auth/bridge') && init?.method === 'POST';
      if (isLogin) phases.loginRequestsStarted += 1;
      if (isBridge) phases.bridgeRequestsStarted += 1;
      const isSnapshot = url.endsWith('/api/snapshot') && (!init?.method || init.method === 'GET');
      if (isSnapshot) phases.snapshotRequestsStarted += 1;
      try {
        const response = await nativeFetch(url, init);
        if (isLogin) {
          phases.loginResponseStatus = response.status;
          return forwardJsonResponse(response, () => { phases.loginResponsesParsed += 1; });
        }
        if (isBridge) {
          phases.bridgeResponseStatus = response.status;
          return forwardJsonResponse(response, () => { phases.bridgeResponsesParsed += 1; });
        }
        if (isSnapshot) {
          phases.snapshotResponseStatus = response.status;
          return forwardJsonResponse(response, () => { phases.snapshotResponsesParsed += 1; });
        }
        return response;
      } catch (error) {
        reactErrors.push(`request ${new URL(url).pathname}: ${safeError(error)}`);
        throw error;
      }
    });

    const baselineId = `initial-snapshot-${patient.id}`;
    await pool.query(`INSERT INTO insulin_doses(id,patient_id,administered_at,administered_units,decision_source,legacy_payload)
      VALUES($1,$2,$3,1.1,'user_decided','{}')`, [baselineId, patient.id, new Date().toISOString()]);
    const sensorOrigin = Date.now() - 60_000;
    await pool.query(`INSERT INTO glucose_readings(id,patient_id,measured_at,glucose_mg_dl,source,legacy_payload)
      VALUES($1,$2,$3,157,'cgm',$4)`, [`initial-cgm-${patient.id}`, patient.id, new Date(sensorOrigin).toISOString(), JSON.stringify({ uploadSource: 'linx' })]);
    window.history.pushState({}, '', '/login/patient');
    render(<BrowserRouter><App /></BrowserRouter>);

    fireEvent.change(screen.getByLabelText('Email or username'), { target: { value: patient.email } });
    fireEvent.change(screen.getByLabelText('Password'), { target: { value: patient.password } });
    screen.getByRole('button', { name: 'Sign in' }).closest('form').addEventListener('submit', () => { phases.formSubmitted = true; }, { once: true });
    fireEvent.click(screen.getByRole('button', { name: 'Sign in' }));
    await eventually('the sign-in form submit event', () => expect(phases.formSubmitted).toBe(true));
    await eventually('the login request to start after form submission', () => expect(phases.loginRequestsStarted).toBe(1));
    await eventually('the login response to return successfully', () => expect(phases.loginResponseStatus).toBe(200));
    await eventually('the login response JSON to be consumed', () => expect(phases.loginResponsesParsed).toBe(1));
    await eventually('the authenticated session to be stored', () => expect(JSON.parse(sessionStorage.getItem('ddt.session.v1')).id).toBe(patient.id));
    await eventually('the authenticated public account to be persisted without credentials', () => {
      const stored = JSON.parse(localStorage.getItem('ddt.accounts.v1')).find((item) => item.id === patient.id);
      expect(stored).toBeTruthy();
      expect(stored).not.toHaveProperty('password');
      expect(localStorage.getItem('ddt.accounts.v1')).not.toContain(patient.password);
      expect(sessionStorage.getItem('ddt.session.v1')).not.toContain(patient.password);
    });
    await eventually('routing to the patient dashboard', () => expect(window.location.pathname).toBe('/patient/dashboard'));
    await eventually('the patient dashboard to render after sign-in', () => expect(screen.getByText('Welcome, React Sync Patient')).toBeTruthy());
    await eventually('the initial snapshot request to start', () => expect(phases.snapshotRequestsStarted).toBe(1));
    await eventually('the initial snapshot response to return successfully', () => expect(phases.snapshotResponseStatus).toBe(200));
    await eventually('the initial snapshot response JSON to be consumed', () => expect(phases.snapshotResponsesParsed).toBe(1));
    await eventually('React to render the initial snapshot reading', () => expect(screen.getByText('1.1 U')).toBeTruthy());
    await eventually('React to render the actual CGM reading for a non-demo patient', () => expect(screen.getByText('157 mg/dL')).toBeTruthy());
    expect(screen.getByRole('heading', { name: 'CGM readings · LinX' })).toBeTruthy();
    expect(screen.queryByText('No CGM connected yet')).toBeNull();
    await eventually('the polling interval to be registered', () => expect(typeof pollingInterval).toBe('function'));
    expect(phases.bolusPosts).toBe(0);

    fireEvent.change(screen.getByLabelText('Bolus units'), { target: { value: '1.23' } });
    fireEvent.click(screen.getByRole('button', { name: 'Log', exact: true }));
    await eventually('the form-created bolus upload', () => expect(phases.bolusPosts).toBe(1));
    await eventually('the bolus upload response', () => expect(phases.bolusResponseStatuses).toEqual([200]));
    await eventually('the uploaded record to be acknowledged in the durable queue', () => {
      expect(JSON.parse(localStorage.getItem('ddt.bolus.v1')).find((item) => item.id === uploadedId)?.syncState).toBe('synced');
    });

    for (let poll = 0; poll < 4; poll++) {
      const markerValue = (2.1 + poll / 10).toFixed(1);
      const markerId = `poll-${poll}-${patient.id}`;
      await pool.query(`INSERT INTO insulin_doses(id,patient_id,administered_at,administered_units,decision_source,legacy_payload)
        VALUES($1,$2,$3,$4,'user_decided','{}')`, [markerId, patient.id, new Date(Date.now() + (poll + 1) * 1000).toISOString(), markerValue]);
      const sensorValue = 161 + poll;
      await pool.query(`INSERT INTO glucose_readings(id,patient_id,measured_at,glucose_mg_dl,source,legacy_payload)
        VALUES($1,$2,$3,$4,'cgm',$5)`, [`cgm-${markerId}`, patient.id, new Date(sensorOrigin + (poll + 1) * 1000).toISOString(), sensorValue, JSON.stringify({ uploadSource: 'linx' })]);
      const expectedSnapshots = poll + 2;
      await act(async () => { await pollingInterval(); });
      await eventually(`poll ${poll + 1} snapshot request to start`, () => expect(phases.snapshotRequestsStarted).toBe(expectedSnapshots));
      await eventually(`poll ${poll + 1} snapshot response JSON to be consumed`, () => expect(phases.snapshotResponsesParsed).toBe(expectedSnapshots));
      await eventually(`React to apply poll ${poll + 1}`, () => expect(screen.getByText(`${markerValue} U`)).toBeTruthy());
      await eventually(`React to refresh CGM after poll ${poll + 1}`, () => expect(screen.getByText(`${sensorValue} mg/dL`)).toBeTruthy());
      await eventually(`poll ${poll + 1} to leave the acknowledged upload out of the pending queue`, () => {
        const stored = JSON.parse(localStorage.getItem('ddt.bolus.v1')).find((item) => item.id === uploadedId);
        expect(stored).toBeTruthy();
        expect(stored.syncState).not.toBe('pending');
        expect(phases.bolusPosts).toBe(1);
      });
      phases.completedPollingCycles += 1;
    }

    expect(phases.completedPollingCycles).toBe(4);
    expect(phases.snapshotRequestsStarted).toBe(5);
    expect(phases.snapshotResponsesParsed).toBe(5);
    expect(phases.bolusPosts).toBe(1);
    expect(Number((await pool.query('SELECT count(*) FROM insulin_doses WHERE id=$1', [uploadedId])).rows[0].count)).toBe(1);
    expect(reactErrors).toEqual([]);
  }, 30000);

  test.skipIf(!predictionPython)('website requests and renders real R6 forecasts after PostgreSQL CGM updates', async () => {
    const id=`react-r6-${Date.now()}-${Math.floor(Math.random()*1e6)}`;
    const email=`${id}@example.test`;
    const password='test-password';
    const registered=await api('auth/bridge',{method:'POST',body:JSON.stringify({account:{
      id,role:'patient',email,password,patientProfile:{fullName:'React R6 Patient',age:'30',weight:'70',height:'170',
        diabetesType:'Type 1 Diabetes',selectedDoctorId:'DR-001'}
    }})});
    expect(registered.status).toBe(200);
    const origin=new Date(Date.now()-90_000);
    await pool.query(`INSERT INTO glucose_readings(id,patient_id,measured_at,glucose_mg_dl,source)
      SELECT $1||'-g-'||i,$1,$2::timestamptz-i*interval '5 minutes',140+5*sin(i/30.0),'cgm'
      FROM generate_series(0,288) AS i`,[id,origin]);
    await pool.query(`INSERT INTO basal_schedule_entries(id,patient_id,rate_u_per_hour,effective_from,timezone,schedule_kind)
      VALUES($1||'-basal',$1,1,$2::timestamptz-interval '1 day','UTC','confirmed_delivery')`,[id,origin]);
    const forecasts=[];
    globalThis.fetch=vi.fn(async(input,init)=>{
      const raw=typeof input==='string'?input:input.url;
      const response=await nativeFetch(raw.startsWith('/api/')?apiOrigin+raw:raw,init);
      if(raw.endsWith('/api/prediction/glucose')&&init?.method==='POST') {
        const body=await response.clone().json();
        forecasts.push({status:response.status,forecast:body.forecast});
      }
      return response;
    });
    window.history.pushState({},'','/login/patient');
    render(<BrowserRouter><App /></BrowserRouter>);
    fireEvent.change(screen.getByLabelText('Email or username'),{target:{value:email}});
    fireEvent.change(screen.getByLabelText('Password'),{target:{value:password}});
    fireEvent.click(screen.getByRole('button',{name:'Sign in'}));
    await eventually('database-enabled forecasting action',()=>expect(screen.getByRole('button',{name:'Generate forecast'})).toBeTruthy(),500);
    const generate=async(count)=>{
      fireEvent.click(screen.getByRole('button',{name:'Generate forecast'}));
      await eventually('real forecast HTTP response',()=>expect(forecasts).toHaveLength(count),500);
      const {status,forecast}=forecasts[count-1];
      expect(status).toBe(200);
      expect(forecast.modelVersion).toBe('gru-hovorka-r6-seed123-v1');
      expect(forecast.checkpointVersion).toBe('2565a0fee59e6b4ded313dbbab63630fe7c47bf401b3e08744ef7476915138a9');
      await eventually('R6 version and all three displayed endpoint values',()=>{
        expect(screen.getByText(/gru-hovorka-r6-seed123-v1/)).toBeTruthy();
        for (const h of [30,60,120]) {
          const box=screen.getByText(`After ${h} min`).closest('article');
          expect(box.textContent).toContain(`${Math.round(forecast.points[h/5-1].glucoseMgDl)} mg/dL`);
        }
      },500);
      const persisted=await pool.query('SELECT patient_id,model_version,checkpoint_version FROM predictions WHERE id=$1',[forecast.id]);
      expect(persisted.rows).toEqual([{patient_id:id,model_version:forecast.modelVersion,checkpoint_version:forecast.checkpointVersion}]);
      return forecast;
    };
    const first=await generate(1);
    expect(first.originAt).toBe(origin.toISOString());
    const later=new Date(+origin+60_000);
    await pool.query(`INSERT INTO glucose_readings(id,patient_id,measured_at,glucose_mg_dl,source)
      VALUES($1||'-new',$1,$2,170,'cgm')`,[id,later]);
    const updated=await generate(2);
    expect(updated.id).not.toBe(first.id);
    expect(updated.originAt).toBe(later.toISOString());
    expect(updated.points).not.toEqual(first.points);
  },30000);

});
