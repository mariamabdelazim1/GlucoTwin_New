import { ApiError } from './lib.mjs';

export const intervalMinutes = 5;
export const horizonSteps = 24;
export const intervalMs = intervalMinutes * 60_000;
const historySteps = 288;
export const historyDurationMs = historySteps * intervalMs;
export const personalizationDurationMs = 51 * historyDurationMs;

const unavailable = (message) => new ApiError(422, message);
const millis = (value) => new Date(value).getTime();

function number(value, label) {
  if (value == null || !Number.isFinite(Number(value)) || Number(value) < 0) {
    throw unavailable(`The recorded ${label} is invalid for forecasting.`);
  }
  return Number(value);
}

export function buildForecastInput({ glucose, meals, doses, basal }, now, steps = historySteps) {
  const origin = millis(glucose.at(-1)?.at);
  if (!Number.isFinite(origin) || origin > now || now - origin > intervalMs) {
    throw unavailable('A CGM reading from the last five minutes is required.');
  }
  const start = origin - steps * intervalMs;
  const history = Array.from({ length: steps + 1 }, () => [0, 0, 0, 0]);
  const consumed = Array(steps + 1).fill(0);
  const glucoseTimes = Array(steps + 1);
  for (const reading of glucose) {
    const at = millis(reading.at);
    const bin = Math.ceil((at - start) / intervalMs);
    if (bin < 0 || bin > steps) continue;
    const value = number(reading.value, 'CGM reading');
    if (!value) throw unavailable('The recorded CGM reading is invalid for forecasting.');
    history[bin][0] = value;
    glucoseTimes[bin] = reading.at;
  }
  if (history.some(([cgm]) => cgm === 0)) {
    throw unavailable('A complete 24-hour CGM history with a reading in every five-minute window is required.');
  }

  let segmentIndex = 0;
  let lastRate;
  for (let bin = 0; bin < steps; bin++) {
    let cursor = start + bin * intervalMs;
    const end = cursor + intervalMs;
    let total = 0;
    while (cursor < end) {
      while (basal[segmentIndex]?.end != null && millis(basal[segmentIndex].end) <= cursor) segmentIndex++;
      const segment = basal[segmentIndex];
      if (!segment || millis(segment.start) > cursor) {
        throw unavailable('Confirmed basal delivery must cover the full 24-hour forecast history.');
      }
      const stop = segment.end == null ? end : Math.min(end, millis(segment.end));
      lastRate = number(segment.rate, 'basal rate');
      total += lastRate * (stop - cursor) / intervalMs;
      cursor = stop;
    }
    history[bin][1] = total;
  }
  const activeBasal = basal.find((segment) => millis(segment.start) <= origin &&
    (segment.end == null || millis(segment.end) > origin));
  if (activeBasal) lastRate = number(activeBasal.rate, 'basal rate');
  history[steps][1] = lastRate;

  for (const dose of doses) {
    const at = millis(dose.at);
    if (at > origin) throw unavailable('Wait for a CGM reading after the latest medical log.');
    const bin = Math.floor((at - start) / intervalMs);
    if (bin >= 0) history[bin][2] += number(dose.units, 'bolus dose');
  }
  for (const meal of meals) {
    const at = millis(meal.at);
    if (at > origin) throw unavailable('Wait for a CGM reading after the latest medical log.');
    const bin = Math.floor((at - start) / intervalMs);
    if (bin >= 0) {
      const grams = number(meal.consumed, 'consumed carbohydrates');
      history[bin][3] += number(meal.announced ?? grams, 'announced carbohydrates');
      consumed[bin] += grams;
    }
  }
  const future = Array.from({ length: horizonSteps }, () => [lastRate, 0, 0]);
  future[0][1] = history[steps][2];
  future[0][2] = consumed[steps];
  return { origin, history, consumed, future, glucoseTimes };
}


// Older gaps disable only the affected personalization history. The original
// complete 24-hour input is still mandatory and validated first.
export function buildPersonalizedForecastInput(events, now) {
  const base = buildForecastInput(events, now);
  const maxSteps = personalizationDurationMs / intervalMs;
  const bins = new Set(events.glucose.map(reading => Math.ceil((millis(reading.at)-base.origin) / intervalMs)));
  let steps = historySteps;
  while (steps < maxSteps && bins.has(-steps-1)) steps++;
  // Limit the suffix to continuous confirmed basal coverage.
  let basalStart = base.origin - historyDurationMs;
  for (const segment of [...events.basal].reverse()) {
    const end = segment.end == null ? base.origin : millis(segment.end);
    if (end < basalStart) break;
    basalStart = Math.min(basalStart, millis(segment.start));
  }
  steps = Math.min(steps, Math.floor((base.origin-basalStart)/intervalMs));
  if (steps <= historySteps) return base;
  let extended;
  try {
    extended = buildForecastInput(events, now, steps);
  } catch (error) {
    if (!(error instanceof ApiError)) throw error;
    // Missing/invalid older logs do not remove an eligible current forecast.
    return base;
  }
  const personalizationHistory = extended.history.map((row, index) => [...row, extended.consumed[index]]);
  return { ...base, personalizationHistory };
}
