import { describe, it, expect, vi, beforeEach } from 'vitest';
import { render, screen, fireEvent, waitFor } from '@testing-library/react';
import { MemoryRouter, Routes, Route } from 'react-router-dom';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import * as AuthContextModule from '../context/AuthContext';
import { UserProfile } from '../types/auth';
import { portalApi } from '../api/portalApi';
import { PortalLayout } from '../components/layout/PortalLayout';
import { ProtectedRoute } from '../components/layout/ProtectedRoute';
import { RoleGuard } from '../components/layout/RoleGuard';
import {
  PortalOverviewPage,
  PortalStockPage,
  PortalBookingsPage,
} from '../pages/portal';
import {
  CustomerDashboardResponse,
  CustomerStockItem,
  BatchAgeingItem,
  BookingReportItem,
} from '../types/portal';

const createTestQueryClient = () =>
  new QueryClient({
    defaultOptions: {
      queries: { retry: false },
      mutations: { retry: false },
    },
  });

// Mock Customer User
const mockCustomerUser: UserProfile = {
  id: 'user-cust-1',
  organization_id: 'org-test-1',
  email: 'customer@coldchain360.demo',
  full_name: 'Nashik Agro Farmer',
  role: 'CUSTOMER',
  is_active: true,
  customer_id: 'cust-demo-1',
  created_at: '2026-01-01T00:00:00Z',
};

// Mock Dashboard Summary (strictly matching CustomerDashboardResponse schema)
const mockDashboardData: CustomerDashboardResponse = {
  customer_id: 'cust-demo-1',
  customer_name: 'Nashik Agro FPO',
  customer_code: 'CUST-0001',
  customer_type: 'FARMER',
  as_of: '2026-11-09T08:00:00Z',
  physical_stock: [
    { unit: 'BAGS', quantity: '500.00', batch_count: 2 },
    { unit: 'CRATES', quantity: '200.00', batch_count: 1 },
  ],
  active_batches_count: 3,
  booking_counts: {
    pending: 1,
    confirmed: 2,
    partially_received: 0,
    completed: 4,
    cancelled: 0,
  },
  recent_activity: [
    {
      id: 'act-1',
      activity_type: 'INWARD',
      reference_number: 'BAT-2026-001',
      timestamp: '2026-11-09T07:30:00Z',
      commodity: 'Potato',
      quantity: '300.00',
      unit: 'BAGS',
      status: 'APPROVED',
    },
  ],
};

// Mock Active Stock Items (strictly matching CustomerStockItem schema)
const mockStockItems: CustomerStockItem[] = [
  {
    customer_id: 'cust-demo-1',
    customer_name: 'Nashik Agro FPO',
    customer_code: 'CUST-0001',
    customer_type: 'FARMER',
    batch_id: 'batch-1',
    batch_number: 'BAT-POT-001',
    commodity: 'Potato',
    variety: 'Kufri Jyoti',
    grade: 'A',
    warehouse_name: 'Ambad Central Facility',
    slot_codes: null, // slot topology masked to null
    original_quantity: '500.00',
    current_quantity: '450.00',
    unit: 'BAGS',
    received_date: '2026-10-15',
    days_in_storage: 25,
    status: 'ACTIVE',
  },
];

// Mock Batch Ageing Items (strictly matching BatchAgeingItem schema)
const mockAgeingItems: BatchAgeingItem[] = [
  {
    customer_id: 'cust-demo-1',
    customer_name: 'Nashik Agro FPO',
    customer_code: 'CUST-0001',
    batch_id: 'batch-1',
    batch_number: 'BAT-POT-001',
    commodity: 'Potato',
    variety: 'Kufri Jyoti',
    grade: 'A',
    warehouse_name: 'Ambad Central Facility',
    current_quantity: '450.00',
    unit: 'BAGS',
    received_date: '2026-10-15',
    days_in_storage: 25,
    ageing_bracket: '0-30',
    status: 'ACTIVE',
  },
];

