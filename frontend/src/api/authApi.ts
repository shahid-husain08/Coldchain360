import { apiClient } from './client';
import {
  LoginCredentials,
  TokenResponse,
  UserProfile,
  MessageResponse,
} from '../types/auth';

/**
 * Authentication API Service
 * Interacts with FastAPI /api/v1/auth endpoints.
 */
export const authApi = {
  /**
   * Authenticate user with email, password, and organization code.
   * Backend issues access_token and sets HttpOnly refresh cookie.
   */
  async login(credentials: LoginCredentials): Promise<TokenResponse> {
    const response = await apiClient.post<TokenResponse>('/auth/login', credentials);
    return response.data;
  },

  /**
   * Request rotated access token via HttpOnly refresh cookie.
   */
  async refresh(): Promise<TokenResponse> {
    const response = await apiClient.post<TokenResponse>('/auth/refresh');
    return response.data;
  },

  /**
   * Revoke active session on server and clear refresh cookie.
   */
  async logout(): Promise<MessageResponse> {
    const response = await apiClient.post<MessageResponse>('/auth/logout');
    return response.data;
  },

  /**
   * Fetch authenticated user's profile and active organization context.
   */
  async getMe(): Promise<UserProfile> {
    const response = await apiClient.get<UserProfile>('/auth/me');
    return response.data;
  },
};

