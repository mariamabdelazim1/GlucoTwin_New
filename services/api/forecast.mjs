import { withTransaction } from './db.mjs';
import { buildPersonalizedForecastInput, personalizationDurationMs, horizonSteps, intervalMinutes, intervalMs } from './forecast_input.mjs';
import { ApiError, contentHash } from './lib.mjs';
import { audit } from './store.mjs';

export function forecastConfig(env = process.env) {
  const site = env.PREDICTION_SERVICE_URL?.trim();
  const token = env.PREDICTION_SERVICE_TOKEN?.trim();
  if (!site && !token) return null;
  if (!site || !token) throw new Error('Set PREDICTION_SERVICE_URL and PREDICTION_SERVICE_TOKEN together');
  const url = new URL(site);
  const loopback = ['127.0.0.1', '[::1]'].includes(url.hostname);
  if (!(url.protocol === 'https:' || (url.protocol === 'http:' && loopback)) ||
      url.username || url.password || url.search || url.hash) {
    throw new Error('PREDICTION_SERVICE_URL requires HTTPS or loopback HTTP with no credentials or query');
  }
  url.pathname = `${url.pathname.replace(/\/+$/, '')}/internal/forecast`;
  return { url, token };
}

async function patientInput(pool, patientId) {
  return withTransaction(pool, async (db) => {
    await db.query('SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY');
    const now = Date.now();
    const current = new Date(now);
    const glucose = (await db.query(`SELECT measured_at AS at, glucose_mg_dl AS value FROM glucose_readings
      WHERE patient_id=$1 AND source='cgm' AND measured_at BETWEEN $2 AND $3 ORDER BY measured_at, id`,
    [patientId, new Date(now - personalizationDurationMs - 2 * intervalMs), current])).rows;
    const origin = glucose.at(-1)?.at;
    if (!origin || now - origin.getTime() > intervalMs) {
      throw new ApiError(422, 'A CGM reading from the last five minutes is required.');
    }
    const start = new Date(origin.getTime() - personalizationDurationMs);
    const doses = (await db.query(`SELECT administered_at AS at, administered_units AS units FROM insulin_doses
      WHERE patient_id=$1 AND administered_at BETWEEN $2 AND $3 ORDER BY administered_at, id`, [patientId, start, current])).rows;
    const meals = (await db.query(`SELECT actual_eating_at AS at, announced_carbs_g AS announced,
      consumed_carbs_g AS consumed FROM meals WHERE patient_id=$1 AND status='eaten'
      AND actual_eating_at BETWEEN $2 AND $3 ORDER BY actual_eating_at, id`, [patientId, start, current])).rows;
    const basal = (await db.query(`SELECT effective_from AS start, effective_to AS end, rate_u_per_hour AS rate
      FROM basal_schedule_entries WHERE patient_id=$1 AND schedule_kind='confirmed_delivery'
      AND effective_from <= $3 AND (effective_to IS NULL OR effective_to > $2) ORDER BY effective_from`, [patientId, start, origin])).rows;
    return buildPersonalizedForecastInput({ glucose, doses, meals, basal }, now);
  });
}

const checkpointVersions = {
  'gru-hovorka-final-v1': '0b27f4da9cf6f5f9f9e038708c4878ae6e04a6d9347085d6d860dbbefec1a8ac',
  'gru-hovorka-r6-seed123-v1': '2565a0fee59e6b4ded313dbbab63630fe7c47bf401b3e08744ef7476915138a9',
};

const serviceUnavailable = () => new ApiError(503, 'Glucose forecasting is temporarily unavailable.');

