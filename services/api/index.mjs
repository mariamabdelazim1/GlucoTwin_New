import { mealPreview, modelConfig } from './meal-preview.mjs';
import { createServer } from 'node:http';
import { createHmac, randomBytes, timingSafeEqual } from 'node:crypto';
import { existsSync, readFileSync, writeFileSync } from 'node:fs';
import { dirname, join } from 'node:path';
import { fileURLToPath } from 'node:url';
import { tmpdir } from 'node:os';
import { assertDatabaseReady, createPool, withTransaction } from './db.mjs';
import { ApiError, passwordHash, validPassword, validateDoctorRegistration } from './lib.mjs';
import {
  configuredCorsOrigin, configuredTokenSecret, linxDiagnosticEnabled, serverBinding,
} from './runtime_config.mjs';
import { nightscoutConfig, startNightscoutSync } from './nightscout.mjs';
import { forecastConfig, runForecast } from './forecast.mjs';
import {
  acceptLinxUpload, checkLinxCredential, createLinxConnection, disconnectLinx, linxConnection, linxUploadMaxBytes,
  linxUploadRoute, linxUploadSample, linxUploadUrl,
} from './linx_upload.mjs';
import {
  accountByEmail, accountById, addMessage, addPatientRecord, audit, createEmergencyContact,
  deleteEmergencyContact, doctorDirectory, emergencyContacts, importNightscoutReadings, publicAccount, rateDoctor,
  requestDoctor, requestDoctorInTransaction, respondAssignment, snapshot, updateEmergencyContact, updateMeal, updateProfile,
} from './store.mjs';

const serviceDirectory = dirname(fileURLToPath(import.meta.url));
const secretFile = join(serviceDirectory, '.secret');
const configuredSecret = configuredTokenSecret();
const secret = configuredSecret
  ? configuredSecret
  : existsSync(secretFile) ? readFileSync(secretFile) : randomBytes(32);
if (!configuredSecret && !existsSync(secretFile)) writeFileSync(secretFile, secret, { mode: 0o600 });
const corsOrigin = configuredCorsOrigin();
const linxSampleLogging = linxDiagnosticEnabled('LINX_UPLOAD_SAMPLE_LOG');
const linxDiagnostics = linxDiagnosticEnabled('LINX_UPLOAD_DIAGNOSTICS');

const demoPatient = JSON.parse(readFileSync(new URL('../../apps/web/src/data/demoPatient.json', import.meta.url), 'utf8'));
const pool = createPool();
let nightscout;
let forecast;
let linxUrl;

const makeToken = (account) => {
  const payload = Buffer.from(JSON.stringify({ id: account.id, role: account.role, exp: Date.now() + 7 * 86400000 })).toString('base64url');
  return `${payload}.${createHmac('sha256', secret).update(payload).digest('base64url')}`;
};

async function authenticate(req) {
  const [payload, signature] = (req.headers.authorization || '').replace(/^Bearer /, '').split('.');
  if (!payload || !signature) return null;
  const expected = createHmac('sha256', secret).update(payload).digest('base64url');
  if (signature.length !== expected.length || !timingSafeEqual(Buffer.from(signature), Buffer.from(expected))) return null;
  try {
    const claims = JSON.parse(Buffer.from(payload, 'base64url').toString());
    if (claims.exp <= Date.now()) return null;
    const row = await accountById(pool, claims.id);
    return row && row.role === claims.role ? { id: row.id, role: row.role } : null;
  } catch {
    return null;
  }
}

const reply = (res, status, payload) => {
  res.writeHead(status, {
    'Content-Type': 'application/json',
    'Access-Control-Allow-Origin': corsOrigin,
    'Access-Control-Allow-Headers': 'Content-Type, Authorization',
    'Access-Control-Allow-Methods': 'GET, POST, PATCH, PUT, DELETE, OPTIONS',
  });
  res.end(JSON.stringify(payload));
};

