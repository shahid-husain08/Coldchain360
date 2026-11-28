/**
 * Authentication & Identity Types
 * Strictly aligned with FastAPI schemas in backend/app/schemas/auth.py
 */

export type UserRole = 'SUPER_ADMIN' | 'OWNER' | 'WAREHOUSE_MANAGER' | 'STAFF' | 'CUSTOMER';

export interface LoginCredentials {
  email: string;
  password: string;
  organization_code: string;
}

export interface TokenResponse {
  access_token: string;
  token_type: string;
  expires_in: number;
}

export interface UserProfile {
  id: string;
  registration_id?: string;
  organization_id: string;
  email: string;
  full_name: string;
  role: UserRole;
  is_active: boolean;
  created_at: string;
  customer_id?: string | null;
}

export interface MessageResponse {
  message: string;
}

export interface ApiErrorDetail {
  loc?: (string | number)[];
  msg: string;
  type?: string;
}

export interface ApiErrorResponse {
  detail?: string | ApiErrorDetail[];
  message?: string;
}

