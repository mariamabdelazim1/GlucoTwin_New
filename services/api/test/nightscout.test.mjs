import assert from 'node:assert/strict';
import { test } from 'node:test';
import { nightscoutConfig, readNightscout } from '../nightscout.mjs';

const env = {
  NIGHTSCOUT_URL: 'https://nightscout.example/pilot/',
  NIGHTSCOUT_READ_TOKEN: 'test-read-token',
  NIGHTSCOUT_PATIENT_ID: 'pilot-patient',
};
const config = nightscoutConfig(env);
const now = Date.parse('2026-11-21T11:00:00Z');
const sampleTime = now - 60_000;
const json = (value) => async () => Response.json(value);

test('Nightscout is opt-in and requires a complete HTTPS configuration', () => {
  assert.equal(nightscoutConfig({}), null);
  assert.throws(() => nightscoutConfig({ NIGHTSCOUT_PATIENT_ID: 'pilot-patient' }), /together/);
  for (const url of ['http://nightscout.example', 'https://nightscout.example/?token=secret', 'https://user@nightscout.example']) {
    assert.throws(() => nightscoutConfig({ ...env, NIGHTSCOUT_URL: url }), /HTTPS/);
  }
});

test('Nightscout reads a bounded SGV window and keeps credentials in the header', async () => {
  const readings = await readNightscout(config, {
    now,
    fetchEntries: async (url, options) => {
      assert.equal(url.pathname, '/pilot/api/v1/entries/sgv.json');
      assert.equal(url.searchParams.get('find[date][$gte]'), String(now - 87_000_000));
      assert.equal(url.searchParams.get('find[date][$lte]'), String(now));
      assert.equal(url.searchParams.get('count'), '1500');
      assert.equal(url.href.includes(config.token), false);
      assert.equal(options.headers['api-secret'], config.token);
      assert.equal(options.redirect, 'error');
      return Response.json([
        { type: 'sgv', date: sampleTime, sgv: 120, _id: 'entry-1' },
        { type: 'sgv', dateString: '2026-11-21T12:59:00+02:00', sgv: 120, _id: 'duplicate' },
        { type: 'sgv', date: now + 1, sgv: 140 },
        { type: 'sgv', date: now - 87_000_001, sgv: 150 },
        { type: 'sgv', date: now - 120_000, sgv: 9 },
        { type: 'sgv', date: now - 180_000, sgv: 125, isValid: false },
        { type: 'mbg', date: now - 240_000, sgv: 122 },
      ]);
    },
  });
  assert.equal(readings.length, 1);
  const [reading] = readings;
  assert.match(reading.id, /^nightscout_[a-f0-9]+$/);
  assert.equal(reading.recorded_at, '2026-11-21T10:59:00.000Z');
  assert.equal(reading.value, 120);
  assert.deepEqual(reading.provenance, { sourceRecordId: 'entry-1' });
  const fallback = [{ dateString: '2026-11-21T12:59:00+02:00', sgv: 120, _id: 'new-id' }];
  assert.equal((await readNightscout(config, { now, fetchEntries: json(fallback) }))[0].id, reading.id);
  assert.notEqual((await readNightscout({ ...config, patientId: 'someone-else' }, { now, fetchEntries: json(fallback) }))[0].id, reading.id);
});

test('Nightscout distinguishes a quiet feed from HTTP and malformed data failures', async () => {
  assert.deepEqual(await readNightscout(config, { now, fetchEntries: json([]) }), []);
  await assert.rejects(readNightscout(config, {
    now, fetchEntries: async () => new Response('Access denied', { status: 403 }),
  }), /HTTP 403/);
  await assert.rejects(readNightscout(config, { now, fetchEntries: json({ entries: [] }) }), /Unexpected/);
  await assert.rejects(readNightscout(config, {
    now, fetchEntries: json([{ dateString: '2026-11-21T10:59:00', sgv: 135 }]),
  }), /no usable/);
});
