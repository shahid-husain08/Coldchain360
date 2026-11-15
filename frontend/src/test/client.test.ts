import { describe, it, expect, vi, beforeEach } from 'vitest';
import axios from 'axios';
import {
  apiClient,
  setAccessToken,
  getAccessToken,
  setOnAuthFailure,
  ApiError,
} from '../api/client';

describe('Centralized API Client (client.ts)', () => {
  beforeEach(() => {
    setAccessToken(null);
    setOnAuthFailure(null);
    vi.restoreAllMocks();
  });

  it('maintains access token strictly in memory', () => {
    expect(getAccessToken()).toBeNull();
    setAccessToken('test-jwt-token-123');
    expect(getAccessToken()).toBe('test-jwt-token-123');
    setAccessToken(null);
    expect(getAccessToken()).toBeNull();
  });

  it('attaches Authorization header when in-memory token is present', async () => {
    setAccessToken('bearer-token-abc');

    const requestInterceptor = (apiClient.interceptors.request as any).handlers[0].fulfilled;
    const requestConfig = await requestInterceptor({ headers: {} });

    expect(requestConfig.headers.Authorization).toBe('Bearer bearer-token-abc');
  });

  it('does not overwrite existing Authorization header', async () => {
    setAccessToken('default-token');

    const requestInterceptor = (apiClient.interceptors.request as any).handlers[0].fulfilled;
    const requestConfig = await requestInterceptor({
      headers: { Authorization: 'CustomToken xyz' },
    });

    expect(requestConfig.headers.Authorization).toBe('CustomToken xyz');
  });

  it('rejects 401 on login endpoint immediately without attempting refresh', async () => {
    const error401 = {
      config: { url: '/api/v1/auth/login', headers: {} },
      response: { status: 401, data: { detail: 'Invalid organization, email, or password.' } },
    };

    const responseInterceptor = (apiClient.interceptors.response as any).handlers[0].rejected;

    await expect(responseInterceptor(error401)).rejects.toThrow();
  });

  it('rejects 401 on refresh endpoint immediately without attempting circular refresh', async () => {
    const error401 = {
      config: { url: '/api/v1/auth/refresh', headers: {} },
      response: { status: 401, data: { detail: 'Refresh token has expired.' } },
    };

    const responseInterceptor = (apiClient.interceptors.response as any).handlers[0].rejected;

    await expect(responseInterceptor(error401)).rejects.toThrow();
  });

  it('executes single-flight refresh when a 401 occurs and replays request', async () => {
    setAccessToken('expired-token');

    // Mock axios.post for the refresh call
    const postSpy = vi.spyOn(axios, 'post').mockResolvedValueOnce({
      data: {
        access_token: 'new-rotated-token',
        token_type: 'bearer',
        expires_in: 900,
      },
    });

    // Mock adapter for replayed request
    const originalAdapter = apiClient.defaults.adapter;
    apiClient.defaults.adapter = async (config) => ({
      data: { success: true },
      status: 200,
      statusText: 'OK',
      headers: {},
      config,
    });

    const originalRequest = {
      url: '/warehouses',
      headers: { Authorization: 'Bearer expired-token' },
      _retry: false,
    };

    const error401 = {
      config: originalRequest,
      response: { status: 401, data: { detail: 'Token expired' } },
    };

    const responseInterceptor = (apiClient.interceptors.response as any).handlers[0].rejected;

    const res = await responseInterceptor(error401);

    expect(postSpy).toHaveBeenCalledTimes(1);
    expect(postSpy).toHaveBeenCalledWith(
      expect.stringContaining('/auth/refresh'),
      {},
      { withCredentials: true }
    );
    expect(getAccessToken()).toBe('new-rotated-token');
    expect(originalRequest.headers.Authorization).toBe('Bearer new-rotated-token');
    expect(res.data).toEqual({ success: true });

    apiClient.defaults.adapter = originalAdapter;
    postSpy.mockRestore();
  });

  it('triggers onAuthFailure callback and purges token if refresh fails', async () => {
    setAccessToken('stale-token');
    const authFailureSpy = vi.fn();
    setOnAuthFailure(authFailureSpy);

    const postSpy = vi.spyOn(axios, 'post').mockRejectedValueOnce({
      response: { status: 401, data: { detail: 'Token reuse detected' } },
    });

    const originalRequest = {
      url: '/customers',
      headers: { Authorization: 'Bearer stale-token' },
      _retry: false,
    };

    const error401 = {
      config: originalRequest,
      response: { status: 401, data: { detail: 'Token expired' } },
    };

    const responseInterceptor = (apiClient.interceptors.response as any).handlers[0].rejected;

    await expect(responseInterceptor(error401)).rejects.toBeDefined();

    expect(postSpy).toHaveBeenCalledTimes(1);
    expect(authFailureSpy).toHaveBeenCalledTimes(1);
    expect(getAccessToken()).toBeNull();

    postSpy.mockRestore();
  });

  it('prevents infinite retry loop if replayed request also returns 401', async () => {
    const authFailureSpy = vi.fn();
    setOnAuthFailure(authFailureSpy);

    const alreadyRetriedRequest = {
      url: '/slots',
      headers: { Authorization: 'Bearer some-token' },
      _retry: true, // Already retried!
    };

    const error401 = {
      config: alreadyRetriedRequest,
      response: { status: 401, data: { detail: 'Permanent 401' } },
    };

    const postSpy = vi.spyOn(axios, 'post');
    const responseInterceptor = (apiClient.interceptors.response as any).handlers[0].rejected;

    await expect(responseInterceptor(error401)).rejects.toBeInstanceOf(ApiError);
    // Must NOT call refresh endpoint again
    expect(postSpy).not.toHaveBeenCalled();
    expect(authFailureSpy).toHaveBeenCalledTimes(1);

    postSpy.mockRestore();
  });
});
