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
  | 'fleet:manage';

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