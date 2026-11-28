import { apiClient } from './client';
import {
  UserListItem,
  UserCreatePayload,
  UserListFilters,
  UserListResponse,
} from '../types/user';

export const userApi = {
  /**
   * Fetch paginated users with optional search and filters.
   */
  async getUsers(filters: UserListFilters = {}): Promise<UserListResponse> {
    const params = new URLSearchParams();

    if (filters.search) params.append('search', filters.search);
    if (filters.role) params.append('role', filters.role);
    if (filters.is_active !== undefined && filters.is_active !== null && filters.is_active !== '') {
      params.append('is_active', String(filters.is_active));
    }
    if (filters.organization_id) params.append('organization_id', filters.organization_id);
    if (filters.skip !== undefined) params.append('skip', String(filters.skip));
    if (filters.limit !== undefined) params.append('limit', String(filters.limit));

    const response = await apiClient.get<UserListResponse>(`/users?${params.toString()}`);
    return response.data;
  },

  /**
   * Fetch user details by ID.
   */
  async getUser(id: string): Promise<UserListItem> {
    const response = await apiClient.get<UserListItem>(`/users/${id}`);
    return response.data;
  },

  /**
   * Register a new user account.
   */
  async createUser(payload: UserCreatePayload): Promise<UserListItem> {
    const response = await apiClient.post<UserListItem>('/users', payload);
    return response.data;
  },

  /**
   * Toggle active/deactivated status of a user.
   */
  async updateUserStatus(id: string, is_active: boolean): Promise<UserListItem> {
    const response = await apiClient.patch<UserListItem>(`/users/${id}/status`, { is_active });
    return response.data;
  },
};