const readBody = async (req, limit = 5 * 1024 * 1024) => {
  const rejectSize = (size) => {
    const error = new ApiError(413, 'Request too large');
    error.linxDiagnostic = `bytes:${size}, max-bytes:${limit}`;
    throw error;
  };
  const declaredSize = Number(req.headers['content-length']);
  if (declaredSize > limit) rejectSize(declaredSize);
  const chunks = [];
  let size = 0;
  for await (const chunk of req.iterator({ destroyOnReturn: false })) {
    size += chunk.length;
    if (size > limit) rejectSize(size);
    chunks.push(chunk);
  }
  try { return JSON.parse(size ? Buffer.concat(chunks).toString('utf8') : '{}'); }
  catch { throw new ApiError(400, 'Invalid JSON request body'); }
};

const contactJson = (row) => ({
  id: row.id, contactName: row.contact_name, relationship: row.relationship,
  phoneNumber: row.phone_number, isPrimary: row.is_primary,
});

const server = createServer(async (req, res) => {
  if (req.method === 'OPTIONS') return reply(res, 204, {});
  let linxRoute;
  try {
    const path = new URL(req.url, 'http://localhost').pathname;
    if (req.method === 'GET' && path === '/api/health') return reply(res, 200, { status: 'ok', database: 'postgresql' });
    if (req.method === 'GET' && path === '/api/ready') {
      try {
        await assertDatabaseReady(pool);
        return reply(res, 200, { status: 'ready', database: 'postgresql' });
      } catch {
        return reply(res, 503, { status: 'not ready', database: 'unavailable' });
      }
    }
    if (req.method === 'GET' && path === '/api/doctors') return reply(res, 200, await doctorDirectory(pool));

    linxRoute = linxUrl && linxUploadRoute(req.method, path);
    if (linxRoute === 'status') {
      return reply(res, 200, { status: 'ok', apiEnabled: true, careportalEnabled: false, settings: { units: 'mg/dl' } });
    }
    if (linxRoute === 'check') {
      await checkLinxCredential(pool, req.headers['api-secret']);
      return reply(res, 200, { status: 200, message: 'OK' });
    }
    if (linxRoute === 'upload') {
      const credential = req.headers['api-secret'];
      // Check authorization before buffering a full history batch. The write rechecks it under lock.
      await checkLinxCredential(pool, credential);
      const payload = await readBody(req, linxUploadMaxBytes);
      if (linxSampleLogging) {
        console.log(`LinX upload sample ${JSON.stringify(linxUploadSample(payload))}`);
      }
      const result = await acceptLinxUpload(pool, credential, payload);
      if (linxSampleLogging) {
        const diagnostic = { receivedAt: new Date().toISOString(), sample: linxUploadSample(payload), result };
        try {
          writeFileSync(join(tmpdir(), 'glucotwin-linx-upload.json'), JSON.stringify(diagnostic, null, 2), { mode: 0o600 });
        } catch (error) { console.error('Cannot save local LinX diagnostic:', error.code); }
      }
      if (linxDiagnostics) {
        res.setHeader('X-LinX-Diagnostic', Object.entries(result).map(([key, count]) => `${key}:${count}`).join(', '));
      }
      return reply(res, 200, []);
    }

    if (req.method === 'POST' && path === '/api/auth/bridge') {
      const { account } = await readBody(req);
      if (!account || !['patient', 'doctor'].includes(account.role) || !account.id || !account.email || typeof account.password !== 'string') throw new ApiError(400, 'Invalid account');
      if (!/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(String(account.email))) throw new ApiError(400, 'Enter a valid email address');
      const byEmail = await accountByEmail(pool, account.email);
      const byId = await accountById(pool, account.id);
      if (!byEmail && byId) throw new ApiError(409, 'Account ID is already registered to another identity');
      if (!byEmail && account.password.length < 8) throw new ApiError(400, 'Password must be at least 8 characters');
      if (!byEmail && account.role === 'doctor') validateDoctorRegistration(account);
      if (byEmail && (byEmail.id !== account.id || byEmail.role !== account.role)) throw new ApiError(409, 'An account with this email already exists');
      if (byEmail && !validPassword(account.password, byEmail.password_hash)) throw new ApiError(401, 'Account mismatch');
      let initialAssignment = null;
      if (!byEmail) {
        try { await withTransaction(pool, async (db) => {
          if (account.role === 'patient' && account.patientProfile?.selectedDoctorId) {
            const doctor = await accountById(db, account.patientProfile.selectedDoctorId);
            if (!doctor || doctor.role !== 'doctor') throw new ApiError(400, 'Choose an available doctor');
          }
          await db.query('INSERT INTO users(id,role,email,password_hash) VALUES($1,$2,$3,$4)', [account.id, account.role, account.email.toLowerCase(), passwordHash(account.password)]);
          await updateProfile(db, account.id, account.role, account.patientProfile || account.doctorProfile);
          await audit(db, account.id, 'account.created', 'user', account.id, { role: account.role });
          if (account.role === 'patient' && account.patientProfile?.selectedDoctorId) {
            initialAssignment = await requestDoctorInTransaction(db, account.id, account.patientProfile.selectedDoctorId);
          }
        }); } catch (error) {
          if (error.code === '23505') throw new ApiError(409, 'An account with this email already exists');
          throw error;
        }
      } else await withTransaction(pool, async (db) => {
        const profile = account.patientProfile || account.doctorProfile || {};
        if (byEmail.role === 'patient' && profile.selectedDoctorId && profile.selectedDoctorId !== byEmail.selected_doctor_id) {
          throw new ApiError(400, 'Use the doctor request action to change doctors');
        }
        await updateProfile(db, byEmail.id, byEmail.role, account.patientProfile || account.doctorProfile);
        await audit(db, byEmail.id, 'profile.updated', `${byEmail.role}_profile`, byEmail.id);
      });
      const stored = await accountById(pool, account.id);
      return reply(res, 200, { token: makeToken(stored), account: publicAccount(stored), assignment: initialAssignment });
    }

    if (req.method === 'POST' && path === '/api/auth/login') {
      const input = await readBody(req);
      const role = input.role === 'doctor' ? 'doctor' : 'patient';
      const account = await accountByEmail(pool, input.email || '', role);
      if (!account || !validPassword(String(input.password || ''), account.password_hash)) throw new ApiError(401, 'Incorrect email or password');
      return reply(res, 200, { token: makeToken(account), account: publicAccount(account) });
    }

    const user = await authenticate(req);
    if (!user) throw new ApiError(401, 'Sign in required');
    if (req.method === 'GET' && path === '/api/meal-preview/status')
      return reply(res, 200, { configured: Boolean(modelConfig()) });
    if (req.method === 'POST' && ['/api/meal-preview/estimate', '/api/meal-preview/forecast'].includes(path)) {
      if (!modelConfig()) throw new ApiError(503, 'Meal model offline. Use the label calculator or enter carbs manually.');
      return reply(res, 200, await mealPreview(pool, user, path.split('/').pop(), await readBody(req)));
    }


    if (req.method === 'PUT' && path === '/api/profile') {
      const input = await readBody(req);
      const current = await accountById(pool, user.id);
      const profile = input.profile || {};
      if (user.role === 'patient' && profile.selectedDoctorId && profile.selectedDoctorId !== current.selected_doctor_id) {
        throw new ApiError(400, 'Use the doctor request action to change doctors');
      }
      await withTransaction(pool, async (db) => {
        await updateProfile(db, user.id, user.role, profile);
        await audit(db, user.id, 'profile.updated', `${user.role}_profile`, user.id);
      });
      return reply(res, 200, { account: publicAccount(await accountById(pool, user.id)) });
    }

    if (req.method === 'GET' && path === '/api/snapshot') {
      const result = await snapshot(pool, user);
      if (forecast && user.role === 'patient') result.glucoseForecastEnabled = true;
      if (user.role === 'patient' && user.id === nightscout?.patientId) {
        result.nightscout = nightscout.sync.status;
      }
      if (linxUrl && user.role === 'patient') {
        result.linxUpload = { enabled: true, connection: await linxConnection(pool, user.id) };
      }
      result.demo = user.role === 'patient' && user.id === demoPatient.patientId
        ? { synthetic: true, summary: demoPatient.summary, cgm: demoPatient.cgm, forecast: demoPatient.forecast, forecastSnapshots: demoPatient.forecastSnapshots }
        : null;
      return reply(res, 200, result);
    }

    if (path === '/api/cgm/linx' && linxUrl) {
      if (user.role !== 'patient') throw new ApiError(403, 'Patient access required');
      if (req.method === 'POST') {
        const apiSecret = await createLinxConnection(pool, user.id);
        res.setHeader('Cache-Control', 'no-store');
        return reply(res, 201, { uploadUrl: linxUrl, apiSecret });
      }
      if (req.method === 'DELETE') {
        await disconnectLinx(pool, user.id);
        return reply(res, 200, { ok: true });
      }
    }

    if (req.method === 'POST' && path === '/api/prediction/glucose') {
      if (user.role !== 'patient') throw new ApiError(403, 'Patient access required');
      return reply(res, 200, { forecast: await runForecast(pool, forecast, user.id) });
    }

    if (req.method === 'POST' && path === '/api/assignment') {
      if (user.role !== 'doctor') throw new ApiError(403, 'Doctor access required');
      const input = await readBody(req);
      return reply(res, 200, { assignment: await respondAssignment(pool, user.id, input.patientId, input.status) });
    }
    if (req.method === 'POST' && path === '/api/patient/doctor-request') {
      if (user.role !== 'patient') throw new ApiError(403, 'Patient access required');
      const input = await readBody(req);
      return reply(res, 200, { assignment: await requestDoctor(pool, user.id, input.doctorId) });
    }
    if (req.method === 'POST' && path === '/api/rating') {
      if (user.role !== 'patient') throw new ApiError(403, 'Patient access required');
      const input = await readBody(req);
      return reply(res, 200, { ratings: await rateDoctor(pool, user.id, input.doctorId, input.score) });
    }

    const recordMatch = path.match(/^\/api\/(food|bolus|glucose)$/);
    if (req.method === 'POST' && recordMatch) return reply(res, 200, await addPatientRecord(pool, recordMatch[1], await readBody(req), user));
    const mealMatch = path.match(/^\/api\/food\/([^/]+)$/);
    if (req.method === 'PATCH' && mealMatch) return reply(res, 200, await updateMeal(pool, decodeURIComponent(mealMatch[1]), await readBody(req), user));
    if (req.method === 'POST' && path === '/api/messages') return reply(res, 200, await addMessage(pool, await readBody(req), user));

    if (path === '/api/emergency-contacts') {
      if (user.role !== 'patient') throw new ApiError(403, 'Patient access required');
      if (req.method === 'GET') return reply(res, 200, { contacts: await emergencyContacts(pool, user.id) });
      if (req.method === 'POST') return reply(res, 201, { contact: contactJson(await createEmergencyContact(pool, user.id, await readBody(req))) });
    }
    const contactMatch = path.match(/^\/api\/emergency-contacts\/([^/]+)$/);
    if (contactMatch) {
      if (user.role !== 'patient') throw new ApiError(403, 'Patient access required');
      const id = decodeURIComponent(contactMatch[1]);
      if (req.method === 'PUT') return reply(res, 200, { contact: contactJson(await updateEmergencyContact(pool, user.id, id, await readBody(req))) });
      if (req.method === 'DELETE') return reply(res, 200, await deleteEmergencyContact(pool, user.id, id));
    }
    return reply(res, 404, { error: 'Not found' });
  } catch (error) {
    const status = error.status || (error.code === '23505' ? 409 : error.code?.startsWith?.('23') ? 400 : 500);
    if (linxRoute === 'upload' && error instanceof ApiError && linxDiagnostics) {
      res.setHeader('X-LinX-Diagnostic', error.linxDiagnostic ??
        (error.message === 'Invalid JSON request body' ? 'invalid-json' : 'request-rejected'));
    }
    if (status === 500) console.error('API request failed:', error.message);
    return reply(res, status, { error: status === 500 ? 'Internal server error' : error.message });
  }
});

try {
  await assertDatabaseReady(pool);
  linxUrl = linxUploadUrl();
  forecast = forecastConfig();
  const config = nightscoutConfig();
  if (config) {
    nightscout = {
      patientId: config.patientId,
      sync: startNightscoutSync(config, (patientId, readings) => importNightscoutReadings(pool, patientId, readings)),
    };
  }
  const { port, host } = serverBinding();
  server.listen(port, host, () => console.log(`GlucoTwin API listening on ${host}:${port}`));
} catch (error) {
  console.error(`Cannot start GlucoTwin API: ${error.message}`);
  await pool.end();
  process.exitCode = 1;
}

const shutdown = () => {
  const stopSync = nightscout?.sync.stop();
  server.close(async () => { await stopSync; await pool.end(); process.exit(0); });
};
process.on('SIGTERM', shutdown);
process.on('SIGINT', shutdown);
