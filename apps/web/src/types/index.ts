export type Role = 'doctor' | 'patient' | 'admin';
export type Trend = 'Rapidly rising' | 'Rising' | 'Stable' | 'Falling' | 'Rapidly falling';
export type PatientStatus = 'In Range' | 'High' | 'Low' | 'Above Range' | 'Needs Review';

export interface Patient {
  id: string;
  slug: string;
  name: string;
  avatar: string;
  age: number;
  diabetesType: 'Type 1 Diabetes' | 'Type 2 Diabetes' | 'Not provided';
  usesCgm: boolean;
  currentGlucose: number;
  trend: Trend;
  timeInRange: number;
  averageGlucose: number;
  lastReading: string;
  status: PatientStatus;
  doctor: string;
  cgmStatus: 'Connected' | 'Intermittent' | 'Offline';
  lastActive: string;
  sensorReading?: {
    value: number;
    recordedAt: string;
    provider: 'LinX' | 'Nightscout' | 'CGM';
  };
}

export interface PatientProfile {
  fullName: string;
  age: string;
  weight: string;
  height: string;
  diabetesType: 'Type 1 Diabetes' | 'Type 2 Diabetes' | '';
  insulinPlan: string;
  diagnosisYear: string;
  medications: string;
  allergies: string;
  emergencyContact: string;
  selectedDoctorId: string;
}

export interface DoctorProfileData {
  fullName: string;
  specialty: string;
  yearsExperience: string;
  medicalSchool: string;
  qualifications: string;
  bio: string;
  certificates: string[];
  papers: string[];
  photo?: string;
  documents?: { id: string; name: string; kind: 'certificate' | 'paper'; dataUrl: string }[];
}

export interface Account {
  id: string;
  role: 'doctor' | 'patient';
  email: string;
  doctorProfile?: DoctorProfileData;
  patientProfile?: PatientProfile;
}

export interface LoginRequest {
  email: string;
  password: string;
  role: Account['role'];
}

export interface RegistrationRequest {
  account: Account;
  password: string;
}

export interface CareAssignment {
  id?: string;
  patientId: string;
  doctorId: string;
  status: 'pending' | 'accepted' | 'declined';
  requestedAt?: string;
  respondedAt?: string | null;
}

export interface DoctorRating {
  id: string;
  doctorId: string;
  patientId: string;
  score: number;
  source: 'demo' | 'patient';
}

export interface Doctor {
  id: string;
  name: string;
  specialty: string;
  assignedPatients: number;
  status: 'Active' | 'Away' | 'Inactive';
  lastActive: string;
}

export interface CgmReading {
  time: string;
  glucose: number;
}

export interface ForecastPoint {
  time: string;
  historical?: number;
  predicted?: number;
}

export interface Message {
  id: string;
  doctorId?: string;
  patientSlug: string;
  patient: string;
  avatar: string;
  from: 'patient' | 'doctor';
  text: string;
  time: string;
  unread?: boolean;
  unreadFor?: 'patient' | 'doctor';
  sentAt?: string;
  syncState?: 'pending' | 'synced' | 'conflict' | 'failed';
  syncAttempts?: number;
  syncNextAttemptAt?: number;
  syncError?: string;
}

export interface FoodEntry {
  id: string;
  patientSlug: string;
  patient: string;
  time: string;
  meal: string;
  items: string;
  carbs: string;
  impact: string;
  status: string;
  announcedCarbsG?: number | null;
  consumedCarbsG?: number | null;
  plannedEatingAt?: string;
  actualEatingAt?: string | null;
  version?: number;
  updatedAt?: string;
  confirmAnnouncedAmount?: boolean;
  syncState?: 'pending' | 'synced' | 'conflict' | 'failed';
  syncAttempts?: number;
  syncNextAttemptAt?: number;
  syncError?: string;
}

export interface BolusEntry {
  id: string;
  patientSlug: string;
  patient: string;
  time: string;
  /** Historical meal context. New manual bolus logs do not collect it. */
  meal?: string;
  /** Historical carbohydrate context. New manual bolus logs do not collect it. */
  carbs?: string;
  carbsG?: number | null;
  /** Optional contextual link. Carbohydrate totals remain sourced from the meal record. */
  mealId?: string | null;
  /** Historical compatibility context. New insulin logs do not collect this. */
  preMeal?: string;
  recommended?: string;
  recorded: string;
  administeredUnits?: number;
  administeredAt?: string;
  syncState?: 'pending' | 'synced' | 'conflict' | 'failed';
  syncAttempts?: number;
  syncNextAttemptAt?: number;
  syncError?: string;
}

export interface NotificationItem {
  id: string;
  recipientRole: 'patient' | 'doctor' | 'all';
  recipientId?: string;
  patientSlug?: string;
  doctorId?: string;
  messageId?: string;
  group: 'Today' | 'Yesterday' | 'Earlier';
  type: 'Critical glucose' | 'Patient message' | 'Doctor message' | 'Digital twin alert' | 'Patient assigned' | 'System notice';
  title: string;
  body: string;
  time: string;
  read: boolean;
}
