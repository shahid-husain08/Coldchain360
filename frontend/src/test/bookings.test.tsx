import { describe, it, expect, vi, beforeEach } from 'vitest';
import { render, screen, fireEvent, waitFor } from '@testing-library/react';
import { MemoryRouter, Routes, Route } from 'react-router-dom';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import * as AuthContextModule from '../context/AuthContext';
import { bookingApi } from '../api/bookingApi';
import { customerApi } from '../api/customerApi';
import { warehouseApi } from '../api/warehouseApi';
import { BookingListPage } from '../pages/bookings/BookingListPage';
import { BookingDetailPage } from '../pages/bookings/BookingDetailPage';
import { BookingFormModal } from '../components/bookings/BookingFormModal';
import { ToastProvider } from '../components/common/Toast';
import { BookingResponse } from '../types/booking';
import { Customer } from '../types/customer';
import { Warehouse, WarehouseTree } from '../types/warehouse';

const createTestQueryClient = () =>
  new QueryClient({
    defaultOptions: {
      queries: { retry: false },
      mutations: { retry: false },
    },
  });

// Mocked Master Data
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
            {
              id: 'slot-3',
              name: 'Slot T1',
              code: 'SLOT-T1',
              capacity: '50',
              capacity_unit: 'TONNE', // Incompatible unit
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
    expires_at: '2026-11-11T23:59:59Z',
    commodity: 'Potato',
    variety: 'Kufri Jyoti',
    requested_quantity: '500.00',
    capacity_unit: 'BAGS',
    status: 'PENDING',
    notes: 'Keep at 4C temperature',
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
      {
        id: 'alloc-2',
        organization_id: 'org-1',
        booking_id: 'book-1',
        storage_slot_id: 'slot-2',
        reserved_quantity: '250.00',
        capacity_unit: 'BAGS',
        created_at: '2026-11-01T10:00:00Z',
      },
    ],
  },
  {
    id: 'book-2',
    organization_id: 'org-1',
    booking_number: 'BK-2026-0002',
    customer_id: 'cust-1',
    warehouse_id: 'wh-1',
    preferred_slot_id: 'slot-1',
    created_by_user_id: 'user-1',
    booking_date: '2026-11-02',
    expected_arrival_date: '2026-11-12',
    expires_at: '2026-11-13T23:59:59Z',
    commodity: 'Apple',
    variety: 'Royal Delicious',
    requested_quantity: '300.00',
    capacity_unit: 'CRATES',
    status: 'CONFIRMED',
    notes: null,
    created_at: '2026-11-02T10:00:00Z',
    updated_at: '2026-11-02T10:00:00Z',
    allocations: [
      {
        id: 'alloc-3',
        organization_id: 'org-1',
        booking_id: 'book-2',
        storage_slot_id: 'slot-1',
        reserved_quantity: '300.00',
        capacity_unit: 'CRATES',
        created_at: '2026-11-02T10:00:00Z',
      },
    ],
  },
];

