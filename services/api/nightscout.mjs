import { contentHash, timestamp } from './lib.mjs';

export const nightscoutIdPrefix = 'nightscout_';
const historyMs = (24 * 60 + 10) * 60_000;
const maxEntries = 1500;
const pollIntervalMs = 60_000;

export function normalizeNightscoutEntries(entries, patientId, now, provenance = {}, { since = now - historyMs } = {}) {
  const readings = new Map();
  let invalidGlucose = 0;
  let invalidDate = 0;
  const glucoseRejections = { belowRange: 0, aboveRange: 0, invalidNumber: 0, zeroDate: 0 };
  const skipped = { status: 0, nonGlucose: 0, expired: 0, future: 0 };
  for (const entry of entries) {
    if (entry && (entry.isValid === false || (entry.type && entry.type !== 'sgv'))) {
      skipped.nonGlucose++;
      continue;
    }
    const value = entry?.sgv;
    // Acknowledge Nightscout sensor status codes without recording glucose.
    if (Number.isInteger(value) && value >= 0 && value <= 10) {
      skipped.status++;
      continue;
    }
    if (!Number.isFinite(value) || value < 20 || value > 600) {
      invalidGlucose++;
      if (!Number.isFinite(value)) glucoseRejections.invalidNumber++;
      else if (value < 20) glucoseRejections.belowRange++;
      else glucoseRejections.aboveRange++;
      if (entry?.date === 0) glucoseRejections.zeroDate++;
      continue;
    }
    let measuredAt = entry.date;
    if (measuredAt == null && typeof entry.dateString === 'string') {
      try { measuredAt = Date.parse(timestamp(entry.dateString)); }
      catch { measuredAt = NaN; }
    }
    if (!Number.isFinite(measuredAt) || !Number.isSafeInteger(Math.trunc(measuredAt))) {
      invalidDate++;
      continue;
    }
    // A seconds timestamp is unambiguous when only its millisecond conversion fits the import window.
    const converted = Math.round(measuredAt * 1000);
    measuredAt = measuredAt < since && converted >= since && converted <= now
      ? converted : Math.trunc(measuredAt);
    if (measuredAt < since) {
      skipped.expired++;
      continue;
    }
    if (measuredAt > now) {
      skipped.future++;
      continue;
    }
    if (readings.has(measuredAt)) continue;

    const sourceRecordId = entry.identifier ?? entry._id;
    readings.set(measuredAt, {
      id: `${nightscoutIdPrefix}${contentHash([patientId, measuredAt])}`,
      recorded_at: new Date(measuredAt).toISOString(),
      value,
      provenance: typeof sourceRecordId === 'string' && sourceRecordId.length <= 128
        ? { ...provenance, sourceRecordId } : provenance,
    });
  }
  return { readings: [...readings.values()], invalidGlucose, invalidDate, glucoseRejections, skipped };
}

export function nightscoutConfig(env = process.env) {
  const patientId = env.NIGHTSCOUT_PATIENT_ID?.trim();
  const site = env.NIGHTSCOUT_URL?.trim();
  const token = env.NIGHTSCOUT_READ_TOKEN?.trim();
  if (!patientId && !site && !token) return null;
  if (!patientId || !site || !token) {
    throw new Error('Set NIGHTSCOUT_PATIENT_ID, NIGHTSCOUT_URL, and NIGHTSCOUT_READ_TOKEN together');
  }
  let url;
  try { url = new URL(site); }
  catch { throw new Error('NIGHTSCOUT_URL must be a valid HTTPS site URL'); }
  if (url.protocol !== 'https:' || url.username || url.password || url.search || url.hash) {
    throw new Error('NIGHTSCOUT_URL must use HTTPS with no credentials, query, or fragment');
  }
  url.pathname = `${url.pathname.replace(/\/+$/, '')}/api/v1/entries/sgv.json`;
  return { patientId, url, token };
}

export async function readNightscout(config, { fetchEntries = fetch, now = Date.now(), signal } = {}) {
  const since = now - historyMs;
  const url = new URL(config.url);
  url.searchParams.set('count', String(maxEntries));
  url.searchParams.set('find[date][$gte]', String(since));
  url.searchParams.set('find[date][$lte]', String(now));
  const timeout = AbortSignal.timeout(10_000);
  signal = signal ? AbortSignal.any([signal, timeout]) : timeout;
  const response = await fetchEntries(url, {
    headers: { Accept: 'application/json', 'api-secret': config.token },
    redirect: 'error',
    signal,
  });
  if (!response.ok) {
    await response.body?.cancel();
    throw new Error(`Nightscout returned HTTP ${response.status}`);
  }
  const entries = await response.json();
  if (!Array.isArray(entries) || entries.length > maxEntries) {
    throw new Error('Unexpected Nightscout response');
  }

  const { readings, invalidGlucose, invalidDate } = normalizeNightscoutEntries(entries, config.patientId, now);
  if ((invalidGlucose || invalidDate) && !readings.length) throw new Error('Nightscout returned no usable glucose measurements');
  return readings;
}

export function startNightscoutSync(config, save) {
  const controller = new AbortController();
  const status = { state: 'waiting' };
  let timer;
  let pending;

  async function poll() {
    try {
      const readings = await readNightscout(config, { signal: controller.signal });
      if (controller.signal.aborted) return;
      await save(config.patientId, readings);
      status.state = 'ready';
    } catch {
      if (controller.signal.aborted) return;
      if (status.state !== 'error') console.error('Nightscout glucose sync failed. Check the configured feed, read token, and patient account.');
      status.state = 'error';
    } finally {
      if (!controller.signal.aborted) timer = setTimeout(run, pollIntervalMs);
    }
  }

  function run() { pending = poll(); }
  run();
  return {
    status,
    async stop() {
      controller.abort();
      clearTimeout(timer);
      await pending;
    },
  };
}
