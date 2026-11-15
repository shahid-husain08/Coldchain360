import { describe, it, expect, vi, beforeEach } from 'vitest';
import { render, screen, fireEvent } from '@testing-library/react';
import { MemoryRouter, Routes, Route } from 'react-router-dom';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import * as AuthContextModule from '../context/AuthContext';
import { customerApi } from '../api/customerApi';
import { CustomerListPage } from '../pages/customers/CustomerListPage';
import { CustomerDetailPage } from '../pages/customers/CustomerDetailPage';
import { CustomerFormModal } from '../components/customers/CustomerFormModal';
import { CustomerBillingProfileModal } from '../components/customers/CustomerBillingProfileModal';
import { ToastProvider } from '../components/common/Toast';
import { Customer, CustomerBillingProfile } from '../types/customer';

const createTestQueryClient = () =>
  new QueryClient({
    defaultOptions: {
      queries: { retry: false },
      mutations: { retry: false },
    },
  });

const mockCustomers: Customer[] = [
  {
    id: 'cust-1',
    organization_id: 'org-1',
    code: 'CUST-0001',
    name: 'Balasaheb Agro Produce',
    customer_type: 'FARMER',
    phone: '+919822012345',
    alternate_phone: '+919822099999',
    email: 'balasaheb@farmer.in',
    address: 'Gat No 124, Pimpalgaon Baswant',
    village: 'Pimpalgaon',
    taluka: 'Niphad',
    district: 'Nashik',
    state: 'Maharashtra',
    pincode: '422209',
    tax_id: 'AAGCB1234F',
    notes: 'Premium table grapes depositor. Requires pre-cooling inspection.',
    is_active: true,
    created_at: '2026-01-10T00:00:00Z',
    updated_at: '2026-01-10T00:00:00Z',
  },
  {
    id: 'cust-2',
    organization_id: 'org-1',
    code: 'CUST-0002',
    name: 'Sahyadri Fresh Logistics Ltd',
    customer_type: 'BUSINESS',
    phone: '+919823055555',
    alternate_phone: null,
    email: 'ops@sahyadrifresh.com',
    address: 'Plot 15, Vinchur Wine Park',
    village: 'Vinchur',
    taluka: 'Yeola',
    district: 'Nashik',
    state: 'Maharashtra',
    pincode: '422305',
    tax_id: '27AABCS1234F1Z1',
    notes: 'Export packing unit',
    is_active: true,
    created_at: '2026-01-12T00:00:00Z',
    updated_at: '2026-01-12T00:00:00Z',
  },
];

const mockBillingProfile: CustomerBillingProfile = {
  id: 'bp-1',
  customer_id: 'cust-1',
  name: 'Balasaheb Agro Produce',
  code: 'CUST-0001',
  customer_type: 'FARMER',
  legal_name: 'Balasaheb Kisan Agro FPO',
  trade_name: 'Balasaheb Fresh Produce',
  gstin: '27AAGCB1234F1Z5',
  pan: 'AAGCB1234F',
  state_code: '27',
  billing_address: 'Gat No 124, Pimpalgaon Baswant, Nashik 422209',
  billing_contact_name: 'Suresh Patil',
  billing_contact_phone: '+919822012345',
  billing_contact_email: 'accounts@farmer.in',
  credit_period_days: 15,
  updated_at: '2026-01-15T00:00:00Z',
};

