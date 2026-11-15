import { describe, it, expect, vi } from 'vitest';
import { render, screen } from '@testing-library/react';
import { MemoryRouter, Routes, Route } from 'react-router-dom';
import { ProtectedRoute } from '../components/layout/ProtectedRoute';
import { RoleGuard } from '../components/layout/RoleGuard';
import * as AuthContextModule from '../context/AuthContext';

const createMockAuthContext = (overrides?: Partial<AuthContextModule.AuthContextType>): AuthContextModule.AuthContextType => ({
  user: {
    id: 'user-1',
    organization_id: 'org-1',
    email: 'staff@coldchain.com',
    full_name: 'Staff Operator',
    role: 'STAFF',
    is_active: true,
    created_at: '2026-03-01T00:00:00Z',
    customer_id: null,
  },
  isAuthenticated: true,
  isLoading: false,
  error: null,
  role: 'STAFF',
  isCustomer: false,
  token: 'mock-token',
  login: vi.fn(),
  logout: vi.fn(),
  refreshSession: vi.fn(),
  clearError: vi.fn(),
  ...overrides,
});

describe('Route Protection & RBAC Guards (ProtectedRoute & RoleGuard)', () => {
  it('redirects unauthenticated users to /login and preserves destination', () => {
    vi.spyOn(AuthContextModule, 'useAuth').mockReturnValue(
      createMockAuthContext({
        user: null,
        isAuthenticated: false,
        role: null,
      })
    );

    render(
      <MemoryRouter initialEntries={['/dashboard']}>
        <Routes>
          <Route path="/login" element={<div>LOGIN_PAGE</div>} />
          <Route element={<ProtectedRoute />}>
            <Route path="/dashboard" element={<div>DASHBOARD_CONTENT</div>} />
          </Route>
        </Routes>
      </MemoryRouter>
    );

    expect(screen.getByText('LOGIN_PAGE')).toBeInTheDocument();
    expect(screen.queryByText('DASHBOARD_CONTENT')).not.toBeInTheDocument();
  });

  it('allows authenticated users through ProtectedRoute', () => {
    vi.spyOn(AuthContextModule, 'useAuth').mockReturnValue(
      createMockAuthContext({
        isAuthenticated: true,
        role: 'STAFF',
      })
    );

    render(
      <MemoryRouter initialEntries={['/dashboard']}>
        <Routes>
          <Route path="/login" element={<div>LOGIN_PAGE</div>} />
          <Route element={<ProtectedRoute />}>
            <Route path="/dashboard" element={<div>DASHBOARD_CONTENT</div>} />
          </Route>
        </Routes>
      </MemoryRouter>
    );

    expect(screen.getByText('DASHBOARD_CONTENT')).toBeInTheDocument();
  });

  it('allows authorized roles through RoleGuard', () => {
    vi.spyOn(AuthContextModule, 'useAuth').mockReturnValue(
      createMockAuthContext({
        isAuthenticated: true,
        role: 'WAREHOUSE_MANAGER',
      })
    );

    render(
      <MemoryRouter initialEntries={['/warehouses']}>
        <Routes>
          <Route
            element={<RoleGuard allowedRoles={['OWNER', 'WAREHOUSE_MANAGER']} />}
          >
            <Route path="/warehouses" element={<div>WAREHOUSES_PAGE</div>} />
          </Route>
          <Route path="/unauthorized" element={<div>UNAUTHORIZED</div>} />
        </Routes>
      </MemoryRouter>
    );

    expect(screen.getByText('WAREHOUSES_PAGE')).toBeInTheDocument();
  });

  it('redirects CUSTOMER users attempting to access operational routes directly to /portal', () => {
    vi.spyOn(AuthContextModule, 'useAuth').mockReturnValue(
      createMockAuthContext({
        isAuthenticated: true,
        role: 'CUSTOMER',
        isCustomer: true,
        user: {
          id: 'cust-user',
          organization_id: 'org-1',
          email: 'farmer@agri.com',
          full_name: 'Farmer John',
          role: 'CUSTOMER',
          is_active: true,
          created_at: '2026-03-01T00:00:00Z',
          customer_id: 'cust-record-1',
        },
      })
    );

    render(
      <MemoryRouter initialEntries={['/inward']}>
        <Routes>
          <Route
            element={<RoleGuard allowedRoles={['OWNER', 'WAREHOUSE_MANAGER', 'STAFF']} />}
          >
            <Route path="/inward" element={<div>INWARD_OPERATIONS</div>} />
          </Route>
          <Route path="/portal" element={<div>CUSTOMER_PORTAL_HOME</div>} />
          <Route path="/unauthorized" element={<div>UNAUTHORIZED</div>} />
        </Routes>
      </MemoryRouter>
    );

    expect(screen.getByText('CUSTOMER_PORTAL_HOME')).toBeInTheDocument();
    expect(screen.queryByText('INWARD_OPERATIONS')).not.toBeInTheDocument();
  });

  it('redirects unauthorized staff roles to /unauthorized page', () => {
    vi.spyOn(AuthContextModule, 'useAuth').mockReturnValue(
      createMockAuthContext({
        isAuthenticated: true,
        role: 'STAFF', // STAFF cannot access OWNER-only screens
      })
    );

    render(
      <MemoryRouter initialEntries={['/commercial/tariffs/new']}>
        <Routes>
          <Route
            element={<RoleGuard allowedRoles={['OWNER']} />}
          >
            <Route path="/commercial/tariffs/new" element={<div>OWNER_ONLY</div>} />
          </Route>
          <Route path="/unauthorized" element={<div>UNAUTHORIZED_PAGE</div>} />
        </Routes>
      </MemoryRouter>
    );

    expect(screen.getByText('UNAUTHORIZED_PAGE')).toBeInTheDocument();
    expect(screen.queryByText('OWNER_ONLY')).not.toBeInTheDocument();
  });
});
