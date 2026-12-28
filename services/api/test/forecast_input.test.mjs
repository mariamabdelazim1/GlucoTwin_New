import assert from 'node:assert/strict';
import { test } from 'node:test';
import { buildForecastInput, historyDurationMs, intervalMs } from '../forecast_input.mjs';

const origin = Date.parse('2026-11-21T10:03:00Z');
const start = origin - historyDurationMs;
const at = (time) => new Date(time).toISOString();

function events() {
  return {
    glucose: Array.from({ length: 289 }, (_, index) => ({ at: at(start + index * intervalMs), value: 130 + index / 10 })),
    basal: [
      { start: at(start), end: at(start + intervalMs / 2), rate: 0.5 },
      { start: at(start + intervalMs / 2), end: null, rate: 1.5 },
    ],
    doses: [{ at: at(start + 120_000), units: 2, carbs: 75 }, { at: at(origin), units: 1 }],
    meals: [{ at: at(start + 180_000), announced: 50, consumed: 40 }, { at: at(origin), announced: null, consumed: 5 }],
  };
}

test('forecast input aligns CGM, actual boluses, meal consumption, and weighed basal rates', () => {
  const { history, consumed, future, glucoseTimes } = buildForecastInput(events(), origin + 1000);
  assert.equal(history.length, 289);
  assert.deepEqual(history[0], [130, 1, 2, 50]);
  assert.deepEqual(history[1], [130.1, 1.5, 0, 0]);
  assert.deepEqual(history.at(-1), [158.8, 1.5, 1, 5]);
  assert.equal(glucoseTimes.at(-1), at(origin));
  assert.equal(consumed[0], 40);
  assert.equal(future.length, 24);
  assert.deepEqual(future[0], [1.5, 1, 5]);
  assert.deepEqual(future[1], [1.5, 0, 0]);
});

test('forecast input refuses missing CGM, uncovered basal and events newer than CGM', () => {
  assert.throws(() => buildForecastInput(events(), origin + intervalMs + 1), /last five minutes/);
  const gap = events();
  gap.glucose.splice(80, 1);
  assert.throws(() => buildForecastInput(gap, origin), /complete 24-hour CGM/);
  const basalGap = events();
  basalGap.basal.shift();
  assert.throws(() => buildForecastInput(basalGap, origin), /Confirmed basal delivery/);
  const newer = events();
  newer.doses.push({ at: at(origin + 60_000), units: 1 });
  assert.throws(() => buildForecastInput(newer, origin + 60_000), /after the latest medical log/);
});

test('personalization gets only the contiguous confirmed suffix ending at the current origin', async () => {
  const { buildPersonalizedForecastInput } = await import('../forecast_input.mjs');
  const input = events();
  const older = Array.from({ length: 288 }, (_, index) => ({
    at: at(start - (288-index)*intervalMs), value: 120
  }));
  input.glucose.unshift(...older);
  input.basal.unshift({ start: older[0].at, end: at(start), rate: 1 });
  const extended = buildPersonalizedForecastInput(input, origin);
  assert.equal(extended.personalizationHistory.length, 577);
  assert.deepEqual(extended.personalizationHistory.slice(-289).map(row => row.slice(0,4)), extended.history);
  assert.deepEqual(extended.personalizationHistory.slice(-289).map(row => row[4]), extended.consumed);
  assert.deepEqual(extended.future, buildForecastInput(input, origin).future);
  input.glucose.splice(285, 1);
  assert.equal(buildPersonalizedForecastInput(input, origin).personalizationHistory.length, 291);
  input.glucose.splice(287, 1);
  assert.throws(() => buildPersonalizedForecastInput(input, origin), /complete 24-hour CGM/);
});
