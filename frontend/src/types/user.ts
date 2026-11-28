import { UserRole } from './auth';

export interface UserListItem {
  id: string;
  registration_id: string;
  organization_id: string;
  email: string;
  full_name: string;
  role: UserRole;
  is_active: boolean;
  customer_id?: string | null;
  created_at: string;
}

export interface UserCreatePayload {
  email: string;
  full_name: string;
  role: UserRole;
  password: string;
  organization_id?: string | null;
  customer_id?: string | null;
}

export interface UserListFilters {
  search?: string;
  role?: UserRole | '';
  is_active?: boolean | '' | null;
  organization_id?: string;
  skip?: number;
  limit?: number;
}

export interface UserListResponse {
  items: UserListItem[];
  total: number;
  skip: number;
  limit: number;
}
