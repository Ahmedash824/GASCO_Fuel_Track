import { api, apiBlob } from './client';
import type {
  Assignment,
  Consumption,
  Transaction,
  TransactionDetail,
  TxAttachment,
  TxStatus,
  TxValues,
  ValidationRule,
  Device,
  Driver,
  FuelPrice,
  FuelType,
  ImportKind,
  ImportResult,
  Page,
  Station,
  Vehicle,
  VehicleInput,
  VehicleStatus,
  Me,
  OrgUnit,
  Role,
  TokenResponse,
  User,
  UserInput,
  UserPage,
  UserStatus,
} from './types';

// ----------------------------------------------------------------------------- auth

export const login = (employee_no: string, password: string) =>
  api<TokenResponse>('/auth/login', { method: 'POST', body: { employee_no, password } });

export const logout = () => api<void>('/auth/logout', { method: 'POST', body: {} });

export const fetchMe = () => api<Me>('/auth/me');

export const changePassword = (current_password: string, new_password: string) =>
  api<TokenResponse>('/auth/change-password', {
    method: 'POST',
    body: { current_password, new_password },
  });

// ----------------------------------------------------------------------------- users

export interface UserQuery {
  q?: string;
  role?: Role | null;
  status?: UserStatus | null;
  limit: number;
  offset: number;
}

export const listUsers = (query: UserQuery, signal?: AbortSignal) =>
  api<UserPage>('/users', { query: { ...query }, signal });

export const createUser = (body: UserInput) =>
  api<User>('/users', { method: 'POST', body });

export const updateUser = (id: string, body: UserInput) =>
  api<User>(`/users/${id}`, { method: 'PATCH', body });

export const resetPassword = (id: string, new_password: string) =>
  api<void>(`/users/${id}/reset-password`, { method: 'POST', body: { new_password } });

export const lockUser = (id: string, reason: string) =>
  api<User>(`/users/${id}/lock`, { method: 'POST', body: { reason } });

export const unlockUser = (id: string) => api<User>(`/users/${id}/unlock`, { method: 'POST' });

export const listDevices = (userId: string) => api<Device[]>(`/users/${userId}/devices`);

export const revokeDevice = (id: string, reason: string) =>
  api<Device>(`/devices/${id}/revoke`, { method: 'POST', body: { reason } });

// ----------------------------------------------------------------------------- organisation

export const listDepartments = (includeInactive = false) =>
  api<OrgUnit[]>('/departments', { query: { include_inactive: includeInactive || undefined } });
export const listAreas = (includeInactive = false) =>
  api<OrgUnit[]>('/areas', { query: { include_inactive: includeInactive || undefined } });

export type OrgKind = 'departments' | 'areas';
export const createOrgUnit = (kind: OrgKind, body: Partial<OrgUnit>) =>
  api<OrgUnit>(`/${kind}`, { method: 'POST', body });
export const updateOrgUnit = (kind: OrgKind, id: string, body: Partial<OrgUnit>) =>
  api<OrgUnit>(`/${kind}/${id}`, { method: 'PATCH', body });

// ----------------------------------------------------------------------------- fleet

export interface VehicleQuery {
  q?: string;
  status?: VehicleStatus | null;
  fuel_type?: FuelType | null;
  limit: number;
  offset: number;
}

export const listVehicles = (query: VehicleQuery, signal?: AbortSignal) =>
  api<Page<Vehicle>>('/vehicles', { query: { ...query }, signal });
export const createVehicle = (body: VehicleInput) =>
  api<Vehicle>('/vehicles', { method: 'POST', body });
export const updateVehicle = (id: string, body: VehicleInput) =>
  api<Vehicle>(`/vehicles/${id}`, { method: 'PATCH', body });
export const vehicleAssignments = (id: string) =>
  api<Assignment[]>(`/vehicles/${id}/assignments`);