export async function runForecast(pool, config, patientId, fetchForecast = fetch) {
  if (!config) throw new ApiError(503, 'Glucose forecasting is not configured.');
  const { origin, history, consumed, future, glucoseTimes, personalizationHistory } = await patientInput(pool, patientId);
  const modelInput = { originAt: new Date(origin).toISOString(), history, consumed, future, ...(personalizationHistory ? { personalizationHistory } : {}) };
  let result;
  try {
    const response = await fetchForecast(config.url, {
      method: 'POST', headers: { 'Content-Type': 'application/json', Authorization: `Bearer ${config.token}` },
      body: JSON.stringify(modelInput), signal: AbortSignal.timeout(10_000), redirect: 'error',
    });
    if (!response.ok) {
      await response.body?.cancel();
      throw serviceUnavailable();
    }
    result = await response.json();
  } catch {
    throw serviceUnavailable();
  }
  const { modelVersion, checkpointVersion, values } = result ?? {};
  if (typeof modelVersion !== 'string' || !modelVersion || modelVersion.length > 100 ||
      typeof checkpointVersion !== 'string' || checkpointVersions[modelVersion] !== checkpointVersion ||
      !Array.isArray(values) || values.length !== horizonSteps || values.some((value) => !Number.isFinite(value) || value <= 0)) {
    throw serviceUnavailable();
  }

  const originAt = new Date(origin).toISOString();
  const points = values.map((value, index) => ({
    minutes: (index + 1) * intervalMinutes,
    predictedAt: new Date(origin + (index + 1) * intervalMs).toISOString(),
    glucoseMgDl: value,
  }));
  const input = { originAt, history, consumed, future, glucoseTimes,
    ...(personalizationHistory ? { personalizationHistorySha256: contentHash(personalizationHistory),
      personalizationHistoryRows: personalizationHistory.length } : {}) };
  const hash = contentHash(input);
  const id = `forecast_${contentHash([patientId, hash, modelVersion, checkpointVersion])}`;
  const assumptions = { basal: 'continue_latest_confirmed_rate', newMeals: 'none', newBoluses: 'none' };
  const warnings = ['Experimental glucose forecast. Fixed 70 kg model weight.'];
  if (result.fallbackReason === 'r6_numerical_failure') warnings.push('A0 fallback used after an R6 numerical failure.');
  if (result.personalization?.s3Fallback === true) warnings.push('R6 used the original aligned state replay after a filter failure.');
  const savedPoints = await withTransaction(pool, async (db) => {
    const inserted = await db.query(`INSERT INTO predictions
      (id, patient_id, requested_by_user_id, forecast_origin_at, generated_at, model_version, checkpoint_version,
       horizon_minutes, interval_minutes, input_snapshot, input_snapshot_sha256, future_input_assumptions, status, warnings)
      VALUES ($1,$2,$2,$3,now(),$4,$5,$6,$7,$8,$9,$10,'completed',$11) ON CONFLICT (id) DO NOTHING`,
    [id, patientId, originAt, modelVersion, checkpointVersion, intervalMinutes * horizonSteps, intervalMinutes,
      JSON.stringify(input), hash, JSON.stringify(assumptions), JSON.stringify(warnings)]);
    if (!inserted.rowCount) {
      const existing = await db.query(`SELECT point_index, predicted_at, glucose_mg_dl FROM prediction_points
        WHERE prediction_id=$1 ORDER BY point_index`, [id]);
      return existing.rows.map((point) => ({
        minutes: (point.point_index + 1) * intervalMinutes,
        predictedAt: point.predicted_at.toISOString(),
        glucoseMgDl: Number(point.glucose_mg_dl),
      }));
    }
    await db.query(`INSERT INTO prediction_points(prediction_id, point_index, predicted_at, glucose_mg_dl)
      SELECT $1, point.ordinality - 1, (point.value->>'predictedAt')::timestamptz, (point.value->>'glucoseMgDl')::numeric
      FROM jsonb_array_elements($2::jsonb) WITH ORDINALITY AS point`, [id, JSON.stringify(points)]);
    await audit(db, patientId, 'glucose_forecast.generated', 'prediction', id);
    return points;
  });
  return { id, originAt, points: savedPoints, assumptions, warnings, modelVersion, checkpointVersion };
}
