import { ApiError } from './lib.mjs';

// Anchor at the latest CGM. Each completed interval is [at, at + 5 min).
// At the boundary there is no completed delivery/consumption interval.
const historySql = `
WITH boundary AS (
  SELECT max(measured_at) AS start_at FROM glucose_readings
  WHERE patient_id = $1 AND source IN ('cgm','imported')
    AND measured_at BETWEEN now() - interval '5 minutes' AND now()
), grid AS (
  SELECT t AS at, start_at, t + interval '5 minutes' AS stop
  FROM boundary, LATERAL generate_series(start_at - interval '24 hours',
    start_at, interval '5 minutes') t
)
SELECT at,
  (SELECT CASE WHEN count(*) = 1 THEN max(glucose_mg_dl)::float8 END
    FROM glucose_readings WHERE patient_id = $1 AND measured_at = at
    AND source IN ('cgm','imported')) AS cgm_mg_dl,
  (SELECT CASE WHEN count(*) = 1 AND min(effective_from) <= at
      AND bool_and(effective_to IS NULL OR effective_to >= stop OR at = start_at)
      THEN max(rate_u_per_hour)::float8 END
    FROM basal_schedule_entries WHERE patient_id = $1 AND schedule_kind = 'confirmed_delivery'
    AND (effective_from <= at OR (at < start_at AND effective_from < stop))
    AND (effective_to IS NULL OR effective_to > at)
  ) AS basal_rate_u_per_hour,
  (SELECT coalesce(sum(administered_units),0)::float8 FROM insulin_doses
    WHERE patient_id = $1 AND administered_at >= at AND administered_at < stop
    AND administered_at <= start_at) AS bolus_u,
  (SELECT CASE WHEN count(*) = count(announced_carbs_g)
    THEN coalesce(sum(announced_carbs_g),0)::float8 END FROM meals
    WHERE patient_id = $1 AND planned_eating_at >= at AND planned_eating_at < stop
    AND planned_eating_at <= start_at AND status <> 'cancelled') AS carbs_g,
  (SELECT CASE WHEN count(*) = count(consumed_carbs_g)
    THEN coalesce(sum(consumed_carbs_g),0)::float8 END FROM meals
    WHERE patient_id = $1 AND actual_eating_at >= at AND actual_eating_at < stop
    AND actual_eating_at <= start_at AND status = 'eaten') AS consumed_carbs_g
FROM grid ORDER BY at`;

// Inference runs on a private Render service in the API's region.
export function modelConfig() {
  const host = process.env.MEAL_PREVIEW_HOST || '';
  const token = process.env.MEAL_PREVIEW_TOKEN || '';
  return /^[a-z0-9-]+:8790$/.test(host) && token.length >= 32
    ? { url: 'http://' + host, token } : null;
}

async function sendPrivate(action, options) {
  const config = modelConfig();
  if (!config) throw new ApiError(503, 'Meal model offline. Enter the carbs manually or use the label calculator.');
  options.headers.Authorization = 'Bearer ' + config.token;
  return fetch(config.url + '/' + action, options);
}

export async function mealPreview(pool, user, action, input, send = sendPrivate) {
  if (user.role !== 'patient') throw new ApiError(403, 'Patient account required.');
  let body;
  if (action === 'estimate') {
    if (typeof input?.image !== 'string' || !input.image) throw new ApiError(400, 'Select a meal photo.');
    body = { image: input.image };
  } else {
    const grams = input?.confirmed_g;
    if (!Number.isFinite(grams) || grams < 0) throw new ApiError(400, 'Enter non-negative carbs.');
    const { rows } = await pool.query(historySql, [user.id]);
    if (!rows.length) throw new ApiError(422, 'Need a current CGM reading and 24 hours of five-minute CGM, confirmed basal, bolus and meal history.');
    const missing = Object.keys(rows[0]).filter(key => rows.some(row => row[key] == null));
    if (missing.length) {
      const names = { cgm_mg_dl: 'CGM', basal_rate_u_per_hour: 'confirmed basal delivery',
        carbs_g: 'announced carbs', consumed_carbs_g: 'consumed carbs' };
      throw new ApiError(422, 'Incomplete 24-hour history. Missing ' + missing.map(k => names[k] || k).join(', ') + '.');
    }
    body = { history: rows, meal_at: rows.at(-1).at, confirmed_g: grams };
  }
  try {
    const response = await send(action, {
      method: 'POST', body: JSON.stringify(body), headers: { 'Content-Type': 'application/json' },
      signal: AbortSignal.timeout(120000), redirect: 'error',
    });
    const result = await response.json();
    if (response.status === 422) throw new ApiError(422, result.error);
    if (!response.ok || (action === 'estimate' ? !Number.isFinite(result.carbs_g?.value) || result.carbs_g.value < 0
      : result.glucose_mg_dl?.length !== 25 || !result.glucose_mg_dl.every(n => Number.isFinite(n) && n > 0) || result.confirmed_g !== body.confirmed_g || Date.parse(result.meal_at) !== new Date(body.meal_at).getTime()
        || typeof result.assumptions !== 'string')) throw new Error();
    return result;
  } catch (error) {
    if (error instanceof ApiError) throw error;
    throw new ApiError(503, 'Model unavailable. Try again later.');
  }
}
