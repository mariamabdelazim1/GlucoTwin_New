import { createHash, randomBytes } from 'node:crypto';
import { withTransaction } from './db.mjs';
import { ApiError } from './lib.mjs';
import { normalizeNightscoutEntries } from './nightscout.mjs';
import { linxDiagnosticEnabled } from './runtime_config.mjs';
import { audit, insertNightscoutReadings } from './store.mjs';

const sha1 = (secret) => createHash('sha1').update(secret).digest('hex');
const digest = (secret) => createHash('sha256').update(secret).digest('hex');
const subjectTokenPattern = /^linx[a-f0-9]{6}-[a-f0-9]{16}$/;
export const linxUploadMaxBytes = 16 * 1024 * 1024;
const linxUploadMaxEntries = 32_768;

export function linxUploadSample(payload, now = Date.now()) {
  const entries = Array.isArray(payload) ? payload : [payload];
  const index = entries.findIndex((entry) => Number.isFinite(entry?.sgv) && entry.sgv > 600);
  const entry = entries[Math.max(index, 0)];
  const { sgv, date, dateString, type, units, isValid } = entry ?? {};
  const timedReadings = entries.filter((entry) => entry?.type === 'sgv' && Number.isFinite(entry.sgv) &&
    Number.isSafeInteger(entry.date) && entry.date >= 1e12 && entry.date < 1e13);
  timedReadings.sort((left, right) => right.date - left.date);
  const newest = timedReadings
    .filter((entry, index) => index === 0 || entry.date !== timedReadings[index - 1].date)
    .slice(0, 2)
    .map(({ sgv, date }) => ({ sgv, minutesAgo: Math.round((now - date) / 60_000) }));
  return {
    shape: Array.isArray(payload) ? 'array' : typeof payload,
    entries: entries.length,
    sampleIndex: entry === undefined ? undefined : Math.max(index, 0),
    fields: Object.keys(entry ?? {}).slice(0, 24).map((key) => /^[A-Za-z_][A-Za-z0-9_]{0,31}$/.test(key) ? key : '[redacted]'),
    type: ['sgv', 'mbg', 'cal'].includes(type) ? type : typeof type,
    sgv: Number.isFinite(sgv) || (typeof sgv === 'string' && /^-?\d{1,12}(?:\.\d{1,8})?$/.test(sgv)) ? sgv : typeof sgv,
    units: ['mg/dl', 'mg/dL', 'mmol', 'mmol/l', 'mmol/L'].includes(units) ? units : typeof units,
    date: Number.isFinite(date) ? {
      sign: Math.sign(date), digits: String(Math.abs(Math.trunc(date))).length, fractional: !Number.isInteger(date),
    } : typeof date,
    dateString: typeof dateString,
    isValid: typeof isValid === 'boolean' ? isValid : undefined,
    above600: timedReadings.filter(({ sgv }) => sgv > 600).length,
    millisecondSgvCount: timedReadings.length,
    newest,
  };
}

export function linxUploadRoute(method, path) {
  if ((method === 'GET' || method === 'HEAD') &&
      (path === '/' || /^\/api\/v1\/status(?:\.json)?\/?$/.test(path))) return 'status';
  if (method === 'GET' && /^\/api\/v1\/experiments\/test(?:\.json)?$/.test(path)) return 'check';
  if (method === 'POST' && /^\/api\/v1\/entries(?:\/sgv)?(?:\.json)?$/.test(path)) return 'upload';
  return null;
}

export function linxUploadUrl(env = process.env) {
  const configured = env.LINX_UPLOAD_BASE_URL?.trim();
  if (!configured) return null;
  const url = new URL(configured);
  if (url.protocol !== 'https:' || url.pathname !== '/' || url.username || url.password || url.search || url.hash) {
    throw new Error('LINX_UPLOAD_BASE_URL must be an HTTPS origin serving the GlucoTwin API');
  }
  return url.origin;
}

function uploadCredential(header) {
  if (typeof header !== 'string') throw new ApiError(401, 'Invalid upload credential');
  // Nightscout v1 uploaders commonly send the SHA-1 of the site's API secret.
  if (/^[a-f0-9]{40}$/i.test(header)) return { digest: digest(header.toLowerCase()), mode: 'sha1' };
  if (subjectTokenPattern.test(header)) return { digest: digest(sha1(header)), mode: 'access-token' };
  if (/^[a-f0-9]{48}$/.test(header)) return { digest: digest(sha1(header)), mode: 'raw-secret' };
  throw new ApiError(401, 'Invalid upload credential');
}

