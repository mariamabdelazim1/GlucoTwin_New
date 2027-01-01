import { useEffect, useState } from 'react';
import { apiUrl } from '../utils/sync';

async function request(path: string, body?: object) {
  const token = sessionStorage.getItem('ddt.sync.token');
  if (!token) throw new Error('Sign in to use the research model.');
  const response = await fetch(apiUrl('meal-preview/' + path), {
    method: body ? 'POST' : 'GET', redirect: 'error',
    headers: { Authorization: 'Bearer ' + token, 'Content-Type': 'application/json' },
    body: body ? JSON.stringify(body) : undefined, signal: AbortSignal.timeout(125000)
  });
  const result = await response.json();
  if (!response.ok) throw new Error(result.error || 'Meal preview unavailable.');
  return result;
}
const button = 'focus-ring rounded-md border border-clinical-primary bg-white px-3 py-2 font-semibold text-clinical-primary disabled:opacity-60';
const field = 'focus-ring w-full min-w-0 rounded-md border border-clinical-border p-2';
type Forecast = { glucose_mg_dl: number[], assumptions: string, meal_at: string };
export function MealPreview({photo, carbs, setCarbs, setBusy, preparing}: {
  photo: Blob | null, carbs: string, setCarbs: (grams: string) => void,
  setBusy: (v: boolean) => void, preparing: boolean
}) {
  const [label, setLabel] = useState('');
  const [portion, setPortion] = useState('1');
  const [estimate, setEstimate] = useState<number>();
  const [forecast, setForecast] = useState<Forecast>();
  const [message, setMessage] = useState('');
  const [pending, setPending] = useState('');
  const grams = Number(carbs);
  const total = Math.round(Number(label) * Number(portion) * 10) / 10;
  const usable = label.trim() && Number(label) >= 0 && Number(portion) > 0 && Number.isFinite(total);
  useEffect(() => { setForecast(undefined); setMessage(''); }, [carbs]);
  async function run(action: 'estimate' | 'forecast') {
    setBusy(true);
    setPending(action === 'estimate' ? 'Checking photo model…' : 'Checking glucose model…');
    setMessage('');
    setForecast(undefined);
    try {
      if ((await request('status')).configured !== true) {
        setMessage('The research model is offline. Use the nutrition label or enter carbs manually. You can still save your food.');
        return;
      }
      if (action === 'estimate' && photo) {
        const image = await new Promise<string>((resolve, reject) => {
          const reader = new FileReader();
          reader.onload = () => resolve(String(reader.result).split(',')[1]);
          reader.onerror = reject;
          reader.readAsDataURL(photo);
        });
        const result = await request('estimate', { image });
        const value = result.carbs_g.value;
        if (!Number.isFinite(value) || value < 0) throw new Error('Could not estimate carbs.');
        setEstimate(value);
        setCarbs(String(Math.round(value * 10) / 10));
      } else if (action === 'forecast') {
        const result = await request('forecast', { confirmed_g: grams });
        if (result.confirmed_g !== grams || result.glucose_mg_dl?.length !== 25 ||
            !result.glucose_mg_dl.every(Number.isFinite)) throw new Error('Invalid forecast.');
        setForecast(result);
      }
    } catch (e) {
      setMessage(e instanceof Error && e.name === 'Error' ? e.message : 'Preview unavailable. Retry or enter carbs manually.');
    } finally { setPending(''); setBusy(false); }
  }
  return <div className="grid min-w-0 gap-2 text-sm">
    {photo && <>
      <button type="button" className={button} disabled={preparing} onClick={() => run('estimate')}>Estimate carbs from photo</button>
      <p className="text-xs">Estimating sends this photo to GlucoTwin for analysis. Use test photos only.</p>
      {estimate !== undefined && <p>Photo estimate: {estimate.toFixed(1)} g. Check your portion and edit the carbs above.</p>}
    </>}
    <details>
      <summary className="cursor-pointer py-2 font-semibold text-clinical-primary">Calculate carbs from a nutrition label</summary>
      <div className="grid grid-cols-2 gap-2">
        <label>Carbs per serving (g)<input className={field} type="number" min="0" step="any" value={label} onChange={e => setLabel(e.target.value)} /></label>
        <label>Servings eaten<input className={field} type="number" min="0" step="any" value={portion} onChange={e => setPortion(e.target.value)} /></label>
      </div>
      {usable && <button type="button" className={button + ' mt-2'} onClick={() => setCarbs(String(total))}>Use {total} g carbs</button>}
    </details>
    <button type="button" className={button} disabled={preparing || !carbs.trim() || !Number.isFinite(grams) || grams < 0} onClick={() => run('forecast')}>Preview glucose for 2 hours</button>
    <p className="text-xs text-clinical-muted">Check carbs first. Forecasts need 24 hours of CGM and confirmed basal history. Research only. Never use for dosing.</p>
    {(pending || message) && <p role="status" className="rounded bg-white p-2">{pending || message}</p>}
    {forecast && <div className="rounded bg-white p-3" role="status">
      <strong>Simulated glucose · {grams} g</strong>
      <p>Starting CGM at {new Date(forecast.meal_at).toLocaleTimeString()}: {Math.round(forecast.glucose_mg_dl[0])} mg/dL</p>
      {[30,60,90,120].map(m => <p key={m}>+{m} min: {Math.round(forecast.glucose_mg_dl[m/5])} mg/dL</p>)}
      <p className="text-xs">{forecast.assumptions}</p>
    </div>}
  </div>;
}
