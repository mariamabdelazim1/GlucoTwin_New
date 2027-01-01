import type { Patient } from '../types';
import type { GlucoseEntry } from './sync';

export const sensorStaleAfterMs = 15 * 60_000;
export const sensorChartWindowMs = 3 * 60 * 60_000;
export type SensorReading = GlucoseEntry & {
  timestamp: number;
  provider: 'LinX' | 'Nightscout' | 'CGM';
};

export function sensorReadings(entries: GlucoseEntry[], patientSlug: string): SensorReading[] {
  const ordered = entries
    .filter(entry => entry.patientSlug === patientSlug &&
      (entry.source === 'cgm' || entry.sourceProvider === 'nightscout') &&
      typeof entry.value === 'number' && Number.isFinite(entry.value) && entry.value > 0 &&
      typeof entry.recordedAt === 'string' && Number.isFinite(Date.parse(entry.recordedAt)))
    .map((entry): SensorReading => ({
      ...entry,
      timestamp: Date.parse(entry.recordedAt),
      provider: entry.uploadSource === 'linx' ? 'LinX' : entry.sourceProvider === 'nightscout' ? 'Nightscout' : 'CGM',
    }))
    .sort((left, right) => right.timestamp - left.timestamp || right.id.localeCompare(left.id));
  const seen = new Set<number>();
  return ordered.filter(reading => {
    if (seen.has(reading.timestamp)) return false;
    seen.add(reading.timestamp);
    return true;
  });
}

export function withSensorReading(patient: Patient, entries: GlucoseEntry[]): Patient {
  const latest = sensorReadings(entries, patient.slug)[0];
  return latest ? { ...patient, sensorReading: latest } : patient;
}

export function formatSensorTimestamp(instant: string) {
  return new Date(instant).toLocaleString('en-GB', {
    day: 'numeric', month: 'short', year: 'numeric', hour: '2-digit', minute: '2-digit',
  });
}

export function sensorChartPoints(readings: SensorReading[], now: number) {
  const points: { timestamp: number; glucose: number | null }[] = [];
  let previous: SensorReading | undefined;
  for (const reading of [...readings].reverse()) {
    if (reading.timestamp < now - sensorChartWindowMs || reading.timestamp > now) continue;
    if (previous && reading.timestamp - previous.timestamp > sensorStaleAfterMs) {
      points.push({ timestamp: previous.timestamp + 1, glucose: null });
    }
    points.push({ timestamp: reading.timestamp, glucose: reading.value });
    previous = reading;
  }
  return points;
}