const createMockAuth = (role: AuthContextModule.UserRole = 'OWNER'): AuthContextModule.AuthContextType => ({
  user: {
    id: 'user-1',
    organization_id: 'org-1',
    email: 'admin@coldchain.com',
    full_name: 'Admin User',
    role,
    is_active: true,
    created_at: '2026-01-01T00:00:00Z',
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

describe('Customer Management UI', () => {
  beforeEach(() => {
    vi.restoreAllMocks();
  });

  it('renders customer directory table with customers and types', async () => {
    vi.spyOn(AuthContextModule, 'useAuth').mockReturnValue(createMockAuth('OWNER'));
    vi.spyOn(customerApi, 'getCustomers').mockResolvedValue({
      items: mockCustomers,
      total: 2,
      limit: 15,
      offset: 0,
    });

    const queryClient = createTestQueryClient();
    render(
      <QueryClientProvider client={queryClient}>
        <ToastProvider>
          <MemoryRouter initialEntries={['/customers']}>
            <CustomerListPage />
          </MemoryRouter>
        </ToastProvider>
      </QueryClientProvider>
    );

    expect(await screen.findByText('Balasaheb Agro Produce')).toBeInTheDocument();
    expect(screen.getByText('CUST-0001')).toBeInTheDocument();
    expect(screen.getByText('Sahyadri Fresh Logistics Ltd')).toBeInTheDocument();
    expect(screen.getByText('CUST-0002')).toBeInTheDocument();
    expect(screen.getByText('FARMER')).toBeInTheDocument();
    expect(screen.getByText('BUSINESS')).toBeInTheDocument();
  });

  it('hides "Register Customer" button for STAFF and shows for OWNER', async () => {
    vi.spyOn(AuthContextModule, 'useAuth').mockReturnValue(createMockAuth('STAFF'));
    vi.spyOn(customerApi, 'getCustomers').mockResolvedValue({
      items: mockCustomers,
      total: 2,
      limit: 15,
      offset: 0,
    });

    const queryClient = createTestQueryClient();
    const { unmount } = render(
      <QueryClientProvider client={queryClient}>
        <ToastProvider>
          <MemoryRouter initialEntries={['/customers']}>
            <CustomerListPage />
          </MemoryRouter>
        </ToastProvider>
      </QueryClientProvider>
    );

    await screen.findByText('Balasaheb Agro Produce');
    expect(screen.queryByRole('button', { name: /register customer/i })).not.toBeInTheDocument();
    unmount();

    vi.spyOn(AuthContextModule, 'useAuth').mockReturnValue(createMockAuth('OWNER'));
    const queryClient2 = createTestQueryClient();
    render(
      <QueryClientProvider client={queryClient2}>
        <ToastProvider>
          <MemoryRouter initialEntries={['/customers']}>
            <CustomerListPage />
          </MemoryRouter>
        </ToastProvider>
      </QueryClientProvider>
    );

    await screen.findByText('Balasaheb Agro Produce');
    expect(screen.getByRole('button', { name: /register customer/i })).toBeInTheDocument();
  });

  it('validates CustomerFormModal required fields and min phone length', async () => {
    const queryClient = createTestQueryClient();
    render(
      <QueryClientProvider client={queryClient}>
        <ToastProvider>
          <CustomerFormModal isOpen={true} onClose={vi.fn()} />
        </ToastProvider>
      </QueryClientProvider>
    );

    const submitBtn = screen.getByRole('button', { name: /register customer/i });
    fireEvent.click(submitBtn);

    expect(await screen.findByText(/customer name is required/i)).toBeInTheDocument();
    expect(screen.getByText(/phone number must have at least 7 digits/i)).toBeInTheDocument();
  });

  it('renders CustomerDetailPage with demographic and billing profile information', async () => {
    vi.spyOn(AuthContextModule, 'useAuth').mockReturnValue(createMockAuth('OWNER'));
    vi.spyOn(customerApi, 'getCustomer').mockResolvedValue(mockCustomers[0]);
    vi.spyOn(customerApi, 'getBillingProfile').mockResolvedValue(mockBillingProfile);

    const queryClient = createTestQueryClient();
    render(
      <QueryClientProvider client={queryClient}>
        <ToastProvider>
          <MemoryRouter initialEntries={['/customers/cust-1']}>
            <Routes>
              <Route path="/customers/:customerId" element={<CustomerDetailPage />} />
            </Routes>
          </MemoryRouter>
        </ToastProvider>
      </QueryClientProvider>
    );

    expect(await screen.findByRole('heading', { name: 'Balasaheb Agro Produce', level: 1 })).toBeInTheDocument();
    expect(screen.getAllByText('+919822012345').length).toBeGreaterThanOrEqual(1);
    expect(screen.getByText('Pimpalgaon')).toBeInTheDocument();

    // Billing profile card
    expect(screen.getByText('Balasaheb Kisan Agro FPO')).toBeInTheDocument();
    expect(screen.getByText('27AAGCB1234F1Z5')).toBeInTheDocument();
    expect(screen.getByText('15 Days')).toBeInTheDocument();
  });

  it('validates CustomerBillingProfileModal GSTIN and PAN format', async () => {
    const queryClient = createTestQueryClient();
    render(
      <QueryClientProvider client={queryClient}>
        <ToastProvider>
          <CustomerBillingProfileModal
            isOpen={true}
            onClose={vi.fn()}
            customerId="cust-1"
            customerName="Balasaheb Agro Produce"
          />
        </ToastProvider>
      </QueryClientProvider>
    );

    const gstinInput = screen.getByLabelText(/gstin/i);
    const panInput = screen.getByLabelText(/pan/i);

    fireEvent.change(gstinInput, { target: { value: '27ABCDE1234F199' } });
    fireEvent.change(panInput, { target: { value: 'BAD_PAN' } });

    const submitBtn = screen.getByRole('button', { name: /update billing profile/i });
    fireEvent.click(submitBtn);

    expect(await screen.findByText(/invalid gstin format/i)).toBeInTheDocument();
    expect(screen.getByText(/invalid pan format/i)).toBeInTheDocument();
  });

  it('opens and cancels deactivation confirmation dialog safely', async () => {
    vi.spyOn(AuthContextModule, 'useAuth').mockReturnValue(createMockAuth('OWNER'));
    vi.spyOn(customerApi, 'getCustomer').mockResolvedValue(mockCustomers[0]);
    vi.spyOn(customerApi, 'getBillingProfile').mockResolvedValue(mockBillingProfile);

    const queryClient = createTestQueryClient();
    render(
      <QueryClientProvider client={queryClient}>
        <ToastProvider>
          <MemoryRouter initialEntries={['/customers/cust-1']}>
            <Routes>
              <Route path="/customers/:customerId" element={<CustomerDetailPage />} />
            </Routes>
          </MemoryRouter>
        </ToastProvider>
      </QueryClientProvider>
    );

    expect(await screen.findByRole('heading', { name: 'Balasaheb Agro Produce', level: 1 })).toBeInTheDocument();

    const deactivateBtn = screen.getByRole('button', { name: /deactivate/i });
    fireEvent.click(deactivateBtn);

    expect(screen.getByText(/deactivate balasaheb agro produce\?/i)).toBeInTheDocument();

    const cancelBtn = screen.getByRole('button', { name: /keep active/i });
    fireEvent.click(cancelBtn);

    expect(screen.queryByText(/deactivate balasaheb agro produce\?/i)).not.toBeInTheDocument();
  });
});
