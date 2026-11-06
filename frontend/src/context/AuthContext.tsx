import React, { createContext, useContext, useState } from 'react';

export type UserRole = 'OWNER' | 'WAREHOUSE_MANAGER' | 'STAFF' | 'CUSTOMER';

export interface UserProfile {
  id: string;
  organization_id: string;
  email: string;
  full_name: string;
  role: UserRole;
  is_active: boolean;
}

interface AuthContextType {
  user: UserProfile | null;
  token: string | null;
  role: UserRole;
  isStaff: boolean;
  isCustomer: boolean;
  setToken: (token: string | null) => void;
  setUser: (user: UserProfile | null) => void;
  switchSimulatedRole: (role: UserRole) => void;
}

const DEFAULT_STAFF_USER: UserProfile = {
  id: '00000000-0000-0000-0000-000000000001',
  organization_id: '00000000-0000-0000-0000-000000000001',
  email: 'staff@coldchain360.internal',
  full_name: 'Operational Staff (Simulated)',
  role: 'STAFF',
  is_active: true,
};

const DEFAULT_CUSTOMER_USER: UserProfile = {
  id: '00000000-0000-0000-0000-000000000002',
  organization_id: '00000000-0000-0000-0000-000000000001',
  email: 'customer@coldchain360.internal',
  full_name: 'AgriCorp Customer (Simulated)',
  role: 'CUSTOMER',
  is_active: true,
};

const AuthContext = createContext<AuthContextType | undefined>(undefined);

export const AuthProvider: React.FC<{ children: React.ReactNode }> = ({ children }) => {
  const [token, setTokenState] = useState<string | null>(() => {
    return localStorage.getItem('cc360_auth_token') || null;
  });

  const [user, setUserState] = useState<UserProfile | null>(() => {
    const saved = localStorage.getItem('cc360_auth_user');
    if (saved) {
      try {
        return JSON.parse(saved);
      } catch {
        // fallback
      }
    }
    return DEFAULT_STAFF_USER;
  });

  const setToken = (newToken: string | null) => {
    setTokenState(newToken);
    if (newToken) {
      localStorage.setItem('cc360_auth_token', newToken);
    } else {
      localStorage.removeItem('cc360_auth_token');
    }
  };

  const setUser = (newUser: UserProfile | null) => {
    setUserState(newUser);
    if (newUser) {
      localStorage.setItem('cc360_auth_user', JSON.stringify(newUser));
    } else {
      localStorage.removeItem('cc360_auth_user');
    }
  };

  const switchSimulatedRole = (newRole: UserRole) => {
    if (newRole === 'CUSTOMER') {
      setUser(DEFAULT_CUSTOMER_USER);
    } else if (newRole === 'OWNER') {
      setUser({
        ...DEFAULT_STAFF_USER,
        role: 'OWNER',
        full_name: 'Tenant Owner (Simulated)',
        email: 'owner@coldchain360.internal',
      });
    } else if (newRole === 'WAREHOUSE_MANAGER') {
      setUser({
        ...DEFAULT_STAFF_USER,
        role: 'WAREHOUSE_MANAGER',
        full_name: 'Warehouse Manager (Simulated)',
        email: 'manager@coldchain360.internal',
      });
    } else {
      setUser(DEFAULT_STAFF_USER);
    }
  };

  const role = user?.role || 'STAFF';
  const isStaff = role === 'OWNER' || role === 'WAREHOUSE_MANAGER' || role === 'STAFF';
  const isCustomer = role === 'CUSTOMER';

  return (
    <AuthContext.Provider
      value={{
        user,
        token,
        role,
        isStaff,
        isCustomer,
        setToken,
        setUser,
        switchSimulatedRole,
      }}
    >
      {children}
    </AuthContext.Provider>
  );
};

export const useAuth = (): AuthContextType => {
  const context = useContext(AuthContext);
  if (!context) {
    throw new Error('useAuth must be used within an AuthProvider');
  }
  return context;
};
