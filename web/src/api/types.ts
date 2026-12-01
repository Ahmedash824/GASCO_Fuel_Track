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

export type Permission = 'users:read' | 'users:manage' | 'devices:manage' | 'org:read';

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