// Mock Bookings (strictly matching BookingReportItem schema)
const mockBookings: BookingReportItem[] = [
  {
    booking_id: 'bk-1',
    booking_number: 'BK-2026-0010',
    booking_date: '2026-11-01',
    expected_arrival_date: '2026-11-15',
    expires_at: '2026-11-20T23:59:59Z',
    status: 'CONFIRMED',
    customer_id: 'cust-demo-1',
    customer_name: 'Nashik Agro FPO',
    customer_code: 'CUST-0001',
    warehouse_id: 'wh-1',
    warehouse_name: 'Ambad Central Facility',
    commodity: 'Potato',
    variety: 'Kufri Jyoti',
    requested_quantity: '600.00',
    received_quantity: '0.00',
    allocated_reserved_quantity: '600.00',
    allocated_received_quantity: '0.00',
    allocated_remaining_reserved_quantity: '600.00',
    capacity_unit: 'BAGS',
    allocated_slots_count: 2,
    is_active_reservation: true,
  },
];

const setupAuthMock = (user: UserProfile | null = mockCustomerUser) => {
  vi.spyOn(AuthContextModule, 'useAuth').mockReturnValue({
    user,
    isAuthenticated: !!user,
    isLoading: false,
    error: null,
    role: user?.role ?? null,
    isCustomer: user?.role === 'CUSTOMER',
    token: 'mock-jwt-token',
    login: vi.fn(),
    logout: vi.fn(),
    refreshSession: vi.fn().mockResolvedValue(true),
    clearError: vi.fn(),
  });
};

