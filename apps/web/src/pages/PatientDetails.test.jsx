// @vitest-environment jsdom
import React from 'react';
import { cleanup, render, screen, within } from '@testing-library/react';
import { MemoryRouter, Route, Routes } from 'react-router-dom';
import { afterEach, expect, test } from 'vitest';
import { PatientDetails } from './PatientDetails';
import { PatientTable } from '../components/patients/PatientTable';
import { withSensorReading } from '../utils/sensorReadings';

const patient = { id: 'p1', slug: 'p1', name: 'Sensor Patient', avatar: 'SP', age: 30, diabetesType: 'Type 1 Diabetes', usesCgm: false, currentGlucose: 0, trend: 'Stable', timeInRange: 0, averageGlucose: 0, lastReading: 'No CGM connected', status: 'Needs Review', doctor: '', cgmStatus: 'Offline', lastActive: 'Now' };
const readings = [
  { id: 'sensor', patientSlug: 'p1', source: 'cgm', uploadSource: 'linx', recordedAt: '2027-01-01T12:00:00Z', value: 156 },
  { id: 'manual', patientSlug: 'p1', source: 'manual', recordedAt: '2027-01-01T12:01:00Z', value: 144, time: '12:01' },
  { id: 'foreign', patientSlug: 'p2', source: 'cgm', recordedAt: '2027-01-01T12:02:00Z', value: 399 },
];
afterEach(cleanup);

test('doctor detail shows sensor readings separately from manually recorded glucose', () => {
  render(<MemoryRouter initialEntries={['/patients/p1']}><Routes>
    <Route path="/patients/:slug" element={<PatientDetails patientRecords={[patient]} acceptedPatientSlugs={['p1']} patientProfiles={{}} foodEntries={[]} bolusEntries={[]} glucoseEntries={readings} />} />
  </Routes></MemoryRouter>);
  expect(screen.getByText('156 mg/dL')).toBeTruthy();
  expect(screen.getByRole('heading', { name: 'CGM readings · LinX' })).toBeTruthy();
  expect(screen.queryByText('No CGM readings are connected for this patient.')).toBeNull();
  expect(screen.queryByText('399 mg/dL')).toBeNull();
  const manual = screen.getByRole('heading', { name: 'Manual glucose readings' }).closest('section');
  expect(within(manual).getByText('144 mg/dL')).toBeTruthy();
  expect(within(manual).queryByText('156 mg/dL')).toBeNull();
  expect(screen.queryByText('HBA1C')).toBeNull();
});

test('doctor patient table uses the measured sensor value without inventing trend or daily statistics', () => {
  render(<MemoryRouter><PatientTable patients={[withSensorReading(patient, readings)]} /></MemoryRouter>);
  expect(screen.getByText('156 mg/dL')).toBeTruthy();
  expect(screen.queryByText('No CGM')).toBeNull();
  expect(screen.queryByText('No CGM connected')).toBeNull();
  expect(screen.queryByText('Stable')).toBeNull();
  expect(screen.queryByText('0%')).toBeNull();
});
