export type Role = 'driver' | 'supervisor' | 'fleet_admin' | 'manager' | 'auditor' | 'sys_admin';
export type UserStatus = 'active' | 'locked' | 'inactive';

export const ROLES: Role[] = [
  'driver',
  'supervisor',
  'fleet_admin',
  'manager',
  'auditor',
  'sys_admin',
];

export type Permission =
  | 'users:read'
  | 'users:manage'
  | 'devices:manage'
  | 'org:read'
  | 'org:manage'
  | 'fleet:read'
  | 'fleet:manage'
  | 'tx:read'
  | 'tx:submit'
  | 'tx:verify'
  | 'rules:manage';

export interface Me {
  id: string;
  employee_no: string;
  full_name_ar: string;
  full_name_en: string | null;
  email: string | null;
  role: Role;
  department_id: string | null;
  area_id: string | null;
  must_change_password: boolean;
  last_login_at: string | null;
  permissions: Permission[];
}

export interface TokenResponse {
  access_token: string;
  token_type: 'bearer';
  expires_in: number;
  refresh_token: string | null;
  user: Me;
}

export interface User {
  id: string;
  employee_no: string;
  full_name_ar: string;
  full_name_en: string | null;
  email: string | null;
  phone: string | null;
  role: Role;
  department_id: string | null;
  area_id: string | null;
  status: UserStatus;
  locked_until: string | null;
  must_change_password: boolean;
  last_login_at: string | null;
  created_at: string;
}

export interface UserPage {
  items: User[];
  total: number;
}

export interface Device {
  id: string;
  user_id: string;
  platform: string;
  app_version: string | null;
  registered_at: string;
  last_seen_at: string | null;
  revoked_at: string | null;
}

export interface OrgUnit {
  id: string;
  code: string;
  name_ar: string;
  name_en: string;
  status?: 'active' | 'inactive';
  cost_center?: string | null;
}

export interface UserInput {
  employee_no?: string;
  full_name_ar?: string;
  full_name_en?: string | null;
  email?: string | null;
  phone?: string | null;
  role?: Role;
  department_id?: string | null;
  area_id?: string | null;
  status?: 'active' | 'inactive';
  initial_password?: string;
}

// ----------------------------------------------------------------------------- fleet (Phase 3)

export type FuelType = 'gasoline_80' | 'gasoline_92' | 'gasoline_95' | 'diesel' | 'cng';
export const FUEL_TYPES: FuelType[] = ['gasoline_80', 'gasoline_92', 'gasoline_95', 'diesel', 'cng'];
export type VehicleStatus = 'active' | 'maintenance' | 'inactive';

export interface CurrentDriver {
  driver_id: string;
  user_id: string;
  employee_no: string;
  full_name_ar: string;
  full_name_en: string | null;
  assigned_from: string;
}

export interface Vehicle {
  id: string;
  plate_no: string;
  fleet_no: string | null;
  make: string;
  model: string;
  model_year: number | null;
  fuel_type: FuelType;
  secondary_fuel_type: FuelType | null;
  tank_capacity_l: string | null;
  cng_capacity_m3: string | null;
  baseline_l_per_100km: string | null;
  department_id: string;
  area_id: string;
  initial_odometer_km: number;
  status: VehicleStatus;
  external_ref: string | null;
  current_driver: CurrentDriver | null;
}

export interface VehicleInput {
  plate_no?: string;
  fleet_no?: string | null;
  make?: string;
  model?: string;
  model_year?: number | null;
  fuel_type?: FuelType;
  secondary_fuel_type?: FuelType | null;
  tank_capacity_l?: string | null;
  cng_capacity_m3?: string | null;
  baseline_l_per_100km?: string | null;
  department_id?: string;
  area_id?: string;
  initial_odometer_km?: number;
  status?: VehicleStatus;
  external_ref?: string | null;
}

export interface Assignment {
  id: string;
  vehicle_id: string;
  plate_no: string;
  driver_id: string;
  employee_no: string;
  full_name_ar: string;
  full_name_en: string | null;
  assigned_from: string;
  assigned_to: string | null;
  note: string | null;
}

export interface Driver {
  id: string;
  user_id: string;
  employee_no: string;
  full_name_ar: string;
  full_name_en: string | null;
  phone: string | null;
  department_id: string | null;
  area_id: string | null;
  user_status: UserStatus;
  license_no: string | null;
  license_expiry: string | null;
  current_vehicle_id: string | null;
  current_plate_no: string | null;
}

export interface Page<T> {
  items: T[];
  total: number;
}

export interface Station {
  id: string;
  name: string;
  brand: string | null;
  area_id: string | null;
  address: string | null;
  status: 'active' | 'inactive';
}

