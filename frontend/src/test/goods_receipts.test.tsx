import { describe, it, expect, vi, beforeEach } from 'vitest';
import { render, screen, fireEvent, waitFor } from '@testing-library/react';
import { MemoryRouter, Routes, Route } from 'react-router-dom';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import * as AuthContextModule from '../context/AuthContext';
import { goodsReceiptApi } from '../api/goodsReceiptApi';
import { customerApi } from '../api/customerApi';
import { warehouseApi } from '../api/warehouseApi';
import { bookingApi } from '../api/bookingApi';
import { GoodsReceiptListPage } from '../pages/inward/GoodsReceiptListPage';
import { GoodsReceiptDetailPage } from '../pages/inward/GoodsReceiptDetailPage';
import { GoodsReceiptFormModal } from '../components/inward/GoodsReceiptFormModal';
import { ToastProvider } from '../components/common/Toast';
import { GoodsReceiptResponse, GoodsReceiptListResponse } from '../types/goodsReceipt';
import { Customer } from '../types/customer';
import { Warehouse, WarehouseTree } from '../types/warehouse';
import { BookingResponse } from '../types/booking';

const createTestQueryClient = () =>
  new QueryClient({
    defaultOptions: {
      queries: { retry: false },
      mutations: { retry: false },
    },
  });

// Mock Master Data
const mockCustomers: Customer[] = [
  {
    id: 'cust-1',
    organization_id: 'org-1',
    code: 'CUST-0001',
    name: 'Nashik Agro FPO',
    customer_type: 'FARMER',
    phone: '+919822012345',
    alternate_phone: null,
    email: 'info@nashikagro.in',
    address: 'Pimpalgaon Baswant',
    village: 'Pimpalgaon',
    taluka: 'Niphad',
    district: 'Nashik',
    state: 'Maharashtra',
    pincode: '422209',
    tax_id: 'AAGCB1234F',
    notes: 'Premium table grapes depositor',
    is_active: true,
    created_at: '2026-01-10T00:00:00Z',
    updated_at: '2026-01-10T00:00:00Z',
  },
];

const mockWarehouses: Warehouse[] = [
  {
    id: 'wh-1',
    organization_id: 'org-1',
    name: 'Nashik Central Cold Storage',
    code: 'NCCS-01',
    address: 'MIDC Ambad, Nashik',
    is_active: true,
    created_at: '2026-01-01T00:00:00Z',
    updated_at: '2026-01-01T00:00:00Z',
  },
];

const mockWarehouseTree: WarehouseTree = {
  id: 'wh-1',
  organization_id: 'org-1',
  name: 'Nashik Central Cold Storage',
  code: 'NCCS-01',
  address: 'MIDC Ambad, Nashik',
  is_active: true,
  chambers: [
    {
      id: 'ch-1',
      name: 'Chamber 1 (Cold)',
      code: 'CH-01',
      capacity: '1000',
      capacity_unit: 'BAGS',
      status: 'AVAILABLE',
      floors: [
        {
          id: 'fl-1',
          name: 'Floor 1',
          floor_number: 1,
          capacity: '500',
          capacity_unit: 'BAGS',
          slots: [
            {
              id: 'slot-1',
              name: 'Slot A1',
              code: 'SLOT-A1',
              capacity: '250',
              capacity_unit: 'BAGS',
              status: 'AVAILABLE',
            },
            {
              id: 'slot-2',
              name: 'Slot A2',
              code: 'SLOT-A2',
              capacity: '250',
              capacity_unit: 'BAGS',
              status: 'AVAILABLE',
            },
          ],
        },
      ],
    },
  ],
};

