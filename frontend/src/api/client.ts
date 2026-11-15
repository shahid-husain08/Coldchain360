import axios, { AxiosError, AxiosInstance, InternalAxiosRequestConfig } from 'axios';
import { ApiErrorResponse, TokenResponse } from '../types/auth';

/**
 * Standardized API Error for frontend consumption.
 */
export class ApiError extends Error {
  public status: number;
  public details: string[];
  public raw: unknown;

  constructor(status: number, message: string, details: string[] = [], raw?: unknown) {
    super(message);
    this.name = 'ApiError';
    this.status = status;
    this.details = details;
    this.raw = raw;
  }
}

// In-memory access token (never persisted to localStorage or sessionStorage)
let inMemoryAccessToken: string | null = null;
let onAuthFailureCallback: (() => void) | null = null;

export const setAccessToken = (token: string | null): void => {
  inMemoryAccessToken = token;
};

export const getAccessToken = (): string | null => {
  return inMemoryAccessToken;
};

export const setOnAuthFailure = (callback: (() => void) | null): void => {
  onAuthFailureCallback = callback;
};

// Base URL configuration
const DEFAULT_API_BASE = '/api/v1';
export const API_BASE_URL = import.meta.env.VITE_API_BASE_URL || DEFAULT_API_BASE;

/**
 * Shared Axios instance.
 * withCredentials: true ensures the browser automatically transmits the HttpOnly refresh cookie.
 */
export const apiClient: AxiosInstance = axios.create({
  baseURL: API_BASE_URL,
  withCredentials: true,
  timeout: 30000,
  headers: {
    'Content-Type': 'application/json',
    Accept: 'application/json',
  },
});

// Single-flight refresh state
let isRefreshing = false;
let failedQueue: Array<{
  resolve: (token: string) => void;
  reject: (error: unknown) => void;
}> = [];

const processQueue = (error: unknown, token: string | null = null) => {
  failedQueue.forEach((promise) => {
    if (error) {
      promise.reject(error);
    } else if (token) {
      promise.resolve(token);
    }
  });
  failedQueue = [];
};

/**
 * Request Interceptor: Attach in-memory access token
 */
apiClient.interceptors.request.use(
  (config: InternalAxiosRequestConfig) => {
    const token = getAccessToken();
    if (token && !config.headers.Authorization) {
      config.headers.Authorization = `Bearer ${token}`;
    }
    return config;
  },
  (error) => Promise.reject(error)
);

/**
 * Helper to normalize error responses from FastAPI
 */
export const extractErrorMessage = (error: AxiosError<ApiErrorResponse>): { message: string; details: string[] } => {
  if (error.response?.data) {
    const data = error.response.data;
    if (typeof data.detail === 'string') {
      return { message: data.detail, details: [data.detail] };
    }
    if (Array.isArray(data.detail)) {
      const details = data.detail.map((d) => {
        const field = d.loc ? d.loc.filter((l) => l !== 'body').join('.') : '';
        return field ? `${field}: ${d.msg}` : d.msg;
      });
      return {
        message: details[0] || 'Validation error',
        details,
      };
    }
    if (data.message) {
      return { message: data.message, details: [data.message] };
    }
  }

  if (error.code === 'ECONNABORTED' || error.message.includes('timeout')) {
    return { message: 'Request timed out. Please check your network.', details: [] };
  }

  if (!error.response && error.request) {
    return { message: 'Network error. Could not connect to ColdChain360 server.', details: [] };
  }

  return { message: error.message || 'An unexpected error occurred.', details: [] };
};

/**
 * Response Interceptor: Single-flight refresh & retry on 401
 */
apiClient.interceptors.response.use(
  (response) => response,
  async (error: AxiosError<ApiErrorResponse>) => {
    const originalRequest = error.config as InternalAxiosRequestConfig & { _retry?: boolean };

    if (!originalRequest) {
      return Promise.reject(error);
    }

    const status = error.response?.status;
    const url = originalRequest.url || '';

    // Ignore 401 on login or refresh requests (avoid infinite loop or refresh attempts on invalid credentials)
    const isAuthEndpoint = url.includes('/auth/login') || url.includes('/auth/refresh');

    if (status === 401 && !isAuthEndpoint) {
      if (originalRequest._retry) {
        // Already retried once and failed again -> abort
        setAccessToken(null);
        if (onAuthFailureCallback) {
          onAuthFailureCallback();
        }
        const { message, details } = extractErrorMessage(error);
        return Promise.reject(new ApiError(401, message, details, error));
      }

      if (isRefreshing) {
        // A refresh is already in-flight: queue this request until refresh finishes
        return new Promise<string>((resolve, reject) => {
          failedQueue.push({ resolve, reject });
        })
          .then((newToken) => {
            originalRequest.headers.Authorization = `Bearer ${newToken}`;
            return apiClient(originalRequest);
          })
          .catch((err) => {
            return Promise.reject(err);
          });
      }

      // Initiate single-flight refresh
      originalRequest._retry = true;
      isRefreshing = true;

      try {
        // Direct call to refresh endpoint using withCredentials to send HttpOnly cookie
        const refreshResponse = await axios.post<TokenResponse>(
          `${API_BASE_URL}/auth/refresh`,
          {},
          { withCredentials: true }
        );

        const newAccessToken = refreshResponse.data.access_token;
        setAccessToken(newAccessToken);

        // Resume all queued requests
        processQueue(null, newAccessToken);

        // Replay original request with fresh token
        originalRequest.headers.Authorization = `Bearer ${newAccessToken}`;
        return apiClient(originalRequest);
      } catch (refreshError) {
        // Refresh token invalid, expired, or reuse detected
        processQueue(refreshError, null);
        setAccessToken(null);

        if (onAuthFailureCallback) {
          onAuthFailureCallback();
        }

        return Promise.reject(refreshError);
      } finally {
        isRefreshing = false;
      }
    }

    // Format all other errors into ApiError
    const { message, details } = extractErrorMessage(error);
    return Promise.reject(new ApiError(status || 0, message, details, error));
  }
);