export async function linxConnection(db, patientId) {
  const { rows } = await db.query(`SELECT created_at, last_upload_at FROM linx_upload_connections
    WHERE patient_id=$1`, [patientId]);
  const row = rows[0];
  return row ? { createdAt: row.created_at, lastUploadAt: row.last_upload_at } : null;
}

export async function createLinxConnection(pool, patientId) {
  const apiSecret = `linx${randomBytes(3).toString('hex')}-${randomBytes(8).toString('hex')}`;
  await withTransaction(pool, async (db) => {
    await db.query(`INSERT INTO linx_upload_connections (patient_id, credential_digest) VALUES ($1,$2)
      ON CONFLICT (patient_id) DO UPDATE SET credential_digest=EXCLUDED.credential_digest,
        created_at=now(), last_upload_at=NULL`, [patientId, digest(sha1(apiSecret))]);
    await audit(db, patientId, 'linx.credentials_generated', 'patient', patientId);
  });
  return apiSecret;
}

export async function disconnectLinx(pool, patientId) {
  return withTransaction(pool, async (db) => {
    const removed = await db.query('DELETE FROM linx_upload_connections WHERE patient_id=$1', [patientId]);
    if (removed.rowCount) await audit(db, patientId, 'linx.disconnected', 'patient', patientId);
  });
}

export async function checkLinxCredential(db, header) {
  const result = await db.query('SELECT 1 FROM linx_upload_connections WHERE credential_digest=$1', [uploadCredential(header).digest]);
  if (!result.rowCount) throw new ApiError(401, 'Invalid upload credential');
}

export async function acceptLinxUpload(pool, header, payload, now = Date.now()) {
  const credential = uploadCredential(header);
  const entries = Array.isArray(payload) ? payload : [payload];
  if (entries.length > linxUploadMaxEntries) {
    const error = new ApiError(413, 'Too many glucose entries');
    error.linxDiagnostic = `entries:${entries.length}, max-entries:${linxUploadMaxEntries}`;
    throw error;
  }
  return withTransaction(pool, async (db) => {
    // The lock orders uploads against credential replacement and disconnection.
    const { rows } = await db.query(`SELECT patient_id FROM linx_upload_connections
      WHERE credential_digest=$1 FOR UPDATE`, [credential.digest]);
    const patientId = rows[0]?.patient_id;
    if (!patientId) throw new ApiError(401, 'Invalid upload credential');
    const { readings, invalidGlucose, invalidDate, glucoseRejections, skipped } = normalizeNightscoutEntries(
      entries, patientId, now, { uploadSource: 'linx' }, { since: Date.UTC(2000, 0, 1) });
    // Acknowledge the observed single above-range packet without advancing the real-reading sync status.
    const entry = entries[0];
    const aboveRangePacket = entries.length === 1 && glucoseRejections.aboveRange === 1 &&
      entry.type === 'sgv' && Number.isFinite(entry.date) &&
      Number.isSafeInteger(Math.trunc(entry.date)) && entry.date > 0;
    // A single outlier should not cause the uploader to retry otherwise expired history.
    const expiredBatchWithOutlier = skipped.expired > 0 && skipped.future === 0 &&
      invalidDate === 0 && invalidGlucose === 1 && glucoseRejections.aboveRange === 1;
    if ((invalidGlucose || invalidDate) && !readings.length && !aboveRangePacket && !expiredBatchWithOutlier) {
      const error = new ApiError(400, 'No usable glucose entries');
      if (linxDiagnosticEnabled('LINX_UPLOAD_DIAGNOSTICS')) {
        const fieldTypes = ['type', 'sgv', 'date', 'dateString'].map((field) =>
          `${field}:${[...new Set(entries.map((entry) => typeof entry?.[field]))].join('/')}`);
        error.linxDiagnostic = [
          ...fieldTypes, `invalid-glucose:${invalidGlucose}`, `invalid-date:${invalidDate}`,
          ...Object.entries(glucoseRejections).map(([name, count]) => `${name}:${count}`),
        ].join(', ');
      }
      throw error;
    }
    const count = readings.length ? await insertNightscoutReadings(db, patientId, readings) : 0;
    if (readings.length) await db.query('UPDATE linx_upload_connections SET last_upload_at=now() WHERE patient_id=$1', [patientId]);
    if (count) await audit(db, null, 'linx.glucose_imported', 'patient', patientId, { count });
    return { auth: credential.mode, received: entries.length, stored: count,
      discardedAboveRange: glucoseRejections.aboveRange, ...skipped };
  });
}