const mockBookings: BookingResponse[] = [
  {
    id: 'book-1',
    organization_id: 'org-1',
    booking_number: 'BK-2026-0001',
    customer_id: 'cust-1',
    warehouse_id: 'wh-1',
    preferred_slot_id: 'slot-1',
    created_by_user_id: 'user-1',
    booking_date: '2026-11-01',
    expected_arrival_date: '2026-11-10',
    expires_at: '2026-11-15T23:59:59Z',
    commodity: 'Potato',
    variety: 'Kufri Jyoti',
    requested_quantity: '500.00',
    capacity_unit: 'BAGS',
    status: 'CONFIRMED',
    notes: 'Keep cold',
    created_at: '2026-11-01T10:00:00Z',
    updated_at: '2026-11-01T10:00:00Z',
    allocations: [
      {
        id: 'alloc-1',
        organization_id: 'org-1',
        booking_id: 'book-1',
        storage_slot_id: 'slot-1',
        reserved_quantity: '250.00',
        capacity_unit: 'BAGS',
        created_at: '2026-11-01T10:00:00Z',
      },
    ],
  },
];

// Mock Goods Receipts
const mockReceiptDraft: GoodsReceiptResponse = {
  id: 'grn-1',
  organization_id: 'org-1',
  customer_id: 'cust-1',
  warehouse_id: 'wh-1',
  booking_id: 'book-1',
  created_by_user_id: 'user-1',
  approved_by_user_id: null,
  grn_number: 'GRN-2026-00001',
  vehicle_number: 'MH-15-EG-4521',
  driver_name: 'Ramesh Patil',
  weighbridge_slip_number: 'WB-9941',
  gross_weight: '14200.00',
  tare_weight: '4200.00',
  net_weight: '10000.00',
  weight_unit: 'KG',
  status: 'DRAFT',
  notes: 'Cold storage intake in good condition',
  received_at: '2026-11-08T10:30:00Z',
  approved_at: null,
  created_at: '2026-11-08T10:30:00Z',
  updated_at: '2026-11-08T10:30:00Z',
  lines: [
    {
      id: 'line-1',
      organization_id: 'org-1',
      goods_receipt_id: 'grn-1',
      storage_slot_id: 'slot-1',
      booking_allocation_id: 'alloc-1',
      commodity: 'Potato',
      variety: 'Kufri Jyoti',
      grade: 'Grade A Large',
      quantity: '200.00',
      unit: 'BAGS',
      remarks: 'Inspected dry and clean',
      created_at: '2026-11-08T10:30:00Z',
    },
  ],
};

const mockReceiptApproved: GoodsReceiptResponse = {
  ...mockReceiptDraft,
  id: 'grn-2',
  grn_number: 'GRN-2026-00002',
  status: 'APPROVED',
  approved_by_user_id: 'manager-1',
  approved_at: '2026-11-08T11:00:00Z',
};

const mockReceiptList: GoodsReceiptListResponse = {
  items: [mockReceiptDraft, mockReceiptApproved],
  total: 2,
  limit: 15,
  offset: 0,
};

