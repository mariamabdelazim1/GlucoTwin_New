import assert from 'node:assert/strict';
import { randomBytes, randomUUID } from 'node:crypto';

const { createPool, withTransaction } = await import('/opt/glucotwin/source/services/api/db.mjs');
const pool = createPool();
const id = `cloud-smoke-${randomUUID()}`;
const email = `${id}@example.test`;
const password = randomBytes(24).toString('base64url');
const api = process.env.PUBLIC_API_URL || 'http://127.0.0.1:8787';
const linx = process.env.PUBLIC_LINX_URL || 'http://127.0.0.1:8788';

async function request(origin, path, { method = 'GET', token, secret, body } = {}) {
  const response = await fetch(`${origin}${path}`, {
    method,
    headers: {
      ...(body !== undefined ? { 'Content-Type': 'application/json' } : {}),
      ...(token ? { Authorization: `Bearer ${token}` } : {}),
      ...(secret ? { 'api-secret': secret } : {}),
    },
    ...(body !== undefined ? { body: JSON.stringify(body) } : {}),
    signal: AbortSignal.timeout(15_000),
    redirect: 'error',
  });
  const text = await response.text();
  let parsed;
  try { parsed = text ? JSON.parse(text) : null; } catch { parsed = null; }
  return { status: response.status, body: parsed };
}

try {
  assert.equal((await request(api, '/api/health')).status, 200);
  assert.equal((await request(linx, '/api/v1/status.json')).status, 200);
  assert.equal((await request(linx, '/api/v1/entries', { method: 'POST', body: [] })).status, 401);
  assert.equal((await request(linx, '/api/auth/login', { method: 'POST', body: {} })).status, 404);
  const registration = await request(api, '/api/auth/bridge', {
    method: 'POST', body: { account: { id, email, password, role: 'patient',
      patientProfile: { fullName: 'Temporary deployment verification account' } } },
  });
  assert.equal(registration.status, 200);
  const login = await request(api, '/api/auth/login', { method: 'POST', body: { email, password, role: 'patient' } });
  assert.equal(login.status, 200);
  const token = login.body.token;
  assert.equal(typeof token, 'string');
  const connection = await request(api, '/api/cgm/linx', { method: 'POST', token, body: {} });
  assert.equal(connection.status, 201);
  assert.equal(new URL(connection.body.uploadUrl).protocol, 'https:');
  const date = Date.now() - 1_000;
  const upload = { type: 'sgv', sgv: 123, date, dateString: new Date(date).toISOString(), units: 'mg/dl' };
  const secret = connection.body.apiSecret;
  assert.equal((await request(linx, '/api/v1/experiments/test', { secret })).status, 200);
  for (let attempt = 0; attempt < 2; attempt++) {
    assert.equal((await request(linx, '/api/v1/entries', { method: 'POST', secret, body: [upload] })).status, 200);
  }
  const { rows } = await pool.query('SELECT glucose_mg_dl, measured_at FROM glucose_readings WHERE patient_id=$1', [id]);
  assert.equal(rows.length, 1, 'A repeated upload must not create duplicate readings.');
  assert.equal(Number(rows[0].glucose_mg_dl), 123);
  assert.equal(rows[0].measured_at.getTime(), date);
  const snapshot = await request(api, '/api/snapshot', { token });
  assert.equal(snapshot.status, 200);
  assert.equal(snapshot.body.linxUpload.uploadUrl, connection.body.uploadUrl);
  assert.ok(snapshot.body.linxUpload.connection.lastUploadAt);
  assert.equal((await request(api, '/api/cgm/linx', { method: 'DELETE', token })).status, 200);
  assert.equal((await request(linx, '/api/v1/entries', { method: 'POST', secret, body: [upload] })).status, 401);
  console.log('PASS: health, upload authentication, temporary patient login, patient-owned credential, glucose storage, retry deduplication, snapshot, and credential revocation.');
} finally {
  try {
    await withTransaction(pool, async (db) => {
      await db.query('DELETE FROM linx_upload_connections WHERE patient_id=$1', [id]);
      await db.query('DELETE FROM glucose_readings WHERE patient_id=$1', [id]);
      await db.query('DELETE FROM audit_events WHERE actor_user_id=$1 OR entity_id=$1', [id]);
      await db.query('DELETE FROM patient_profiles WHERE user_id=$1', [id]);
      await db.query('DELETE FROM users WHERE id=$1', [id]);
    });
    console.log('Removed the temporary verification account and its records.');
  } finally {
    await pool.end();
  }
}