export const assignDriver = (
  vehicleId: string,
  body: { driver_id: string; assigned_from?: string; note?: string },
) => api<Assignment>(`/vehicles/${vehicleId}/assignments`, { method: 'POST', body });
export const endAssignment = (id: string, body: { assigned_to?: string; note?: string }) =>
  api<Assignment>(`/assignments/${id}/end`, { method: 'POST', body });

export const listDrivers = (
  query: { q?: string; unassigned?: boolean; limit: number; offset: number },
  signal?: AbortSignal,
) =>
  api<Page<Driver>>('/drivers', {
    query: { ...query, unassigned: query.unassigned || undefined },
    signal,
  });
export const updateDriver = (
  id: string,
  body: { license_no?: string | null; license_expiry?: string | null },
) => api<Driver>(`/drivers/${id}`, { method: 'PATCH', body });
export const driverAssignments = (id: string) => api<Assignment[]>(`/drivers/${id}/assignments`);

export const listStations = (includeInactive = false) =>
  api<Station[]>('/stations', { query: { include_inactive: includeInactive || undefined } });
export const createStation = (body: Partial<Station>) =>
  api<Station>('/stations', { method: 'POST', body });
export const updateStation = (id: string, body: Partial<Station>) =>
  api<Station>(`/stations/${id}`, { method: 'PATCH', body });

export const listFuelPrices = () => api<FuelPrice[]>('/fuel-prices');
export const addFuelPrice = (body: {
  fuel_type: FuelType;
  unit_price: string;
  effective_from: string;
  source_note?: string | null;
}) => api<FuelPrice>('/fuel-prices', { method: 'POST', body });

export const runImport = (kind: ImportKind, file: File, dryRun: boolean) =>
  api<ImportResult>(`/imports/${kind}`, {
    method: 'POST',
    query: { dry_run: dryRun ? 'true' : 'false' },
    raw: { data: file, contentType: 'text/csv' },
  });
export const importTemplate = (kind: ImportKind) => apiBlob(`/imports/${kind}/template`);

// ----------------------------------------------------------------------------- transactions

export interface TxQuery {
  status?: TxStatus | 'pending' | null;
  vehicle_id?: string | null;
  flag?: string | null;
  q?: string;
  date_from?: string | null;
  date_to?: string | null;
  limit: number;
  offset: number;
}

export const listTransactions = (query: TxQuery, signal?: AbortSignal) =>
  api<Page<Transaction>>('/transactions', { query: { ...query }, signal });
export const getTransaction = (id: string) => api<TransactionDetail>(`/transactions/${id}`);
export const createTransaction = (
  body: TxValues & { client_uuid: string; vehicle_id: string; driver_id?: string | null },
) => api<TransactionDetail>('/transactions', { method: 'POST', body });
export const verifyTransaction = (id: string, version: number, note?: string) =>
  api<TransactionDetail>(`/transactions/${id}/verify`, {
    method: 'POST',
    body: { version, note: note || undefined },
  });
export const rejectTransaction = (id: string, version: number, reason: string) =>
  api<TransactionDetail>(`/transactions/${id}/reject`, { method: 'POST', body: { version, reason } });
export const correctTransaction = (id: string, version: number, reason: string, changes: TxValues) =>
  api<TransactionDetail>(`/transactions/${id}/correct`, {
    method: 'POST',
    body: { version, reason, changes },
  });
export const uploadPhoto = (id: string, kind: TxAttachment['kind'], file: File) =>
  api<TxAttachment>(`/transactions/${id}/attachments`, {
    method: 'POST',
    query: { kind },
    raw: { data: file, contentType: file.type || 'image/jpeg' },
  });
export const photoBlob = (attachmentId: string) =>
  apiBlob(`/attachments/${attachmentId}/content`);

export const vehicleConsumption = (vehicleId: string) =>
  api<Consumption>(`/vehicles/${vehicleId}/consumption`);

export const listRules = () => api<ValidationRule[]>('/validation-rules');
export const updateRule = (
  code: string,
  body: Partial<Pick<ValidationRule, 'enabled' | 'severity' | 'params'>>,
) => api<ValidationRule>(`/validation-rules/${code}`, { method: 'PATCH', body });