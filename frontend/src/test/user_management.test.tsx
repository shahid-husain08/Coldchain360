import React from 'react';
import { describe, it, expect, vi, beforeEach } from 'vitest';
import { render, screen, fireEvent, waitFor } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import * as AuthContextModule from '../context/AuthContext';
import { userApi } from '../api/userApi';
import { UserManagementPage } from '../pages/users/UserManagementPage';
import { UserProfilePage } from '../pages/profile/UserProfilePage';
import { ToastProvider } from '../components/common/Toast';
import { UserListItem, UserListResponse } from '../types/user';

const createTestQueryClient = () =>
  new QueryClient({
    defaultOptions: {
      queries: { retry: false },
      mutations: { retry: false },
    },
  });

const mockUsers: UserListItem[] = [
  {
    id: 'user-owner-1',
    organization_id: 'org-tenant-1',
    email: 'owner@freshcold.com',
    full_name: 'Rajesh Sharma',
    role: 'OWNER',
    registration_id: 'CC360-USR-000001',
    is_active: true,
    created_at: '2026-03-01T10:00:00Z',
    customer_id: null,
  },
  {
    id: 'user-manager-2',
    organization_id: 'org-tenant-1',
    email: 'manager@freshcold.com',
    full_name: 'Anil Kumar',
    role: 'WAREHOUSE_MANAGER',
    registration_id: 'CC360-USR-000002',
    is_active: true,
    created_at: '2026-03-02T11:00:00Z',
    customer_id: null,
  },
  {
    id: 'user-staff-3',
    organization_id: 'org-tenant-1',
    email: 'staff@freshcold.com',
    full_name: 'Pooja Verma',
    role: 'STAFF',
    registration_id: 'CC360-USR-000003',
    is_active: false,
    created_at: '2026-03-03T12:00:00Z',
    customer_id: null,
  },
];

const mockUserResponse: UserListResponse = {
  items: mockUsers,
  total: 3,
  limit: 100,
  skip: 0,
};

const createMockAuth = (
  role: AuthContextModule.UserRole = 'OWNER',
  userId: string = 'user-owner-1'
): AuthContextModule.AuthContextType => ({
  user: {
    id: userId,
    organization_id: 'org-tenant-1',
    email: 'owner@freshcold.com',
    full_name: 'Rajesh Sharma',
    role,
    registration_id: 'CC360-USR-000001',
    is_active: true,
    created_at: '2026-03-01T10:00:00Z',
    customer_id: null,
  },
  isAuthenticated: true,
  isLoading: false,
  error: null,
  role,
  isCustomer: role === 'CUSTOMER',
  token: 'mock-token',
  login: vi.fn(),
  logout: vi.fn(),
  refreshSession: vi.fn(),
  clearError: vi.fn(),
});

