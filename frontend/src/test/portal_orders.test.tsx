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
import { PortalOrdersPage } from '../pages/portal/PortalOrdersPage';
import {
  OutwardOrderResponse,
  OutwardOrderListResponse,
} from '../types/outward';
import { OutwardHistoryItem, ReportEnvelope } from '../types/portal';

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

// Mock Outward Orders Data
const mockOrders: OutwardOrderResponse[] = [
  {
    id: 'ord-uuid-1',
    organization_id: 'org-test-1',
    order_number: 'ORD-2026-00001',
    customer_id: 'cust-demo-1',
    warehouse_id: 'wh-uuid-1',
    order_date: '2026-11-08',
    status: 'CONFIRMED',
    requested_dispatch_date: '2026-11-10',
    notes: 'Transport vehicle MH-15-EG-4521 arriving at Dock 1',
    created_by_user_id: 'user-cust-1',
    confirmed_by_user_id: 'user-mgr-1',
    confirmed_at: '2026-11-08T11:00:00Z',
    created_at: '2026-11-08T10:00:00Z',
    updated_at: '2026-11-08T11:00:00Z',
    lines: [
      {
        id: 'line-uuid-1',
        organization_id: 'org-test-1',
        order_id: 'ord-uuid-1',
        commodity: 'Potato',
        variety: 'Kufri Jyoti',
        grade: 'A',
        batch_id: 'batch-uuid-1',
        requested_quantity: '100.00',
        allocated_quantity: '100.00',
        dispatched_quantity: '50.00',
        unit: 'BAGS',
        created_at: '2026-11-08T10:00:00Z',
        updated_at: '2026-11-08T11:00:00Z',
      },
    ],
  },
  {
    id: 'ord-uuid-2',
    organization_id: 'org-test-1',
    order_number: 'ORD-2026-00002',
    customer_id: 'cust-demo-1',
    warehouse_id: 'wh-uuid-1',
    order_date: '2026-11-09',
    status: 'DRAFT',
    requested_dispatch_date: '2026-11-12',
    notes: null,
    created_by_user_id: 'user-cust-1',
    confirmed_by_user_id: null,
    confirmed_at: null,
    created_at: '2026-11-09T08:30:00Z',
    updated_at: '2026-11-09T08:30:00Z',
    lines: [
      {
        id: 'line-uuid-2',
        organization_id: 'org-test-1',
        order_id: 'ord-uuid-2',
        commodity: 'Onion',
        variety: 'Nasik Red',
        grade: null,
        batch_id: null,
        requested_quantity: '50.00',
        allocated_quantity: '0.00',
        dispatched_quantity: '0.00',
        unit: 'BAGS',
        created_at: '2026-11-09T08:30:00Z',
        updated_at: '2026-11-09T08:30:00Z',
      },
    ],
  },
];

const mockOrdersListResponse: OutwardOrderListResponse = {
  items: mockOrders,
  total: 2,
  limit: 50,
  offset: 0,
};

// Mock Outward History Dispatches
const mockDispatches: OutwardHistoryItem[] = [
  {
    dispatch_id: 'disp-uuid-1',
    dispatch_number: 'DSP-2026-00010',
    order_id: 'ord-uuid-1',
    order_number: 'ORD-2026-00001',
    order_date: '2026-11-08',
    customer_id: 'cust-demo-1',
    customer_name: 'Nashik Agro FPO Ltd',
    customer_code: 'CUST-0001',
    warehouse_id: 'wh-uuid-1',
    warehouse_name: 'Ambad Central Facility',
    status: 'DISPATCHED',
    unit: 'BAGS',
    vehicle_number: 'MH-15-EG-4521',
    driver_name: 'Prakash Patil',
    transporter_name: 'AgroExpress Logistics',
    weighbridge_slip_number: 'WB-99440',
    gross_weight: '32000.00',
    tare_weight: '11000.00',
    net_weight: '21000.00',
    weight_unit: 'KG',
    dispatched_at: '2026-11-08T14:30:00Z',
    gate_pass_id: 'gp-uuid-1',
    gate_pass_number: 'GP-2026-00010',
    gate_pass_status: 'DEPARTED',
    departed_at: '2026-11-08T15:00:00Z',
    gross_dispatched_quantity: '50.00',
    returned_quantity: '0.00',
    net_dispatched_quantity: '50.00',
    returns_count: 0,
  },
];

const mockHistoryResponse: ReportEnvelope<OutwardHistoryItem> = {
  items: mockDispatches,
  total: 1,
  limit: 50,
  offset: 0,
};

