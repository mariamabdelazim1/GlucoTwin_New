import { test } from 'node:test';
import assert from 'node:assert/strict';
import { sensorReadings, sensorChartPoints, withSensorReading } from './sensorReadings.ts';

const reading = (id, recordedAt, value, extra = {}) => ({
  id, patientSlug: 'p1', recordedAt, value, time: 'unused', source: 'cgm', ...extra,
});

test('sensor readings use real timestamps and isolate the patient from manual and invalid records', () => {
  const entries = [
    reading('earlier', '2026-12-31T23:58:00Z', 140),
    reading('latest', '2027-01-01T02:03:00+02:00', 151, { uploadSource: 'linx' }),
    reading('manual', '2027-01-01T00:05:00Z', 299, { source: 'manual' }),
    reading('foreign', '2027-01-01T00:06:00Z', 399, { patientSlug: 'p2' }),
    reading('bad-date', 'unknown', 180),
    reading('bad-value', '2027-01-01T00:07:00Z', NaN),
    reading('missing-value', '2027-01-01T00:08:00Z', 0),
  ];
  const result = sensorReadings(entries, 'p1');
  assert.deepEqual(result.map(item => item.id), ['latest', 'earlier']);
  assert.equal(result[0].provider, 'LinX');
  assert.equal(entries[0].id, 'earlier', 'The cached records must not be sorted in place.');
});

test('older Nightscout responses remain supported and duplicate timestamps are shown once', () => {
  const result = sensorReadings([
    reading('a', '2027-01-01T00:00:00Z', 120, { source: undefined, sourceProvider: 'nightscout' }),
    reading('b', '2027-01-01T00:00:00Z', 120, { source: undefined, sourceProvider: 'nightscout' }),
  ], 'p1');
  assert.equal(result.length, 1);
  assert.equal(result[0].provider, 'Nightscout');
});

test('patient lists receive the same measured value without overwriting profile or demo statistics', () => {
  const patient = { slug: 'p1', name: 'Patient', usesCgm: false, currentGlucose: 0, averageGlucose: 0 };
  const result = withSensorReading(patient, [reading('r1', '2027-01-01T00:00:00Z', 167)]);
  assert.equal(result.sensorReading.value, 167);
  assert.equal(result.name, 'Patient');
  assert.equal(result.averageGlucose, 0);
  assert.equal(patient.sensorReading, undefined);
});

test('sensor chart retains real sampling times, breaks long gaps, and excludes old or future values', () => {
  const now = Date.parse('2027-01-01T04:00:00Z');
  const readings = sensorReadings([
    reading('old', '2026-12-31T23:00:00Z', 100),
    reading('one', '2027-01-01T03:00:00Z', 120),
    reading('two', '2027-01-01T03:05:00Z', 125),
    reading('three', '2027-01-01T03:30:00Z', 135),
    reading('future', '2027-01-01T04:05:00Z', 150),
  ], 'p1');
  const points = sensorChartPoints(readings, now);
  assert.deepEqual(points.map(point => point.glucose), [120, 125, null, 135]);
  assert.equal(points[0].timestamp, Date.parse('2027-01-01T03:00:00Z'));
});
