import { api } from './client';
import type {
  Device,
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

export const listDepartments = () => api<OrgUnit[]>('/departments');
export const listAreas = () => api<OrgUnit[]>('/areas');
