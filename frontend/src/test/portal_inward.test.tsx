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
import { PortalInwardPage } from '../pages/portal/PortalInwardPage';
import { InwardHistoryItem, ReportEnvelope } from '../types/portal';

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

// Mock Inward Receipts Data
const mockInwardItems: InwardHistoryItem[] = [
  {
    grn_id: 'grn-uuid-1',
    grn_number: 'GRN-2026-0001',
    status: 'APPROVED',
    received_at: '2026-11-06T10:00:00Z',
    approved_at: '2026-11-06T10:30:00Z',
    customer_id: 'cust-demo-1',
    customer_name: 'Nashik Agro FPO Ltd',
    customer_code: 'CUST-0001',
    warehouse_id: 'wh-uuid-1',
    warehouse_name: 'Ambad Central Facility',
    booking_id: 'bk-uuid-1',
    booking_number: 'BK-2026-0010',
    vehicle_number: 'MH-15-EG-4521',
    driver_name: 'Prakash Patil',
    weighbridge_slip_number: 'WB-99120',
    gross_weight: '35000.00',
    tare_weight: '12000.00',
    net_weight: '23000.00',
    weight_unit: 'KG',
    total_produce_quantity: '460.00',
    produce_unit: 'BAGS',
    lines_count: 2,
    created_by_user_name: null, // masked for customer
    approved_by_user_name: null, // masked for customer
    notes: null, // masked for customer
  },
  {
    grn_id: 'grn-uuid-2',
    grn_number: 'GRN-2026-0002',
    status: 'DRAFT',
    received_at: '2026-11-08T14:15:00Z',
    approved_at: null,
    customer_id: 'cust-demo-1',
    customer_name: 'Nashik Agro FPO Ltd',
    customer_code: 'CUST-0001',
    warehouse_id: 'wh-uuid-1',
    warehouse_name: 'Ambad Central Facility',
    booking_id: null,
    booking_number: null,
    vehicle_number: 'MH-12-PQ-9081',
    driver_name: 'Ramesh Shinde',
    weighbridge_slip_number: 'WB-99155',
    gross_weight: '18500.00',
    tare_weight: '8200.00',
    net_weight: '10300.00',
    weight_unit: 'KG',
    total_produce_quantity: '200.00',
    produce_unit: 'CRATES',
    lines_count: 1,
    created_by_user_name: null,
    approved_by_user_name: null,
    notes: null,
  },
];

const mockInwardEnvelope: ReportEnvelope<InwardHistoryItem> = {
  items: mockInwardItems,
  total: 2,
  limit: 25,
  offset: 0,
};

