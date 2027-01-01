import test from 'node:test';
import assert from 'node:assert/strict';
import { mealPreview } from '../meal-preview.mjs';

const user = { role: 'patient', id: 'self' };
test('authorization, malformed input and unavailable inference', async () => {
  await assert.rejects(mealPreview(null, {role:'doctor'}, 'estimate', {}), {status:403});
  await assert.rejects(mealPreview(null, user, 'forecast', {confirmed_g: -1}), {status:400});
  await assert.rejects(mealPreview(null, user, 'estimate', {image:'x'}, async () => {
    throw new Error('offline');
  }), {status:503});
  await assert.rejects(mealPreview(null, user, 'estimate', {image:'x'}, async () =>
    Response.json({error:'Bad photo'}, {status:422})), {status:422, message:'Bad photo'});
});
test('estimate independent of patient history, forecast restricted to session', async () => {
  const estimate = await mealPreview(null, user, 'estimate', {image:'x'}, async () =>
    Response.json({carbs_g:{value:60}}));
  assert.equal(estimate.carbs_g.value, 60);
  const pool = {query: async (_, params) => {
    assert.deepEqual(params, ['self']);
    return {rows: []};
  }};
  await assert.rejects(mealPreview(pool, user, 'forecast', {confirmed_g:30,patientId:'other'}), /current CGM/);
  pool.query = async () => ({rows:[{basal_rate_u_per_hour:null}]});
  await assert.rejects(mealPreview(pool, user, 'forecast', {confirmed_g:30}), /confirmed basal/);
});
test('forecast validates the returned timeline, grams and readings', async () => {
  const at = new Date();
  const pool = { query:async () => ({ rows:[{at}] }) };
  const result = {confirmed_g:35,meal_at:at,assumptions:'test only',glucose_mg_dl:Array(25).fill(123)};
  const run = () => mealPreview(pool,user,'forecast',{confirmed_g:35},async () => Response.json(result));
  assert.equal((await run()).glucose_mg_dl.length,25);
  result.confirmed_g = 34;
  await assert.rejects(run(),{status:503});
  result.confirmed_g = 35;
  result.glucose_mg_dl[1] = null;
  await assert.rejects(run(),{status:503});
});