describe('Phase 5A.5 Part 1: Portal Layout, Dashboard, My Stock, My Bookings', () => {
  let queryClient: QueryClient;

  beforeEach(() => {
    vi.clearAllMocks();
    queryClient = createTestQueryClient();
    setupAuthMock();

    // Default API Mocks
    vi.spyOn(portalApi, 'getDashboardSummary').mockResolvedValue(mockDashboardData);
    vi.spyOn(portalApi, 'getCustomerStock').mockResolvedValue({
      items: mockStockItems,
      total: 1,
      limit: 50,
      offset: 0,
    });
    vi.spyOn(portalApi, 'getBatchAgeing').mockResolvedValue({
      items: mockAgeingItems,
      total: 1,
      limit: 50,
      offset: 0,
    });
    vi.spyOn(portalApi, 'getCustomerBookings').mockResolvedValue({
      items: mockBookings,
      total: 1,
      limit: 50,
      offset: 0,
    });
  });

  // ==========================================================================
  // 1. Portal Layout & Navigation Scope
  // ==========================================================================
  it('renders Portal Layout with only supported Part 1 navigation links and customer badge', () => {
    render(
      <QueryClientProvider client={queryClient}>
        <MemoryRouter initialEntries={['/portal']}>
          <Routes>
            <Route path="/portal" element={<PortalLayout />}>
              <Route index element={<div>Dashboard Content</div>} />
            </Route>
          </Routes>
        </MemoryRouter>
      </QueryClientProvider>
    );

    // Verify supported nav links are present
    expect(screen.getAllByText('Portal Overview').length).toBeGreaterThanOrEqual(1);
    expect(screen.getAllByText('My Produce Stock').length).toBeGreaterThanOrEqual(1);
    expect(screen.getAllByText('My Bookings').length).toBeGreaterThanOrEqual(1);
    expect(screen.getAllByText('Invoices & Credits').length).toBeGreaterThanOrEqual(1);
    expect(screen.getAllByText('Payments & Receipts').length).toBeGreaterThanOrEqual(1);
    expect(screen.getAllByText('Account Statement').length).toBeGreaterThanOrEqual(1);

    // Verify Customer Role badge and user profile are rendered
    expect(screen.getAllByText('CUSTOMER').length).toBeGreaterThanOrEqual(1);
    expect(screen.getAllByText('Nashik Agro Farmer').length).toBeGreaterThanOrEqual(1);
    expect(screen.getAllByText('customer@coldchain360.demo').length).toBeGreaterThanOrEqual(1);
  });

  // ==========================================================================
  // 2. Route Protection & Role Isolation
  // ==========================================================================
  it('redirects CUSTOMER users attempting to access internal warehouse routes to portal', () => {
    render(
      <QueryClientProvider client={queryClient}>
        <MemoryRouter initialEntries={['/warehouses']}>
          <Routes>
            <Route
              path="/warehouses"
              element={
                <ProtectedRoute>
                  <RoleGuard allowedRoles={['OWNER', 'WAREHOUSE_MANAGER', 'STAFF']}>
                    <div>Internal Warehouse Management Page</div>
                  </RoleGuard>
                </ProtectedRoute>
              }
            />
            <Route path="/portal" element={<div>Customer Portal Home</div>} />
          </Routes>
        </MemoryRouter>
      </QueryClientProvider>
    );

    expect(screen.getByText('Customer Portal Home')).toBeInTheDocument();
    expect(screen.queryByText('Internal Warehouse Management Page')).not.toBeInTheDocument();
  });

  // ==========================================================================
  // 3. Customer Dashboard (/api/v1/dashboard/customer-summary)
  // ==========================================================================
  it('renders Customer Dashboard with verified response fields without inventing unreturned fields', async () => {
    render(
      <QueryClientProvider client={queryClient}>
        <MemoryRouter>
          <PortalOverviewPage />
        </MemoryRouter>
      </QueryClientProvider>
    );

    expect(screen.getByText('Customer Portal Overview')).toBeInTheDocument();

    // Verify Customer Code and Type load once query resolves
    await waitFor(() => {
      expect(screen.getByText('CUST-0001')).toBeInTheDocument();
      expect(screen.getByText('FARMER')).toBeInTheDocument();
      expect(screen.getByText('500.00 BAGS • 200.00 CRATES')).toBeInTheDocument();
      expect(screen.getByText('3 active produce lot(s)')).toBeInTheDocument();
    });

    // Verify Active Reservations and Batches
    expect(screen.getAllByText('3').length).toBeGreaterThanOrEqual(2); // 3 reservations and 3 active batches
    expect(screen.getByText('2 confirmed holds')).toBeInTheDocument();

    // Verify Stock by Unit breakdown card
    expect(screen.getByText('Stock by Produce Unit')).toBeInTheDocument();
    expect(screen.getByText('2 distinct lot(s) in chamber')).toBeInTheDocument();
    expect(screen.getByText('1 distinct lot(s) in chamber')).toBeInTheDocument();

    // Verify Space Reservation Pipeline counts
    expect(screen.getByText('Space Reservation Pipeline')).toBeInTheDocument();
    expect(screen.getByText('Pending Review')).toBeInTheDocument();
    expect(screen.getByText('Confirmed Holds')).toBeInTheDocument();
    expect(screen.getByText('Completed Fulfillment')).toBeInTheDocument();

    // Verify Recent Produce Activity feed
    expect(screen.getByText('Recent Produce Activity')).toBeInTheDocument();
    expect(screen.getByText('BAT-2026-001')).toBeInTheDocument();
    expect(screen.getByText('Potato')).toBeInTheDocument();
    expect(screen.getByText('300.00 BAGS')).toBeInTheDocument();
  });

  // ==========================================================================
  // 4. My Stock Page (customer-stock & batch-ageing with slot masking)
  // ==========================================================================
  it('renders My Produce Stock with batch list, slot masking notice, and triggers CSV export', async () => {
    const exportStockSpy = vi.spyOn(portalApi, 'exportCustomerStockCsv').mockResolvedValue();

    render(
      <QueryClientProvider client={queryClient}>
        <MemoryRouter>
          <PortalStockPage />
        </MemoryRouter>
      </QueryClientProvider>
    );

    expect(screen.getByText('My Produce Stock')).toBeInTheDocument();

    // Verify Tab 1 Active Batches
    await waitFor(() => {
      expect(screen.getByText('BAT-POT-001')).toBeInTheDocument();
      expect(screen.getByText('Potato')).toBeInTheDocument();
      expect(screen.getByText(/Kufri Jyoti • Grade A/)).toBeInTheDocument();
      expect(screen.getByText('450.00 BAGS')).toBeInTheDocument();
      expect(screen.getByText('25 d')).toBeInTheDocument();
      expect(screen.getAllByText('ACTIVE').length).toBeGreaterThanOrEqual(1);
    });

    // Verify slot masking notice
    expect(
      screen.getByText('Internal storage slot coordinates are masked for facility confidentiality')
    ).toBeInTheDocument();

    // Export CSV
    const exportBtn = screen.getByRole('button', { name: /Export Stock CSV/i });
    fireEvent.click(exportBtn);
    expect(exportStockSpy).toHaveBeenCalled();
  });

  it('switches to Storage Ageing Analysis tab, renders brackets, and triggers ageing CSV export', async () => {
    const exportAgeingSpy = vi.spyOn(portalApi, 'exportBatchAgeingCsv').mockResolvedValue();

    render(
      <QueryClientProvider client={queryClient}>
        <MemoryRouter>
          <PortalStockPage />
        </MemoryRouter>
      </QueryClientProvider>
    );

    // Switch to Tab 2
    const ageingTabBtn = screen.getByRole('button', { name: /Storage Ageing Analysis/i });
    fireEvent.click(ageingTabBtn);

    // Verify Ageing Tab content
    await waitFor(() => {
      expect(screen.getAllByText('0-30 Days').length).toBeGreaterThanOrEqual(1);
      expect(screen.getByText('25 days')).toBeInTheDocument();
    });

    // Export Ageing CSV
    const exportAgeingBtn = screen.getByRole('button', { name: /Export Ageing CSV/i });
    fireEvent.click(exportAgeingBtn);
    expect(exportAgeingSpy).toHaveBeenCalled();
  });

  // ==========================================================================
  // 5. My Bookings Page (booking-history, reservation hold, and policy notice)
  // ==========================================================================
  it('renders My Space Bookings with reservation schedule, policy notice, and CSV export', async () => {
    const exportBookingsSpy = vi.spyOn(portalApi, 'exportCustomerBookingsCsv').mockResolvedValue();

    render(
      <QueryClientProvider client={queryClient}>
        <MemoryRouter>
          <PortalBookingsPage />
        </MemoryRouter>
      </QueryClientProvider>
    );

    expect(screen.getByText('My Space Bookings')).toBeInTheDocument();

    // Verify capacity reservation policy notice
    expect(screen.getByText(/Capacity Reservation Policy:/)).toBeInTheDocument();
    expect(
      screen.getByText(/Space bookings are reviewed and confirmed by warehouse administration/)
    ).toBeInTheDocument();

    // Verify reservation records
    await waitFor(() => {
      expect(screen.getByText('BK-2026-0010')).toBeInTheDocument();
      expect(screen.getByText('Ambad Central Facility')).toBeInTheDocument();
      expect(screen.getAllByText('600.00 BAGS').length).toBeGreaterThanOrEqual(1);
      expect(screen.getAllByText('CONFIRMED').length).toBeGreaterThanOrEqual(1);
      expect(screen.getByText('2026-11-15')).toBeInTheDocument();
    });

    // Export Bookings CSV
    const exportBtn = screen.getByRole('button', { name: /Export Bookings CSV/i });
    fireEvent.click(exportBtn);
    expect(exportBookingsSpy).toHaveBeenCalled();
  });
});