describe('Phase 5A.5 Part 2 — Customer Inward History Portal', () => {
  let queryClient: QueryClient;

  beforeEach(() => {
    vi.clearAllMocks();
    queryClient = createTestQueryClient();

    // Mock useAuth to return customer user
    vi.spyOn(AuthContextModule, 'useAuth').mockReturnValue({
      user: mockCustomerUser,
      isAuthenticated: true,
      isLoading: false,
      error: null,
      role: 'CUSTOMER',
      isCustomer: true,
      token: 'mock-jwt-token',
      login: vi.fn(),
      logout: vi.fn(),
      refreshSession: vi.fn().mockResolvedValue(true),
      clearError: vi.fn(),
    });

    // Default mock API responses
    vi.spyOn(portalApi, 'getCustomerInward').mockResolvedValue(mockInwardEnvelope);
    vi.spyOn(portalApi, 'exportCustomerInwardCsv').mockResolvedValue(undefined);
  });

  const renderPortalInward = () => {
    return render(
      <QueryClientProvider client={queryClient}>
        <MemoryRouter initialEntries={['/portal/inward']}>
          <Routes>
            <Route path="/login" element={<div>Login Page</div>} />
            <Route
              path="/portal"
              element={
                <ProtectedRoute>
                  <RoleGuard allowedRoles={['CUSTOMER']}>
                    <PortalLayout />
                  </RoleGuard>
                </ProtectedRoute>
              }
            >
              <Route path="inward" element={<PortalInwardPage />} />
            </Route>
          </Routes>
        </MemoryRouter>
      </QueryClientProvider>
    );
  };

  it('1. Renders Inward History page, navigation link, invariant notice, and KPI summary cards', async () => {
    renderPortalInward();

    // Verify navigation item exists
    expect(screen.getAllByText('Inward History').length).toBeGreaterThanOrEqual(1);

    // Verify Page Header
    expect(screen.getByText('Inward Goods Receipt History')).toBeInTheDocument();
    expect(
      screen.getByText(/Arrival dock receipts, certified weighbridge gross\/tare\/net scale logs/i)
    ).toBeInTheDocument();

    // Verify Dock Invariant Notice
    expect(screen.getByText(/Dock & Weighbridge Invariant:/i)).toBeInTheDocument();

    // Wait for API data
    await waitFor(() => {
      expect(screen.getByText('GRN-2026-0001')).toBeInTheDocument();
    });

    // Verify Summary KPI cards
    expect(screen.getByText('Total Goods Receipts')).toBeInTheDocument();
    expect(screen.getByText('Certified Net Weight')).toBeInTheDocument();
    expect(screen.getByText('Produce Tally Received')).toBeInTheDocument();
    expect(screen.getByText('Receipts Status')).toBeInTheDocument();

    // Verify summed values
    // Net weight: 23000.00 + 10300.00 = 33300.00
    expect(screen.getByText('33300.00')).toBeInTheDocument();
  });

  it('2. Formats weighbridge scale weights in KG and produce package counts in BAGS/CRATES', async () => {
    renderPortalInward();

    await waitFor(() => {
      expect(screen.getByText('GRN-2026-0001')).toBeInTheDocument();
    });

    // Record 1: Vehicle MH-15-EG-4521, Driver Prakash Patil
    expect(screen.getByText('MH-15-EG-4521')).toBeInTheDocument();
    expect(screen.getByText('Driver: Prakash Patil')).toBeInTheDocument();

    // Weighbridge: Net 23000.00 KG, Gross 35000.00, Tare 12000.00
    expect(screen.getByText('23000.00 KG')).toBeInTheDocument();
    expect(screen.getByText(/Gross: 35000.00 • Tare: 12000.00/i)).toBeInTheDocument();

    // Produce: 460.00 BAGS
    expect(screen.getByText('460.00 BAGS')).toBeInTheDocument();
    expect(screen.getByText('2 produce line(s)')).toBeInTheDocument();

    // Linked booking: #BK-2026-0010
    expect(screen.getByText('#BK-2026-0010')).toBeInTheDocument();

    // Status: APPROVED
    expect(screen.getByText('APPROVED')).toBeInTheDocument();

    // Record 2: Walk-in Intake, CRATES unit, DRAFT status
    expect(screen.getByText('MH-12-PQ-9081')).toBeInTheDocument();
    expect(screen.getByText('10300.00 KG')).toBeInTheDocument();
    expect(screen.getByText('200.00 CRATES')).toBeInTheDocument();
    expect(screen.getByText('Walk-in Intake')).toBeInTheDocument();
    expect(screen.getByText('DRAFT INTAKE')).toBeInTheDocument();
  });

  it('3. Filters by vehicle number, status, commodity, and date range', async () => {
    renderPortalInward();

    await waitFor(() => {
      expect(screen.getByText('GRN-2026-0001')).toBeInTheDocument();
    });

    // Filter by vehicle number
    const vehicleInput = screen.getByPlaceholderText('Search vehicle number...');
    fireEvent.change(vehicleInput, { target: { value: 'MH-15' } });

    await waitFor(() => {
      expect(portalApi.getCustomerInward).toHaveBeenCalledWith(
        expect.objectContaining({
          vehicle_number: 'MH-15',
        })
      );
    });

    // Filter by commodity
    const commodityInput = screen.getByPlaceholderText(/Filter by commodity/i);
    fireEvent.change(commodityInput, { target: { value: 'Potato' } });

    await waitFor(() => {
      expect(portalApi.getCustomerInward).toHaveBeenCalledWith(
        expect.objectContaining({
          commodity: 'Potato',
        })
      );
    });

    // Filter by status
    const statusSelect = screen.getByTitle('Filter by receipt status');
    fireEvent.change(statusSelect, { target: { value: 'APPROVED' } });

    await waitFor(() => {
      expect(portalApi.getCustomerInward).toHaveBeenCalledWith(
        expect.objectContaining({
          status: 'APPROVED',
        })
      );
    });

    // Clear filters button appears and resets params
    const clearBtn = screen.getByRole('button', { name: /Clear all filters/i });
    expect(clearBtn).toBeInTheDocument();
    fireEvent.click(clearBtn);

    await waitFor(() => {
      expect(vehicleInput).toHaveValue('');
      expect(commodityInput).toHaveValue('');
    });
  });

  it('4. Opens and closes interactive GRN detail modal with complete scale and produce breakdown', async () => {
    renderPortalInward();

    await waitFor(() => {
      expect(screen.getByText('GRN-2026-0001')).toBeInTheDocument();
    });

    // Click "Details" button on first row
    const detailButtons = screen.getAllByRole('button', { name: /Details/i });
    fireEvent.click(detailButtons[0]);

    // Modal opens
    const modal = screen.getByRole('dialog');
    expect(modal).toBeInTheDocument();

    // Verify modal headers and breakdown
    expect(screen.getByText('Goods Receipt Note • Cold-Chain Produce Inward Intake')).toBeInTheDocument();
    expect(screen.getByText('Nashik Agro FPO Ltd (CUST-0001)')).toBeInTheDocument();
    expect(screen.getByText('Transport & Vehicle Logistics')).toBeInTheDocument();
    expect(screen.getByText('Certified Weighbridge Scale Readings')).toBeInTheDocument();
    expect(screen.getByText('Produce Intake Packaging & Booking')).toBeInTheDocument();
    expect(screen.getByText('WB-99120')).toBeInTheDocument();

    // Verify privacy & isolation notice
    expect(screen.getByText(/Customer Account Data Isolation:/i)).toBeInTheDocument();

    // Close modal via close button
    const closeBtn = screen.getByRole('button', { name: /Close dialog/i });
    fireEvent.click(closeBtn);

    expect(screen.queryByRole('dialog')).not.toBeInTheDocument();
  });

  it('5. Exports inward history CSV preserving active query filters', async () => {
    renderPortalInward();

    await waitFor(() => {
      expect(screen.getByText('GRN-2026-0001')).toBeInTheDocument();
    });

    // Set a vehicle filter
    const vehicleInput = screen.getByPlaceholderText('Search vehicle number...');
    fireEvent.change(vehicleInput, { target: { value: 'MH-15-EG-4521' } });

    await waitFor(() => {
      expect(portalApi.getCustomerInward).toHaveBeenCalledWith(
        expect.objectContaining({
          vehicle_number: 'MH-15-EG-4521',
        })
      );
    });

    const exportBtn = screen.getByRole('button', { name: /Export Receipts CSV/i });
    expect(exportBtn).not.toBeDisabled();
    fireEvent.click(exportBtn);

    await waitFor(() => {
      expect(portalApi.exportCustomerInwardCsv).toHaveBeenCalledWith(
        expect.objectContaining({
          vehicle_number: 'MH-15-EG-4521',
        })
      );
    });
  });

  it('6. Displays empty state when no goods receipts match query', async () => {
    vi.spyOn(portalApi, 'getCustomerInward').mockResolvedValue({
      items: [],
      total: 0,
      limit: 25,
      offset: 0,
    });

    renderPortalInward();

    await waitFor(() => {
      expect(screen.getByText('No goods receipts found.')).toBeInTheDocument();
    });
  });

  it('7. Displays error alert and supports refetch retry when API fails', async () => {
    vi.spyOn(portalApi, 'getCustomerInward').mockRejectedValue(new Error('Network Error'));

    renderPortalInward();

    await waitFor(() => {
      expect(
        screen.getByText(/Unable to retrieve inward receipts history/i)
      ).toBeInTheDocument();
    });

    // Click Retry
    const retryBtn = screen.getByRole('button', { name: /Retry/i });
    expect(retryBtn).toBeInTheDocument();
    fireEvent.click(retryBtn);

    await waitFor(() => {
      expect(portalApi.getCustomerInward).toHaveBeenCalledTimes(2);
    });
  });

  it('8. Verifies CUSTOMER users have no staff-only GRN modification controls', async () => {
    renderPortalInward();

    await waitFor(() => {
      expect(screen.getByText('GRN-2026-0001')).toBeInTheDocument();
    });

    // Confirm absence of staff mutation controls
    expect(screen.queryByRole('button', { name: /New Receipt/i })).not.toBeInTheDocument();
    expect(screen.queryByRole('button', { name: /Create GRN/i })).not.toBeInTheDocument();
    expect(screen.queryByRole('button', { name: /Approve/i })).not.toBeInTheDocument();
    expect(screen.queryByRole('button', { name: /Reject/i })).not.toBeInTheDocument();
    expect(screen.queryByRole('button', { name: /Delete/i })).not.toBeInTheDocument();
  });
});