describe('User Management and Registration UI', () => {
  beforeEach(() => {
    vi.restoreAllMocks();
    Object.assign(navigator, {
      clipboard: {
        writeText: vi.fn().mockImplementation(() => Promise.resolve()),
      },
    });
  });

  const renderWithProviders = (ui: React.ReactElement) => {
    const queryClient = createTestQueryClient();
    return render(
      <QueryClientProvider client={queryClient}>
        <ToastProvider>
          <MemoryRouter>{ui}</MemoryRouter>
        </ToastProvider>
      </QueryClientProvider>
    );
  };

  describe('UserManagementPage', () => {
    it('renders user directory table with Registration IDs, roles, and status', async () => {
      vi.spyOn(AuthContextModule, 'useAuth').mockReturnValue(createMockAuth('OWNER'));
      vi.spyOn(userApi, 'getUsers').mockResolvedValueOnce(mockUserResponse);

      renderWithProviders(<UserManagementPage />);

      expect(screen.getByText('User Management')).toBeInTheDocument();
      expect(
        await screen.findByText('CC360-USR-000001')
      ).toBeInTheDocument();
      expect(screen.getByText('CC360-USR-000002')).toBeInTheDocument();
      expect(screen.getByText('CC360-USR-000003')).toBeInTheDocument();

      expect(screen.getByText('Rajesh Sharma')).toBeInTheDocument();
      expect(screen.getByText('Anil Kumar')).toBeInTheDocument();
      expect(screen.getByText('Pooja Verma')).toBeInTheDocument();

      expect(screen.getByText('Current Session')).toBeInTheDocument();
      expect(screen.getByText('Deactivate')).toBeInTheDocument();
      expect(screen.getByText('Activate')).toBeInTheDocument();
    });

    it('filters users by search term and role dropdown', async () => {
      vi.spyOn(AuthContextModule, 'useAuth').mockReturnValue(createMockAuth('OWNER'));
      const getUsersSpy = vi.spyOn(userApi, 'getUsers').mockResolvedValue(mockUserResponse);

      renderWithProviders(<UserManagementPage />);

      const searchInput = screen.getByPlaceholderText(/Search by name, email, or Registration ID/i);
      fireEvent.change(searchInput, { target: { value: 'Anil' } });

      await waitFor(() => {
        expect(getUsersSpy).toHaveBeenCalledWith(
          expect.objectContaining({
            search: 'Anil',
          })
        );
      });
    });

    it('opens register modal, validates, and submits new user registration', async () => {
      vi.spyOn(AuthContextModule, 'useAuth').mockReturnValue(createMockAuth('OWNER'));
      vi.spyOn(userApi, 'getUsers').mockResolvedValue(mockUserResponse);
      const createSpy = vi.spyOn(userApi, 'createUser').mockResolvedValueOnce({
        id: 'new-user-4',
        organization_id: 'org-tenant-1',
        email: 'vikram@freshcold.com',
        full_name: 'Vikram Singh',
        role: 'STAFF',
        registration_id: 'CC360-USR-000004',
        is_active: true,
        created_at: '2026-03-04T12:00:00Z',
        customer_id: null,
      });

      renderWithProviders(<UserManagementPage />);

      const registerBtn = screen.getByRole('button', { name: /Register User/i });
      fireEvent.click(registerBtn);

      expect(screen.getByText('Register New User Account')).toBeInTheDocument();

      fireEvent.change(screen.getByPlaceholderText('e.g. Rajesh Kumar'), {
        target: { value: 'Vikram Singh' },
      });
      fireEvent.change(screen.getByPlaceholderText('e.g. rajesh@example.com'), {
        target: { value: 'vikram@freshcold.com' },
      });
      fireEvent.change(screen.getByPlaceholderText('Minimum 8 characters'), {
        target: { value: 'SecurePass123!' },
      });

      const submitBtn = screen.getByTestId('submit-register-user-btn');
      fireEvent.click(submitBtn);

      await waitFor(() => {
        expect(createSpy).toHaveBeenCalledWith({
          full_name: 'Vikram Singh',
          email: 'vikram@freshcold.com',
          password: 'SecurePass123!',
          role: 'STAFF',
          organization_id: undefined,
          customer_id: undefined,
        });
      });
    });

    it('opens confirm dialog and updates status when deactivating a user', async () => {
      vi.spyOn(AuthContextModule, 'useAuth').mockReturnValue(createMockAuth('OWNER'));
      vi.spyOn(userApi, 'getUsers').mockResolvedValue(mockUserResponse);
      const statusSpy = vi.spyOn(userApi, 'updateUserStatus').mockResolvedValueOnce({
        id: 'user-manager-2',
        organization_id: 'org-tenant-1',
        email: 'manager@freshcold.com',
        full_name: 'Anil Kumar',
        role: 'WAREHOUSE_MANAGER',
        registration_id: 'CC360-USR-000002',
        is_active: false,
        created_at: '2026-03-02T11:00:00Z',
        customer_id: null,
      });

      renderWithProviders(<UserManagementPage />);

      await screen.findByText('CC360-USR-000002');
      const deactivateBtn = screen.getByRole('button', { name: 'Deactivate' });
      fireEvent.click(deactivateBtn);

      expect(screen.getByText('Deactivate User Account')).toBeInTheDocument();

      const confirmBtn = screen.getByRole('button', { name: 'Deactivate Account' });
      fireEvent.click(confirmBtn);

      await waitFor(() => {
        expect(statusSpy).toHaveBeenCalledWith('user-manager-2', false);
      });
    });
  });

  describe('UserProfilePage', () => {
    it('displays permanent Registration ID and profile credentials', () => {
      vi.spyOn(AuthContextModule, 'useAuth').mockReturnValue(createMockAuth('OWNER'));

      renderWithProviders(<UserProfilePage />);

      expect(screen.getByText('Permanent Registration ID')).toBeInTheDocument();
      expect(screen.getByText('CC360-USR-000001')).toBeInTheDocument();
      expect(screen.getByText('Rajesh Sharma')).toBeInTheDocument();
      expect(screen.getByText('owner@freshcold.com')).toBeInTheDocument();
      expect(screen.getByText('Active & Authorized')).toBeInTheDocument();
      expect(screen.getByText(/Argon2id Salted Hash/i)).toBeInTheDocument();
    });

    it('copies Registration ID to clipboard on click', () => {
      vi.spyOn(AuthContextModule, 'useAuth').mockReturnValue(createMockAuth('OWNER'));

      renderWithProviders(<UserProfilePage />);

      const copyBtn = screen.getByTitle('Copy Registration ID');
      fireEvent.click(copyBtn);

      expect(navigator.clipboard.writeText).toHaveBeenCalledWith('CC360-USR-000001');
    });
  });
});