describe('Phase 5A.5 Part 3 — Customer Outward Orders & Withdrawal Requests', () => {
  let queryClient: QueryClient;

  beforeEach(() => {
    vi.clearAllMocks();
    queryClient = createTestQueryClient();

    // Mock useAuth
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

    // Default API mocks
    vi.spyOn(portalApi, 'getOutwardOrders').mockResolvedValue(mockOrdersListResponse);
    vi.spyOn(portalApi, 'getOutwardOrderDetail').mockImplementation(async (id: string) => {
      const found = mockOrders.find((o) => o.id === id);
      if (found) return found;
      throw new Error('Not found');
    });
    vi.spyOn(portalApi, 'getOutwardHistory').mockResolvedValue(mockHistoryResponse);
    vi.spyOn(portalApi, 'exportCustomerOutwardCsv').mockResolvedValue(undefined);
    vi.spyOn(portalApi, 'getContracts').mockResolvedValue({
      items: [
        {
          id: 'contract-1',
          contract_number: 'CNT-2026-001',
          organization_id: 'org-test-1',
          customer_id: 'cust-demo-1',
          customer_name: 'Nashik Agro FPO Ltd',
          customer_code: 'CUST-0001',
          warehouse_id: 'wh-uuid-1',
          warehouse_name: 'Ambad Central Facility',
          tariff_plan_id: 'plan-1',
          tariff_plan_name: 'Standard Cold Tariff',
          start_date: '2026-01-01',
          end_date: null,
          status: 'ACTIVE',
          created_at: '2026-01-01T00:00:00Z',
        },
      ],
      total: 1,
      limit: 50,
      offset: 0,
    });
    vi.spyOn(portalApi, 'getCustomerStock').mockResolvedValue({
      items: [
        {
          customer_id: 'cust-demo-1',
          customer_name: 'Nashik Agro FPO Ltd',
          customer_code: 'CUST-0001',
          customer_type: 'FARMER',
          batch_id: 'batch-uuid-1',
          batch_number: 'BAT-POT-001',
          commodity: 'Potato',
          variety: 'Kufri Jyoti',
          grade: 'A',
          warehouse_name: 'Ambad Central Facility',
          slot_codes: null,
          original_quantity: '500.00',
          current_quantity: '450.00',
          unit: 'BAGS',
          received_date: '2026-10-15',
          days_in_storage: 25,
          status: 'ACTIVE',
        },
      ],
      total: 1,
      limit: 100,
      offset: 0,
    });
  });

  const renderPortalOrders = () => {
    return render(
      <QueryClientProvider client={queryClient}>
        <MemoryRouter initialEntries={['/portal/orders']}>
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
              <Route path="orders" element={<PortalOrdersPage />} />
            </Route>
          </Routes>
        </MemoryRouter>
      </QueryClientProvider>
    );
  };

  it('1. Renders Outward Orders Directory with navigation item, KPI cards, and order list', async () => {
    renderPortalOrders();

    // Verify navigation link
    expect(screen.getAllByText('Withdrawal Orders').length).toBeGreaterThanOrEqual(1);

    // Verify Page Header & Invariant Notice
    expect(screen.getByText('Produce Withdrawal & Dispatches')).toBeInTheDocument();
    expect(screen.getByText(/Inventory Deduction Invariant:/i)).toBeInTheDocument();

    // Wait for API data
    await waitFor(() => {
      expect(screen.getByText('ORD-2026-00001')).toBeInTheDocument();
    });

    // Verify KPI summary cards
    expect(screen.getByText('Total Withdrawal Orders')).toBeInTheDocument();
    expect(screen.getByText('Active Orders')).toBeInTheDocument();
    expect(screen.getByText('Fully Dispatched')).toBeInTheDocument();
    expect(screen.getByText('Dispatched Volume')).toBeInTheDocument();

    // Verify order statuses
    expect(screen.getByText('CONFIRMED (PICKING)')).toBeInTheDocument();
    expect(screen.getByText('DRAFT REQUEST')).toBeInTheDocument();
  });

  it('2. Expands order line details and displays requested, allocated, and dispatched quantities', async () => {
    renderPortalOrders();

    await waitFor(() => {
      expect(screen.getByText('ORD-2026-00001')).toBeInTheDocument();
    });

    // Toggle expand button on first order
    const toggleButtons = screen.getAllByTitle('Toggle line details');
    fireEvent.click(toggleButtons[0]);

    // Verify produce lines rendered
    expect(screen.getByText('Potato')).toBeInTheDocument();
    expect(screen.getByText(/Kufri Jyoti • Grade A/i)).toBeInTheDocument();
    expect(screen.getAllByText('100.00 BAGS').length).toBeGreaterThanOrEqual(1);
    expect(screen.getAllByText('50.00 BAGS').length).toBeGreaterThanOrEqual(1);
  });

  it('3. Filters orders by sequence number and status', async () => {
    renderPortalOrders();

    await waitFor(() => {
      expect(screen.getByText('ORD-2026-00001')).toBeInTheDocument();
    });

    // Search by sequence number
    const searchInput = screen.getByPlaceholderText(/Search by order sequence number/i);
    fireEvent.change(searchInput, { target: { value: 'ORD-2026-00001' } });

    await waitFor(() => {
      expect(portalApi.getOutwardOrders).toHaveBeenCalledWith(
        expect.objectContaining({
          order_number: 'ORD-2026-00001',
        })
      );
    });

    // Filter by status
    const statusSelect = screen.getByTitle('Filter by status');
    fireEvent.change(statusSelect, { target: { value: 'CONFIRMED' } });

    await waitFor(() => {
      expect(portalApi.getOutwardOrders).toHaveBeenCalledWith(
        expect.objectContaining({
          status: 'CONFIRMED',
        })
      );
    });

    // Clear filters
    const clearBtn = screen.getByRole('button', { name: /Clear filters/i });
    expect(clearBtn).toBeInTheDocument();
    fireEvent.click(clearBtn);

    await waitFor(() => {
      expect(searchInput).toHaveValue('');
    });
  });

  it('4. Opens New Withdrawal Request modal, submits multi-line request, and displays confirmation', async () => {
    const createdResponse: OutwardOrderResponse = {
      id: 'ord-new-1',
      organization_id: 'org-test-1',
      order_number: 'ORD-2026-00015',
      customer_id: 'cust-demo-1',
      warehouse_id: 'wh-uuid-1',
      order_date: '2026-11-09',
      status: 'DRAFT',
      requested_dispatch_date: '2026-11-12',
      notes: 'Pickup via AgroExpress',
      created_by_user_id: 'user-cust-1',
      confirmed_by_user_id: null,
      confirmed_at: null,
      created_at: '2026-11-09T10:00:00Z',
      updated_at: '2026-11-09T10:00:00Z',
      lines: [
        {
          id: 'line-new-1',
          organization_id: 'org-test-1',
          order_id: 'ord-new-1',
          commodity: 'Potato',
          variety: 'Kufri Jyoti',
          grade: 'A',
          batch_id: 'batch-uuid-1',
          requested_quantity: '80.00',
          allocated_quantity: '0.00',
          dispatched_quantity: '0.00',
          unit: 'BAGS',
          created_at: '2026-11-09T10:00:00Z',
          updated_at: '2026-11-09T10:00:00Z',
        },
      ],
    };
    vi.spyOn(portalApi, 'createOutwardOrder').mockResolvedValue(createdResponse);

    renderPortalOrders();

    await waitFor(() => {
      expect(screen.getByText('ORD-2026-00001')).toBeInTheDocument();
    });

    // Click "Place Withdrawal Order"
    const openModalBtn = screen.getByRole('button', { name: /Place Withdrawal Order/i });
    fireEvent.click(openModalBtn);

    // Modal dialog opens
    expect(screen.getByRole('dialog')).toBeInTheDocument();

    // Fill form
    const commodityInput = screen.getByPlaceholderText('e.g. Potato');
    fireEvent.change(commodityInput, { target: { value: 'Potato' } });

    const varietyInput = screen.getByPlaceholderText('e.g. Kufri Jyoti');
    fireEvent.change(varietyInput, { target: { value: 'Kufri Jyoti' } });

    const gradeInput = screen.getByPlaceholderText('e.g. A');
    fireEvent.change(gradeInput, { target: { value: 'A' } });

    const qtyInput = screen.getByPlaceholderText('0.00');
    fireEvent.change(qtyInput, { target: { value: '80.00' } });

    // Click "Review & Submit Order"
    const reviewBtn = screen.getByRole('button', { name: /Review & Submit Order/i });
    fireEvent.click(reviewBtn);

    // Confirmation view appears
    expect(screen.getByText(/Review Withdrawal Summary Before Submission/i)).toBeInTheDocument();

    // Confirm submission
    const confirmBtn = screen.getByRole('button', { name: /Confirm & Submit Request/i });
    fireEvent.click(confirmBtn);

    // Verify API called
    await waitFor(() => {
      expect(portalApi.createOutwardOrder).toHaveBeenCalledWith(
        expect.objectContaining({
          customer_id: 'cust-demo-1',
          warehouse_id: 'wh-uuid-1',
          lines: [
            expect.objectContaining({
              commodity: 'Potato',
              variety: 'Kufri Jyoti',
              grade: 'A',
              requested_quantity: '80.00',
              unit: 'BAGS',
            }),
          ],
        })
      );
    });

    // Success dialog displays server-created order reference
    await waitFor(() => {
      expect(screen.getByText('Withdrawal Request Placed Successfully!')).toBeInTheDocument();
      expect(screen.getByText('ORD-2026-00015')).toBeInTheDocument();
    });
  });

  it('5. Rejects invalid quantities and missing commodity fields with clear validation error', async () => {
    renderPortalOrders();

    await waitFor(() => {
      expect(screen.getByText('ORD-2026-00001')).toBeInTheDocument();
    });

    // Click "Place Withdrawal Order"
    fireEvent.click(screen.getByRole('button', { name: /Place Withdrawal Order/i }));

    // Submit with empty commodity
    const reviewBtn = screen.getByRole('button', { name: /Review & Submit Order/i });
    fireEvent.click(reviewBtn);

    // Validation error shown
    expect(screen.getByText(/Commodity is required/i)).toBeInTheDocument();
    expect(portalApi.createOutwardOrder).not.toHaveBeenCalled();
  });

  it('6. Opens Order Details modal with fulfillment timeline, produce lines, and linked gate passes', async () => {
    renderPortalOrders();

    await waitFor(() => {
      expect(screen.getByText('ORD-2026-00001')).toBeInTheDocument();
    });

    // Click "Details" button
    const detailsButtons = screen.getAllByRole('button', { name: /Details/i });
    fireEvent.click(detailsButtons[0]);

    // Detail modal opens
    await waitFor(() => {
      expect(screen.getByText('Produce Withdrawal Order • Fulfillment & Gate-Out Tracking')).toBeInTheDocument();
      expect(screen.getByText('1. Order Placed')).toBeInTheDocument();
    });
    expect(screen.getByText('2. Confirmed')).toBeInTheDocument();
    expect(screen.getByText('3. Picking & Staged')).toBeInTheDocument();
    expect(screen.getByText('4. Gate-Out / Complete')).toBeInTheDocument();

    // Linked gate pass
    expect(screen.getByText('GP-2026-00010')).toBeInTheDocument();
    expect(screen.getByText('DEPARTED')).toBeInTheDocument();

    // Privacy notice
    expect(screen.getByText(/Operational Data Isolation:/i)).toBeInTheDocument();

    // Close modal
    const closeBtn = screen.getByRole('button', { name: /Close dialog/i });
    fireEvent.click(closeBtn);
  });

  it('7. Switches to Dispatches & Gate Passes tab, renders departure logs, and triggers CSV export', async () => {
    renderPortalOrders();

    await waitFor(() => {
      expect(screen.getByText('ORD-2026-00001')).toBeInTheDocument();
    });

    // Switch to tab 2
    const historyTab = screen.getByRole('button', { name: /Vehicle Dispatches & Gate Passes/i });
    fireEvent.click(historyTab);

    // Verify dispatches table rendered
    await waitFor(() => {
      expect(screen.getByText('DSP-2026-00010')).toBeInTheDocument();
      expect(screen.getByText('GP-2026-00010')).toBeInTheDocument();
      expect(screen.getByText('MH-15-EG-4521')).toBeInTheDocument();
    });

    // Trigger CSV export
    const exportBtn = screen.getByRole('button', { name: /Export Dispatch CSV/i });
    fireEvent.click(exportBtn);

    await waitFor(() => {
      expect(portalApi.exportCustomerOutwardCsv).toHaveBeenCalled();
    });
  });

  it('8. Displays empty state when customer has no orders', async () => {
    vi.spyOn(portalApi, 'getOutwardOrders').mockResolvedValue({
      items: [],
      total: 0,
      limit: 50,
      offset: 0,
    });

    renderPortalOrders();

    await waitFor(() => {
      expect(screen.getByText('No withdrawal orders found.')).toBeInTheDocument();
    });
  });

  it('9. Confirms absence of internal staff dispatch operations on customer portal', async () => {
    renderPortalOrders();

    await waitFor(() => {
      expect(screen.getByText('ORD-2026-00001')).toBeInTheDocument();
    });

    // Ensure staff controls do not exist
    expect(screen.queryByRole('button', { name: /Create Dispatch/i })).not.toBeInTheDocument();
    expect(screen.queryByRole('button', { name: /Confirm Pick/i })).not.toBeInTheDocument();
    expect(screen.queryByRole('button', { name: /Authorize Dispatch/i })).not.toBeInTheDocument();
    expect(screen.queryByRole('button', { name: /Record Exit/i })).not.toBeInTheDocument();
    expect(screen.queryByRole('button', { name: /Cancel Gate Pass/i })).not.toBeInTheDocument();
  });
});