const createMockAuth = (role: AuthContextModule.UserRole = 'WAREHOUSE_MANAGER'): AuthContextModule.AuthContextType => ({
  user: {
    id: 'user-1',
    organization_id: 'org-1',
    email: 'manager@coldchain360.com',
    full_name: 'Warehouse Manager',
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
  token: 'mock-auth-token',
  login: vi.fn(),
  logout: vi.fn(),
  refreshSession: vi.fn(),
  clearError: vi.fn(),
});

describe('Phase 5A.4.3: Inward Goods Receipts (GRN) & Dock Intake UI', () => {
  let queryClient: QueryClient;

  beforeEach(() => {
    vi.clearAllMocks();
    queryClient = createTestQueryClient();

    // Default Auth: WAREHOUSE_MANAGER
    vi.spyOn(AuthContextModule, 'useAuth').mockReturnValue(createMockAuth('WAREHOUSE_MANAGER'));

    // Mock API implementations
    vi.spyOn(customerApi, 'getCustomers').mockResolvedValue({
      items: mockCustomers,
      total: 1,
      limit: 100,
      offset: 0,
    });
    vi.spyOn(customerApi, 'getCustomer').mockResolvedValue(mockCustomers[0]);

    vi.spyOn(warehouseApi, 'getWarehouses').mockResolvedValue(mockWarehouses);
    vi.spyOn(warehouseApi, 'getWarehouse').mockResolvedValue(mockWarehouses[0]);
    vi.spyOn(warehouseApi, 'getWarehouseTree').mockResolvedValue(mockWarehouseTree);

    vi.spyOn(bookingApi, 'getBookings').mockResolvedValue({
      items: mockBookings,
      total: 1,
      limit: 100,
      offset: 0,
    });
    vi.spyOn(bookingApi, 'getBooking').mockResolvedValue(mockBookings[0]);

    vi.spyOn(goodsReceiptApi, 'getGoodsReceipts').mockResolvedValue(mockReceiptList);
    vi.spyOn(goodsReceiptApi, 'getGoodsReceipt').mockResolvedValue(mockReceiptDraft);
  });

  const renderWithProviders = (ui: React.ReactElement) => {
    return render(
      <QueryClientProvider client={queryClient}>
        <ToastProvider>
          <MemoryRouter initialEntries={['/inward']}>{ui}</MemoryRouter>
        </ToastProvider>
      </QueryClientProvider>
    );
  };

  it('renders GRN Directory with receipts, weighbridge figures, status badges and filters', async () => {
    renderWithProviders(<GoodsReceiptListPage />);

    expect(await screen.findByText('Inward Goods Receipts (GRN)')).toBeInTheDocument();

    // Verify receipts in table
    expect(await screen.findByText('GRN-2026-00001')).toBeInTheDocument();
    expect(screen.getByText('GRN-2026-00002')).toBeInTheDocument();

    // Verify vehicle registrations
    expect(screen.getAllByText('MH-15-EG-4521').length).toBeGreaterThanOrEqual(1);

    // Verify status badges
    expect(screen.getByText('Draft')).toBeInTheDocument();
    expect(screen.getByText('Approved')).toBeInTheDocument();

    // Verify weighbridge figures (formatDecimal outputs 10000.00)
    expect(screen.getAllByText(/10000\.00 KG/i).length).toBeGreaterThanOrEqual(1);

    // Verify action button for WAREHOUSE_MANAGER
    expect(screen.getByRole('button', { name: /New Goods Receipt/i })).toBeInTheDocument();
  });

  it('filters goods receipts when status tabs are clicked', async () => {
    renderWithProviders(<GoodsReceiptListPage />);

    expect(await screen.findByText('Inward Goods Receipts (GRN)')).toBeInTheDocument();

    const draftTab = screen.getByRole('button', { name: /DRAFT/i });
    fireEvent.click(draftTab);

    await waitFor(() => {
      expect(goodsReceiptApi.getGoodsReceipts).toHaveBeenCalledWith(
        expect.objectContaining({
          status: 'DRAFT',
        })
      );
    });
  });

  it('renders Goods Receipt Detail page with draft warning and manager action buttons', async () => {
    render(
      <QueryClientProvider client={queryClient}>
        <ToastProvider>
          <MemoryRouter initialEntries={['/inward/grn-1']}>
            <Routes>
              <Route path="/inward/:receiptId" element={<GoodsReceiptDetailPage />} />
            </Routes>
          </MemoryRouter>
        </ToastProvider>
      </QueryClientProvider>
    );

    expect((await screen.findAllByText('GRN-2026-00001')).length).toBeGreaterThanOrEqual(1);
    expect(screen.getByText(/Draft Status — Physical Stock Not Yet Posted/i)).toBeInTheDocument();

    // Check manager actions
    expect(screen.getByRole('button', { name: /^Approve & Post Stock$/i })).toBeInTheDocument();
    expect(screen.getByRole('button', { name: /^Reject$/i })).toBeInTheDocument();
    expect(screen.getByRole('button', { name: /^Cancel$/i })).toBeInTheDocument();
    expect(screen.getByRole('button', { name: /^Edit Draft$/i })).toBeInTheDocument();

    // Check produce putaway tally table
    expect(screen.getByText('Potato')).toBeInTheDocument();
    expect(screen.getByText('Kufri Jyoti')).toBeInTheDocument();
    expect(screen.getByText('Grade A Large')).toBeInTheDocument();
    expect(screen.getAllByText('200.00').length).toBeGreaterThanOrEqual(1);
  });

  it('enforces RBAC: STAFF role can edit draft but CANNOT approve, reject, or cancel', async () => {
    // Override role to STAFF
    vi.spyOn(AuthContextModule, 'useAuth').mockReturnValue(createMockAuth('STAFF'));

    render(
      <QueryClientProvider client={queryClient}>
        <ToastProvider>
          <MemoryRouter initialEntries={['/inward/grn-1']}>
            <Routes>
              <Route path="/inward/:receiptId" element={<GoodsReceiptDetailPage />} />
            </Routes>
          </MemoryRouter>
        </ToastProvider>
      </QueryClientProvider>
    );

    expect((await screen.findAllByText('GRN-2026-00001')).length).toBeGreaterThanOrEqual(1);

    // STAFF can edit draft
    expect(screen.getByRole('button', { name: /Edit Draft/i })).toBeInTheDocument();

    // STAFF cannot approve, reject, or cancel
    expect(screen.queryByRole('button', { name: /Approve & Post Stock/i })).not.toBeInTheDocument();
    expect(screen.queryByRole('button', { name: /Reject/i })).not.toBeInTheDocument();
    expect(screen.queryByRole('button', { name: /^Cancel$/i })).not.toBeInTheDocument();
  });

  it('renders Approved Goods Receipt with ledger commitment banner and hides draft actions', async () => {
    vi.spyOn(goodsReceiptApi, 'getGoodsReceipt').mockResolvedValue(mockReceiptApproved);

    render(
      <QueryClientProvider client={queryClient}>
        <ToastProvider>
          <MemoryRouter initialEntries={['/inward/grn-2']}>
            <Routes>
              <Route path="/inward/:receiptId" element={<GoodsReceiptDetailPage />} />
            </Routes>
          </MemoryRouter>
        </ToastProvider>
      </QueryClientProvider>
    );

    expect((await screen.findAllByText('GRN-2026-00002')).length).toBeGreaterThanOrEqual(1);
    expect(screen.getByText(/Approved & Posted to Physical Warehouse Ledger/i)).toBeInTheDocument();

    // Actions must be hidden since receipt is APPROVED (immutable)
    expect(screen.queryByRole('button', { name: /Approve & Post Stock/i })).not.toBeInTheDocument();
    expect(screen.queryByRole('button', { name: /Reject/i })).not.toBeInTheDocument();
    expect(screen.queryByRole('button', { name: /Edit Draft/i })).not.toBeInTheDocument();
  });

  it('handles manager approval and posts stock to warehouse ledger atomically', async () => {
    const approveSpy = vi.spyOn(goodsReceiptApi, 'approveGoodsReceipt').mockResolvedValue(mockReceiptApproved);

    render(
      <QueryClientProvider client={queryClient}>
        <ToastProvider>
          <MemoryRouter initialEntries={['/inward/grn-1']}>
            <Routes>
              <Route path="/inward/:receiptId" element={<GoodsReceiptDetailPage />} />
            </Routes>
          </MemoryRouter>
        </ToastProvider>
      </QueryClientProvider>
    );

    expect((await screen.findAllByText('GRN-2026-00001')).length).toBeGreaterThanOrEqual(1);

    // Click Approve button to open confirmation dialog
    const approveBtn = screen.getByRole('button', { name: /^Approve & Post Stock$/i });
    fireEvent.click(approveBtn);

    // Modal opens
    expect(await screen.findByText(/Confirm Inward Acceptance for GRN-2026-00001/i)).toBeInTheDocument();
    expect(screen.getAllByText(/10000\.00 KG/i).length).toBeGreaterThanOrEqual(1);

    // Confirm approval
    const confirmApproveBtn = screen.getByRole('button', { name: /Approve & Post Physical Stock/i });
    fireEvent.click(confirmApproveBtn);

    await waitFor(() => {
      expect(approveSpy).toHaveBeenCalledWith('grn-1');
    });
  });

  it('handles rejection of intake with warning dialog', async () => {
    const rejectSpy = vi.spyOn(goodsReceiptApi, 'rejectGoodsReceipt').mockResolvedValue({
      ...mockReceiptDraft,
      status: 'REJECTED',
    });

    render(
      <QueryClientProvider client={queryClient}>
        <ToastProvider>
          <MemoryRouter initialEntries={['/inward/grn-1']}>
            <Routes>
              <Route path="/inward/:receiptId" element={<GoodsReceiptDetailPage />} />
            </Routes>
          </MemoryRouter>
        </ToastProvider>
      </QueryClientProvider>
    );

    expect((await screen.findAllByText('GRN-2026-00001')).length).toBeGreaterThanOrEqual(1);

    // Click Reject button in header
    const rejectBtn = screen.getByRole('button', { name: /^Reject$/i });
    fireEvent.click(rejectBtn);

    // Confirm dialog opens
    expect(await screen.findByText(/Reject Inward Receipt GRN-2026-00001/i)).toBeInTheDocument();

    const confirmRejectBtn = screen.getByRole('button', { name: /^Reject Receipt$/i });
    fireEvent.click(confirmRejectBtn);

    await waitFor(() => {
      expect(rejectSpy).toHaveBeenCalledWith('grn-1');
    });
  });

  it('shows backend 409 capacity conflict error gracefully on approval failure', async () => {
    vi.spyOn(goodsReceiptApi, 'approveGoodsReceipt').mockRejectedValue({
      response: {
        data: {
          detail: 'Slot SLOT-A1 has insufficient unreserved capacity (requested: 200, available: 50)',
        },
      },
    });

    render(
      <QueryClientProvider client={queryClient}>
        <ToastProvider>
          <MemoryRouter initialEntries={['/inward/grn-1']}>
            <Routes>
              <Route path="/inward/:receiptId" element={<GoodsReceiptDetailPage />} />
            </Routes>
          </MemoryRouter>
        </ToastProvider>
      </QueryClientProvider>
    );

    expect((await screen.findAllByText('GRN-2026-00001')).length).toBeGreaterThanOrEqual(1);

    // Open approval dialog
    fireEvent.click(screen.getByRole('button', { name: /^Approve & Post Stock$/i }));

    // Confirm approval
    const confirmApproveBtn = await screen.findByRole('button', { name: /Approve & Post Physical Stock/i });
    fireEvent.click(confirmApproveBtn);

    // Verify error banner is displayed
    expect(
      await screen.findByText(/Slot SLOT-A1 has insufficient unreserved capacity/i)
    ).toBeInTheDocument();
  });

  it('renders GoodsReceiptFormModal and dynamically calculates net weight', async () => {
    const onClose = vi.fn();
    const onSuccess = vi.fn();

    render(
      <QueryClientProvider client={queryClient}>
        <ToastProvider>
          <GoodsReceiptFormModal isOpen={true} onClose={onClose} onSuccess={onSuccess} />
        </ToastProvider>
      </QueryClientProvider>
    );

    expect(screen.getByText('Record Inward Goods Receipt Note (GRN)')).toBeInTheDocument();

    // Fill vehicle registration
    fireEvent.change(screen.getByPlaceholderText(/e\.g\. MH-15-AB-1234/i), {
      target: { value: 'MH-15-EG-4521' },
    });

    // Fill gross and tare weights
    const grossInput = screen.getByPlaceholderText(/15400\.00/i);
    const tareInput = screen.getByPlaceholderText(/5200\.00/i);

    fireEvent.change(grossInput, { target: { value: '14200.00' } });
    fireEvent.change(tareInput, { target: { value: '4200.00' } });

    // Net weight should dynamically calculate to 10000.00
    expect(screen.getByText('10000.00')).toBeInTheDocument();
  });
});