const createMockAuth = (role: AuthContextModule.UserRole = 'OWNER'): AuthContextModule.AuthContextType => ({
  user: {
    id: 'user-1',
    organization_id: 'org-1',
    email: 'ops@coldchain360.com',
    full_name: 'Warehouse Operations Manager',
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

describe('Phase 5A.4.2 — Storage Booking Management UI', () => {
  beforeEach(() => {
    vi.restoreAllMocks();
  });

  it('renders booking directory table with bookings, badges, and quantities', async () => {
    vi.spyOn(AuthContextModule, 'useAuth').mockReturnValue(createMockAuth('OWNER'));
    vi.spyOn(bookingApi, 'getBookings').mockResolvedValue({
      items: mockBookings,
      total: 2,
      limit: 15,
      offset: 0,
    });
    vi.spyOn(customerApi, 'getCustomers').mockResolvedValue({
      items: mockCustomers,
      total: 1,
      limit: 100,
      offset: 0,
    });
    vi.spyOn(warehouseApi, 'getWarehouses').mockResolvedValue(mockWarehouses);

    const queryClient = createTestQueryClient();
    render(
      <QueryClientProvider client={queryClient}>
        <ToastProvider>
          <MemoryRouter>
            <BookingListPage />
          </MemoryRouter>
        </ToastProvider>
      </QueryClientProvider>
    );

    // Header & List Rendering
    expect(await screen.findByText('Storage Space Bookings')).toBeInTheDocument();
    expect(await screen.findByText('BK-2026-0001')).toBeInTheDocument();
    expect(await screen.findByText('BK-2026-0002')).toBeInTheDocument();
    expect(screen.getByText('Potato')).toBeInTheDocument();
    expect(screen.getByText('500.00 BAGS')).toBeInTheDocument();
    expect(screen.getAllByText('Pending').length).toBeGreaterThanOrEqual(1);
    expect(screen.getAllByText('Confirmed').length).toBeGreaterThanOrEqual(1);
  });

  it('handles booking list empty state', async () => {
    vi.spyOn(AuthContextModule, 'useAuth').mockReturnValue(createMockAuth('OWNER'));
    vi.spyOn(bookingApi, 'getBookings').mockResolvedValue({
      items: [],
      total: 0,
      limit: 15,
      offset: 0,
    });
    vi.spyOn(customerApi, 'getCustomers').mockResolvedValue({ items: [], total: 0, limit: 100, offset: 0 });
    vi.spyOn(warehouseApi, 'getWarehouses').mockResolvedValue([]);

    const queryClient = createTestQueryClient();
    render(
      <QueryClientProvider client={queryClient}>
        <ToastProvider>
          <MemoryRouter>
            <BookingListPage />
          </MemoryRouter>
        </ToastProvider>
      </QueryClientProvider>
    );

    expect(await screen.findByText('No Space Bookings Found')).toBeInTheDocument();
  });

  it('handles booking list error state', async () => {
    vi.spyOn(AuthContextModule, 'useAuth').mockReturnValue(createMockAuth('OWNER'));
    vi.spyOn(bookingApi, 'getBookings').mockRejectedValue(new Error('Network error loading bookings'));
    vi.spyOn(customerApi, 'getCustomers').mockResolvedValue({ items: [], total: 0, limit: 100, offset: 0 });
    vi.spyOn(warehouseApi, 'getWarehouses').mockResolvedValue([]);

    const queryClient = createTestQueryClient();
    render(
      <QueryClientProvider client={queryClient}>
        <ToastProvider>
          <MemoryRouter>
            <BookingListPage />
          </MemoryRouter>
        </ToastProvider>
      </QueryClientProvider>
    );

    expect(await screen.findByText('Failed to Load Bookings')).toBeInTheDocument();
    expect(screen.getByText('Network error loading bookings')).toBeInTheDocument();
  });

  it('respects role-based access control (OWNER can create, STAFF cannot)', async () => {
    // 1. OWNER sees New Booking button
    vi.spyOn(AuthContextModule, 'useAuth').mockReturnValue(createMockAuth('OWNER'));
    vi.spyOn(bookingApi, 'getBookings').mockResolvedValue({
      items: mockBookings,
      total: 2,
      limit: 15,
      offset: 0,
    });
    vi.spyOn(customerApi, 'getCustomers').mockResolvedValue({ items: mockCustomers, total: 1, limit: 100, offset: 0 });
    vi.spyOn(warehouseApi, 'getWarehouses').mockResolvedValue(mockWarehouses);

    const queryClientOwner = createTestQueryClient();
    const { rerender } = render(
      <QueryClientProvider client={queryClientOwner}>
        <ToastProvider>
          <MemoryRouter>
            <BookingListPage />
          </MemoryRouter>
        </ToastProvider>
      </QueryClientProvider>
    );

    expect(await screen.findByRole('button', { name: /New Booking/i })).toBeInTheDocument();

    // 2. STAFF does NOT see New Booking button
    vi.spyOn(AuthContextModule, 'useAuth').mockReturnValue(createMockAuth('STAFF'));
    const queryClientStaff = createTestQueryClient();

    rerender(
      <QueryClientProvider client={queryClientStaff}>
        <ToastProvider>
          <MemoryRouter>
            <BookingListPage />
          </MemoryRouter>
        </ToastProvider>
      </QueryClientProvider>
    );

    await screen.findByText('BK-2026-0001');
    expect(screen.queryByRole('button', { name: /New Booking/i })).not.toBeInTheDocument();
  });

  it('renders booking detail page with allocations and capacity invariant notice', async () => {
    vi.spyOn(AuthContextModule, 'useAuth').mockReturnValue(createMockAuth('OWNER'));
    vi.spyOn(bookingApi, 'getBooking').mockResolvedValue(mockBookings[0]);
    vi.spyOn(customerApi, 'getCustomer').mockResolvedValue(mockCustomers[0]);
    vi.spyOn(warehouseApi, 'getWarehouse').mockResolvedValue(mockWarehouses[0]);

    const queryClient = createTestQueryClient();
    render(
      <QueryClientProvider client={queryClient}>
        <ToastProvider>
          <MemoryRouter initialEntries={['/bookings/book-1']}>
            <Routes>
              <Route path="/bookings/:bookingId" element={<BookingDetailPage />} />
            </Routes>
          </MemoryRouter>
        </ToastProvider>
      </QueryClientProvider>
    );

    // Detail page assertions
    expect(await screen.findByText('Booking BK-2026-0001')).toBeInTheDocument();
    expect(await screen.findByText('Potato')).toBeInTheDocument();
    expect(await screen.findByText('500.00 BAGS')).toBeInTheDocument();
    expect(await screen.findByText('Nashik Agro FPO')).toBeInTheDocument();
    expect(await screen.findByText(/Nashik Central Cold Storage/)).toBeInTheDocument();
    expect(await screen.findByText('Reserved Storage Slot Breakdown (2)')).toBeInTheDocument();
    expect(await screen.findByText('Capacity Hold Invariant')).toBeInTheDocument();
    expect(await screen.findByText('Confirm Booking')).toBeInTheDocument();
    expect(await screen.findByText('Cancel Booking')).toBeInTheDocument();
  });

  it('supports confirm and cancel lifecycle actions on booking detail page', async () => {
    vi.spyOn(AuthContextModule, 'useAuth').mockReturnValue(createMockAuth('OWNER'));
    vi.spyOn(bookingApi, 'getBooking').mockResolvedValue(mockBookings[0]);
    vi.spyOn(customerApi, 'getCustomer').mockResolvedValue(mockCustomers[0]);
    vi.spyOn(warehouseApi, 'getWarehouse').mockResolvedValue(mockWarehouses[0]);

    const confirmSpy = vi.spyOn(bookingApi, 'confirmBooking').mockResolvedValue({
      ...mockBookings[0],
      status: 'CONFIRMED',
    });

    const queryClient = createTestQueryClient();
    render(
      <QueryClientProvider client={queryClient}>
        <ToastProvider>
          <MemoryRouter initialEntries={['/bookings/book-1']}>
            <Routes>
              <Route path="/bookings/:bookingId" element={<BookingDetailPage />} />
            </Routes>
          </MemoryRouter>
        </ToastProvider>
      </QueryClientProvider>
    );

    expect(await screen.findByText('Confirm Booking')).toBeInTheDocument();
    fireEvent.click(screen.getByText('Confirm Booking'));

    // Confirmation dialog appears
    expect(await screen.findByText('Confirm Space Booking')).toBeInTheDocument();
    fireEvent.click(screen.getByText('Confirm Reservation'));

    await waitFor(() => {
      expect(confirmSpy).toHaveBeenCalledWith('book-1');
    });
  });

  it('validates exact allocation sum in BookingFormModal', async () => {
    vi.spyOn(customerApi, 'getCustomers').mockResolvedValue({ items: mockCustomers, total: 1, limit: 100, offset: 0 });
    vi.spyOn(warehouseApi, 'getWarehouses').mockResolvedValue(mockWarehouses);
    vi.spyOn(warehouseApi, 'getWarehouseTree').mockResolvedValue(mockWarehouseTree);

    const queryClient = createTestQueryClient();
    render(
      <QueryClientProvider client={queryClient}>
        <ToastProvider>
          <BookingFormModal isOpen={true} onClose={vi.fn()} />
        </ToastProvider>
      </QueryClientProvider>
    );

    // Initial state: requested quantity empty -> sum not matched
    expect(await screen.findByText('Create Storage Space Booking')).toBeInTheDocument();
    const submitBtn = screen.getByRole('button', { name: /Confirm Booking Reservation/i });
    expect(submitBtn).toBeDisabled();

    // Wait for warehouse options to load
    await screen.findByRole('option', { name: /Nashik Central Cold Storage/i });

    // Select warehouse to load slots
    const whSelect = screen.getByLabelText(/Destination Warehouse/i);
    fireEvent.change(whSelect, { target: { value: 'wh-1' } });

    // Enter requested quantity: 500
    const qtyInput = screen.getByLabelText(/Requested Quantity/i);
    fireEvent.change(qtyInput, { target: { value: '500' } });

    // Wait for slot options to load from tree
    await screen.findByRole('option', { name: /SLOT-A1/i });

    // Allocation default is empty: 0 vs 500 -> warning
    expect(await screen.findByText(/Need to allocate 500.00 more BAGS/i)).toBeInTheDocument();
    expect(submitBtn).toBeDisabled();

    // Enter allocation 1: 500
    const allocQty1 = screen.getByLabelText(/Reserved Qty/i);
    fireEvent.change(allocQty1, { target: { value: '500' } });

    // Now exact match!
    expect(await screen.findByText(/Allocation sum matches requested quantity \(500.00 BAGS\)/i)).toBeInTheDocument();
    expect(submitBtn).not.toBeDisabled();
  });

  it('surfaces backend 409 capacity conflict error clearly', async () => {
    vi.spyOn(customerApi, 'getCustomers').mockResolvedValue({ items: mockCustomers, total: 1, limit: 100, offset: 0 });
    vi.spyOn(warehouseApi, 'getWarehouses').mockResolvedValue(mockWarehouses);
    vi.spyOn(warehouseApi, 'getWarehouseTree').mockResolvedValue(mockWarehouseTree);

    // Mock 409 Conflict
    vi.spyOn(bookingApi, 'createBooking').mockRejectedValue({
      response: {
        status: 409,
        data: {
          detail: "Insufficient capacity in storage slot 'SLOT-A1'. Available: 100.00 BAGS, Requested: 500.00 BAGS.",
        },
      },
    });

    const queryClient = createTestQueryClient();
    render(
      <QueryClientProvider client={queryClient}>
        <ToastProvider>
          <BookingFormModal isOpen={true} onClose={vi.fn()} />
        </ToastProvider>
      </QueryClientProvider>
    );

    // Wait for customer and warehouse options to load
    await screen.findByRole('option', { name: /Nashik Agro FPO/i });
    await screen.findByRole('option', { name: /Nashik Central Cold Storage/i });

    // Fill form
    fireEvent.change(screen.getByLabelText(/Delivering Customer/i), { target: { value: 'cust-1' } });
    fireEvent.change(screen.getByLabelText(/Destination Warehouse/i), { target: { value: 'wh-1' } });
    fireEvent.change(screen.getByLabelText(/^Commodity/i), { target: { value: 'Potato' } });
    fireEvent.change(screen.getByLabelText(/Requested Quantity/i), { target: { value: '500' } });

    // Wait for slot options to load from tree
    await screen.findByRole('option', { name: /SLOT-A1/i });

    fireEvent.change(screen.getByLabelText(/Slot #1/i), { target: { value: 'slot-1' } });
    fireEvent.change(screen.getByLabelText(/Reserved Qty/i), { target: { value: '500' } });

    // Submit
    const submitBtn = screen.getByRole('button', { name: /Confirm Booking Reservation/i });
    expect(submitBtn).not.toBeDisabled();
    fireEvent.click(submitBtn);

    // 409 error appears
    expect(
      await screen.findByText(/Insufficient capacity in storage slot 'SLOT-A1'/i)
    ).toBeInTheDocument();
  });
});
