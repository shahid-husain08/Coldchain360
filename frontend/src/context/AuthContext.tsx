import React, { createContext, useContext, useState, useEffect, useCallback, ReactNode } from 'react';
import { UserProfile, LoginCredentials, UserRole } from '../types/auth';
import { authApi } from '../api/authApi';
import { setAccessToken, getAccessToken, setOnAuthFailure } from '../api/client';

export type { UserRole };

export interface AuthContextType {
  user: UserProfile | null;
  isAuthenticated: boolean;
  isLoading: boolean;
  error: string | null;
  role: UserRole | null;
  isCustomer: boolean;
  token: string | null;
  login: (credentials: LoginCredentials) => Promise<UserProfile>;
  logout: () => Promise<void>;
  refreshSession: () => Promise<boolean>;
  clearError: () => void;
}

const AuthContext = createContext<AuthContextType | undefined>(undefined);

export interface AuthProviderProps {
  children: ReactNode;
}

export const AuthProvider: React.FC<AuthProviderProps> = ({ children }) => {
  const [user, setUser] = useState<UserProfile | null>(null);
  const [isLoading, setIsLoading] = useState<boolean>(true);
  const [error, setError] = useState<string | null>(null);

  const clearError = useCallback(() => setError(null), []);

  /**
   * Internal session teardown
   */
  const handleSessionTermination = useCallback(() => {
    setAccessToken(null);
    setUser(null);
  }, []);

  /**
   * Session restoration via HttpOnly refresh cookie on application startup
   */
  const refreshSession = useCallback(async (): Promise<boolean> => {
    try {
      const tokenRes = await authApi.refresh();
      setAccessToken(tokenRes.access_token);
      const profile = await authApi.getMe();
      setUser(profile);
      return true;
    } catch {
      handleSessionTermination();
      return false;
    }
  }, [handleSessionTermination]);

  // Hook API client authentication failure callback to clear in-memory user
  useEffect(() => {
    setOnAuthFailure(handleSessionTermination);
    return () => setOnAuthFailure(null);
  }, [handleSessionTermination]);

  // Initial startup session check
  useEffect(() => {
    let isMounted = true;

    const initializeAuth = async () => {
      try {
        await refreshSession();
      } catch {
        // Silently stay unauthenticated on initial mount if no refresh cookie is present
      } finally {
        if (isMounted) {
          setIsLoading(false);
        }
      }
    };

    initializeAuth();

    return () => {
      isMounted = false;
    };
  }, [refreshSession]);

  /**
   * User login
   */
  const login = useCallback(async (credentials: LoginCredentials): Promise<UserProfile> => {
    setIsLoading(true);
    setError(null);
    try {
      const tokenRes = await authApi.login(credentials);
      setAccessToken(tokenRes.access_token);
      const profile = await authApi.getMe();
      setUser(profile);
      return profile;
    } catch (err: unknown) {
      handleSessionTermination();
      const message = err instanceof Error ? err.message : 'Invalid credentials';
      setError(message);
      throw err;
    } finally {
      setIsLoading(false);
    }
  }, [handleSessionTermination]);

  /**
   * User logout
   */
  const logout = useCallback(async (): Promise<void> => {
    setIsLoading(true);
    try {
      await authApi.logout();
    } catch {
      // Even if the network call fails, we still purge in-memory credentials
    } finally {
      handleSessionTermination();
      setIsLoading(false);
    }
  }, [handleSessionTermination]);

  const value: AuthContextType = {
    user,
    isAuthenticated: !!user,
    isLoading,
    error,
    role: user?.role ?? null,
    isCustomer: user?.role === 'CUSTOMER',
    token: user ? getAccessToken() : null,
    login,
    logout,
    refreshSession,
    clearError,
  };

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
};

export const useAuth = (): AuthContextType => {
  const context = useContext(AuthContext);
  if (!context) {
    throw new Error('useAuth must be used within an AuthProvider');
  }
  return context;
};
