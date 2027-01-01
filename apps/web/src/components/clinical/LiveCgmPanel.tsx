import { useEffect, useState } from 'react';
import { CartesianGrid, Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts';
import { formatSensorTimestamp, sensorChartPoints, sensorChartWindowMs, sensorStaleAfterMs } from '../../utils/sensorReadings';
import type { SensorReading } from '../../utils/sensorReadings';

export function LiveCgmPanel({ readings }: { readings: SensorReading[] }) {
  const [, refreshClock] = useState(0);
  useEffect(() => {
    // Age readings even when no new sensor data arrives.
    const timer = window.setInterval(() => refreshClock(tick => tick + 1), 30_000);
    return () => window.clearInterval(timer);
  }, []);
  const now = Date.now();
  const latest = readings[0];
  if (!latest) return null;
  const stale = now - latest.timestamp >= sensorStaleAfterMs;
  const points = sensorChartPoints(readings, now);
  return <section className="surface min-w-0 overflow-hidden border-t-[3px] border-t-[#70BFE8] p-5" aria-label="Sensor glucose readings">
    <h2 className="text-xl font-semibold">CGM readings · {latest.provider}</h2>
    <p className="mt-3 text-xs font-semibold uppercase text-clinical-muted">Latest CGM reading</p>
    <p className="mt-1 text-3xl font-bold text-clinical-primaryDark">{latest.value} mg/dL</p>
    <p className="mt-2 text-sm text-clinical-muted">Measured <time dateTime={latest.recordedAt}>{formatSensorTimestamp(latest.recordedAt)}</time></p>
    {stale ? <p role="status" className="mt-2 text-sm text-amber-800">Last reading is at least 15 minutes old.</p> : null}
    {points.length > 0 ? <>
      <p className="mt-4 text-sm text-clinical-muted">Sensor readings over the last 3 hours. Gaps indicate missing readings.</p>
      <div className="mt-3 h-[240px] min-w-0 w-full">
        <ResponsiveContainer>
          <LineChart data={points} margin={{ top: 10, right: 12, left: 0, bottom: 0 }}>
            <CartesianGrid stroke="#D6E5F0" vertical={false} />
            <XAxis dataKey="timestamp" type="number" domain={[now - sensorChartWindowMs, now]} tickFormatter={value => new Date(Number(value)).toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' })} tick={{ fontSize: 12 }} />
            <YAxis domain={[0, 'auto']} unit=" mg/dL" width={80} tick={{ fontSize: 12 }} />
            <Tooltip labelFormatter={value => formatSensorTimestamp(new Date(Number(value)).toISOString())} formatter={value => [`${value} mg/dL`, 'Glucose']} />
            <Line type="linear" dataKey="glucose" stroke="#168DB9" strokeWidth={2} dot={{ r: 2 }} connectNulls={false} isAnimationActive={false} />
          </LineChart>
        </ResponsiveContainer>
      </div>
    </> : null}
  </section>;
}