export interface FuelPrice {
  id: string;
  fuel_type: FuelType;
  unit_price: string;
  effective_from: string;
  effective_to: string | null;
  source_note: string | null;
}

export type ImportKind = 'vehicles' | 'drivers' | 'assignments';

export interface ImportIssue {
  row: number;
  column: string | null;
  code: string;
  detail: string | null;
}

export interface ImportResult {
  kind: ImportKind;
  dry_run: boolean;
  rows: number;
  valid_rows: number;
  imported: number;
  errors: ImportIssue[];
  encoding: string;
  delimiter: string;
}
// ----------------------------------------------------------------------------- transactions (Phase 4)

export type TxStatus = 'submitted' | 'needs_review' | 'verified' | 'rejected';
export type Severity = 'info' | 'warning' | 'error';
export type FillType = 'full' | 'partial';
export type PaymentMethod = 'fuel_card' | 'cash' | 'coupon' | 'other';

export interface Flag {
  code: string;
  severity: Severity;
  details: Record<string, unknown>;
}

export interface Transaction {
  id: string;
  client_uuid: string;
  vehicle_id: string;
  plate_no: string;
  driver_id: string | null;
  driver_name_ar: string | null;
  submitted_by: string;
  submitted_by_name_ar: string;
  source: 'mobile' | 'web_manual' | 'import';
  fueled_at: string;
  received_at: string;
  odometer_km: number;
  quantity: string;
  unit: 'L' | 'm3';
  unit_price: string | null;
  total_amount: string | null;
  fuel_type: FuelType;
  fill_type: FillType;
  station_id: string | null;
  station_name_raw: string | null;
  receipt_no: string | null;
  payment_method: PaymentMethod;
  status: TxStatus;
  validation_flags: Flag[];
  verified_by: string | null;
  verified_at: string | null;
  rejection_reason: string | null;
  version: number;
  attachment_count: number;
}

export interface TxAttachment {
  id: string;
  kind: 'receipt' | 'odometer' | 'pump' | 'other';
  mime: string;
  size_bytes: number;
  width: number | null;
  height: number | null;
  captured_at: string | null;
  created_at: string;
}

export interface HistoryEntry {
  at: string;
  action: string;
  actor_id: string | null;
  actor_name_ar: string | null;
  before: Record<string, unknown> | null;
  after: Record<string, unknown> | null;
  reason: string | null;
}

/** One value read from the receipt photo (Phase 7). */
export interface OcrValue {
  value: string;
  confidence: number;
  source: 'ocr' | 'derived';
}

export interface OcrInfo {
  status: 'queued' | 'running' | 'done' | 'failed' | null;
  engine: string | null;
  error: string | null;
  check_below: number;
}

export interface TransactionDetail extends Transaction {
  driver_values: Record<string, unknown>;
  ocr_values: Record<string, OcrValue> | null;
  ocr?: OcrInfo | null;
  attachments: TxAttachment[];
  history: HistoryEntry[];
}

export interface TxValues {
  vehicle_id?: string;
  fueled_at?: string;
  odometer_km?: number;
  quantity?: string;
  unit_price?: string | null;
  total_amount?: string | null;
  fuel_type?: FuelType;
  fill_type?: FillType;
  station_id?: string | null;
  station_name_raw?: string | null;
  receipt_no?: string | null;
  payment_method?: PaymentMethod;
}

export interface ValidationRule {
  code: string;
  enabled: boolean;
  severity: Severity;
  params: Record<string, number | string[]>;
  description: string;
  updated_at: string;
}

export interface Segment {
  id: string;
  fuel_stream: 'liquid' | 'cng';
  start_tx_id: string;
  end_tx_id: string;
  start_at: string;
  end_at: string;
  start_odometer_km: number;
  end_odometer_km: number;
  distance_km: number;
  quantity: string;
  unit: 'L' | 'm3';
  cost: string | null;
  per_100km: string | null;
  km_per_unit: string | null;
  cost_per_km: string | null;
  tx_count: number;
  driver_count: number;
  fully_verified: boolean;
  is_valid: boolean;
  issues: string[];
}

export interface ConsumptionSummary {
  fuel_stream: 'liquid' | 'cng';
  unit: 'L' | 'm3';
  segments: number;
  valid_segments: number;
  distance_km: number;
  quantity: string;
  per_100km: string | null;
  cost: string | null;
  cost_per_km: string | null;
  baseline_per_100km: string | null;
}

export interface Consumption {
  vehicle_id: string;
  summary: ConsumptionSummary[];
  segments: Segment[];
}