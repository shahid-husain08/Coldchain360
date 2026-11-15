import React from 'react';
import { describe, it, expect, vi, beforeEach } from 'vitest';
import { render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { AuthProvider, useAuth } from '../context/AuthContext';
import { authApi } from '../api/authApi';
import { getAccessToken, setAccessToken } from '../api/client';
import { UserProfile } from '../types/auth';

const mockProfile: UserProfile = {
  id: 'user-uuid-123',
  organization_id: 'org-uuid-456',
  email: 'manager@coldchain.com',
  full_name: 'John Manager',
  role: 'WAREHOUSE_MANAGER',
  is_active: true,
  created_at: '2026-03-01T00:00:00Z',
  customer_id: null,
};

const TestConsumer: React.FC = () => {
  const { user, isAuthenticated, isLoading, error, login, logout } = useAuth();

  if (isLoading) {
    return <div data-testid="loading">Loading session...</div>;
  }

  return (
    <div>
      <div data-testid="auth-status">{isAuthenticated ? 'AUTHENTICATED' : 'ANONYMOUS'}</div>
      {user && (
        <div data-testid="user-info">
          <span>{user.email}</span>
          <span>{user.role}</span>
        </div>
      )}
      {error && <div data-testid="error-message">{error}</div>}
      <button
        onClick={() =>
          login({
            organization_code: 'ORG001',
            email: 'manager@coldchain.com',
            password: 'CorrectPassword123!',
          }).catch(() => {})
        }
      >
        Trigger Login
      </button>
      <button onClick={logout}>Trigger Logout</button>
    </div>
  );
};

describe('Real Authentication Flow (AuthContext.tsx)', () => {
  beforeEach(() => {
    setAccessToken(null);
    vi.restoreAllMocks();
  });

  it('restores session on startup if HttpOnly refresh cookie is valid', async () => {
    vi.spyOn(authApi, 'refresh').mockResolvedValueOnce({
      access_token: 'fresh-jwt-token-restore',
      token_type: 'bearer',
      expires_in: 900,
    });
    vi.spyOn(authApi, 'getMe').mockResolvedValueOnce(mockProfile);

    render(
      <AuthProvider>
        <TestConsumer />
      </AuthProvider>
    );

    // Initial loading
    expect(screen.getByTestId('loading')).toBeInTheDocument();

    await waitFor(() => {
      expect(screen.getByTestId('auth-status')).toHaveTextContent('AUTHENTICATED');
    });

    expect(screen.getByTestId('user-info')).toHaveTextContent('manager@coldchain.com');
    expect(screen.getByTestId('user-info')).toHaveTextContent('WAREHOUSE_MANAGER');
    expect(getAccessToken()).toBe('fresh-jwt-token-restore');
  });

  it('remains unauthenticated if initial refresh returns 401 (no active cookie)', async () => {
    vi.spyOn(authApi, 'refresh').mockRejectedValueOnce(new Error('No refresh token'));

    render(
      <AuthProvider>
        <TestConsumer />
      </AuthProvider>
    );

    await waitFor(() => {
      expect(screen.getByTestId('auth-status')).toHaveTextContent('ANONYMOUS');
    });

    expect(screen.queryByTestId('user-info')).not.toBeInTheDocument();
    expect(getAccessToken()).toBeNull();
  });

  it('authenticates user upon successful login credentials submission', async () => {
    // Initial mount fails refresh (no active session)
    vi.spyOn(authApi, 'refresh').mockRejectedValueOnce(new Error('No session'));

    const loginSpy = vi.spyOn(authApi, 'login').mockResolvedValueOnce({
      access_token: 'login-jwt-access-token',
      token_type: 'bearer',
      expires_in: 900,
    });
    const getMeSpy = vi.spyOn(authApi, 'getMe').mockResolvedValueOnce(mockProfile);

    const user = userEvent.setup();

    render(
      <AuthProvider>
        <TestConsumer />
      </AuthProvider>
    );

    await waitFor(() => {
      expect(screen.getByTestId('auth-status')).toHaveTextContent('ANONYMOUS');
    });

    // Click Login
    await user.click(screen.getByText('Trigger Login'));

    await waitFor(() => {
      expect(screen.getByTestId('auth-status')).toHaveTextContent('AUTHENTICATED');
    });

    expect(loginSpy).toHaveBeenCalledWith({
      organization_code: 'ORG001',
      email: 'manager@coldchain.com',
      password: 'CorrectPassword123!',
    });
    expect(getMeSpy).toHaveBeenCalled();
    expect(getAccessToken()).toBe('login-jwt-access-token');
  });

  it('handles invalid login credentials and displays error without saving token', async () => {
    vi.spyOn(authApi, 'refresh').mockRejectedValueOnce(new Error('No session'));
    vi.spyOn(authApi, 'login').mockRejectedValueOnce(
      new Error('Invalid organization, email, or password.')
    );

    const user = userEvent.setup();

    render(
      <AuthProvider>
        <TestConsumer />
      </AuthProvider>
    );

    await waitFor(() => {
      expect(screen.getByTestId('auth-status')).toHaveTextContent('ANONYMOUS');
    });

    await user.click(screen.getByText('Trigger Login'));

    await waitFor(() => {
      expect(screen.getByTestId('error-message')).toHaveTextContent(
        'Invalid organization, email, or password.'
      );
    });

    expect(screen.getByTestId('auth-status')).toHaveTextContent('ANONYMOUS');
    expect(getAccessToken()).toBeNull();
  });

  it('revokes session on server and cleans up in-memory token on logout', async () => {
    // Start authenticated
    vi.spyOn(authApi, 'refresh').mockResolvedValueOnce({
      access_token: 'active-jwt-token',
      token_type: 'bearer',
      expires_in: 900,
    });
    vi.spyOn(authApi, 'getMe').mockResolvedValueOnce(mockProfile);
    const logoutSpy = vi.spyOn(authApi, 'logout').mockResolvedValueOnce({
      message: 'Successfully logged out.',
    });

    const user = userEvent.setup();

    render(
      <AuthProvider>
        <TestConsumer />
      </AuthProvider>
    );

    await waitFor(() => {
      expect(screen.getByTestId('auth-status')).toHaveTextContent('AUTHENTICATED');
    });

    await user.click(screen.getByText('Trigger Logout'));

    await waitFor(() => {
      expect(screen.getByTestId('auth-status')).toHaveTextContent('ANONYMOUS');
    });

    expect(logoutSpy).toHaveBeenCalled();
    expect(getAccessToken()).toBeNull();
  });
});
