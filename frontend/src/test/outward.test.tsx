import { describe, it, expect, vi, beforeEach } from 'vitest';
import { render, screen, fireEvent, waitFor } from '@testing-library/react';
import { MemoryRouter, Routes, Route } from 'react-router-dom';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import * as AuthContextModule from '../context/AuthContext';
import { outwardApi } from '../api/outwardApi';
import { customerApi } from '../api/customerApi';
import { warehouseApi } from '../api/warehouseApi';
import { apiClient } from '../api/client';
import { OutwardOrderListPage } from '../pages/outward/OutwardOrderListPage';
import { OutwardOrderDetailPage } from '../pages/outward/OutwardOrderDetailPage';
import { OutwardDispatchDetailPage } from '../pages/outward/OutwardDispatchDetailPage';
import { GatePassDetailPage } from '../pages/outward/GatePassDetailPage';
import { OutwardOrderFormModal } from '../components/outward/OutwardOrderFormModal';
import { CreateDispatchModal } from '../components/outward/CreateDispatchModal';
import { DispatchLogisticsModal } from '../components/outward/DispatchLogisticsModal';
import { ReturnToStockModal } from '../components/outward/ReturnToStockModal';
import { ToastProvider } from '../components/common/Toast';
import {
  OutwardOrderResponse,
  OutwardOrderListResponse,
  OutwardDispatchResponse,
  OutwardDispatchListResponse,
  GatePassResponse,
  GatePassListResponse,
  PickSheetResponse,
} from '../types/outward';
import { Customer } from '../types/customer';
import { Warehouse } from '../types/warehouse';
import { BatchListResponse } from '../types/inventory';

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

// Mock Outward Orders
const mockOrderDraft: OutwardOrderResponse = {
  id: 'ord-1',
  organization_id: 'org-1',
  order_number: 'ORD-2026-0001',
  customer_id: 'cust-1',
  warehouse_id: 'wh-1',
  order_date: '2026-11-08',
  status: 'DRAFT',
  requested_dispatch_date: '2026-11-12',
  notes: 'Cold transport requested',
  created_by_user_id: 'user-1',
  confirmed_by_user_id: null,
  confirmed_at: null,
  created_at: '2026-11-08T10:00:00Z',
  updated_at: '2026-11-08T10:00:00Z',
  lines: [
    {
      id: 'line-1',
      organization_id: 'org-1',
      order_id: 'ord-1',
      commodity: 'Potato',
      variety: 'Kufri Jyoti',
      grade: 'Grade A',
      requested_quantity: '500.00',
      allocated_quantity: '0.00',
      dispatched_quantity: '0.00',
      unit: 'BAGS',
      created_at: '2026-11-08T10:00:00Z',
      updated_at: '2026-11-08T10:00:00Z',
    },
  ],
};

const mockOrderConfirmed: OutwardOrderResponse = {
  ...mockOrderDraft,
  status: 'CONFIRMED',
  confirmed_by_user_id: 'mgr-1',
  confirmed_at: '2026-11-08T10:30:00Z',
};

// Mock Outward Dispatches
const mockDispatchDraft: OutwardDispatchResponse = {
  id: 'disp-1',
  organization_id: 'org-1',
  dispatch_number: 'DSP-2026-0001',
  order_id: 'ord-1',
  customer_id: 'cust-1',
  warehouse_id: 'wh-1',
  status: 'DRAFT',
  unit: 'BAGS',
  vehicle_number: 'MH-15-AB-1234',
  driver_name: 'Ramesh Kumar',
  driver_phone: '+919811122233',
  transporter_name: 'Kisan Cold Logistics',
  weighbridge_slip_number: 'WB-OUT-001',
  gross_weight: '34000.00',
  tare_weight: '10000.00',
  net_weight: '24000.00',
  weight_unit: 'KG',
  dispatched_at: null,
  dispatched_by_user_id: null,
  created_by_user_id: 'user-1',
  remarks: 'Fragile dispatch',
  created_at: '2026-11-08T11:00:00Z',
  updated_at: '2026-11-08T11:00:00Z',
  items: [
    {
      id: 'disp-item-1',
      organization_id: 'org-1',
      dispatch_id: 'disp-1',
      order_line_id: 'line-1',
      batch_id: 'batch-1',
      batch_number: 'BATCH-2026-P01',
      commodity: 'Potato',
      variety: 'Kufri Jyoti',
      storage_slot_id: 'slot-1',
      storage_slot_code: 'SLOT-A1',
      allocated_quantity: '500.00',
      picked_quantity: '0.00',
      dispatched_quantity: '0.00',
      returned_quantity: '0.00',
      remaining_returnable: '0.00',
      unit: 'BAGS',
      created_at: '2026-11-08T11:00:00Z',
      updated_at: '2026-11-08T11:00:00Z',
    },
  ],
  gate_pass_id: null,
  gate_pass_number: null,
};

const mockDispatchPicked: OutwardDispatchResponse = {
  ...mockDispatchDraft,
  status: 'PICKED',
  items: [
    {
      ...mockDispatchDraft.items[0],
      picked_quantity: '480.00',
    },
  ],
};

const mockDispatchDispatched: OutwardDispatchResponse = {
  ...mockDispatchPicked,
  status: 'DISPATCHED',
  dispatched_at: '2026-11-08T14:00:00Z',
  dispatched_by_user_id: 'mgr-1',
  gate_pass_id: 'gp-1',
  gate_pass_number: 'GP-2026-0001',
  items: [
    {
      ...mockDispatchPicked.items[0],
      dispatched_quantity: '480.00',
      remaining_returnable: '480.00',
    },
  ],
};

// Mock Gate Pass
const mockGatePassIssued: GatePassResponse = {
  id: 'gp-1',
  organization_id: 'org-1',
  gate_pass_number: 'GP-2026-0001',
  dispatch_id: 'disp-1',
  dispatch_number: 'DSP-2026-0001',
  warehouse_id: 'wh-1',
  warehouse_name: 'Nashik Central Cold Storage',
  status: 'ISSUED',
  vehicle_number: 'MH-15-AB-1234',
  driver_name: 'Ramesh Kumar',
  driver_phone: '+919811122233',
  net_weight: '24000.00',
  total_quantity: '480.00',
  unit: 'BAGS',
  tallies: [
    {
      commodity: 'Potato',
      variety: 'Kufri Jyoti',
      grade: 'Grade A',
      loaded_quantity: '480.00',
      unit: 'BAGS',
    },
  ],
  issued_at: '2026-11-08T14:00:00Z',
  issued_by_user_id: 'user-1',
  departed_at: null,
  gate_remarks: null,
  created_at: '2026-11-08T14:00:00Z',
  updated_at: '2026-11-08T14:00:00Z',
};

const mockPickSheet: PickSheetResponse = {
  dispatch_id: 'disp-1',
  dispatch_number: 'DSP-2026-0001',
  order_number: 'ORD-2026-0001',
  warehouse_id: 'wh-1',
  warehouse_name: 'Nashik Central Cold Storage',
  customer_id: 'cust-1',
  customer_name: 'Nashik Agro FPO',
  status: 'PICKING',
  unit: 'BAGS',
  tasks: [
    {
      item_id: 'disp-item-1',
      order_line_id: 'line-1',
      chamber_id: 'ch-1',
      chamber_name: 'Chamber 1',
      floor_id: 'fl-1',
      floor_number: 1,
      storage_slot_id: 'slot-1',
      storage_slot_code: 'SLOT-A1',
      batch_id: 'batch-1',
      batch_number: 'BATCH-2026-P01',
      commodity: 'Potato',
      variety: 'Kufri Jyoti',
      grade: 'Grade A',
      allocated_quantity: '500.00',
      unit: 'BAGS',
    },
  ],
};

const mockBatches: BatchListResponse = {
  items: [
    {
      id: 'batch-1',
      organization_id: 'org-1',
      customer_id: 'cust-1',
      batch_number: 'BATCH-2026-P01',
      commodity: 'Potato',
      variety: 'Kufri Jyoti',
      grade: 'Grade A',
      status: 'ACTIVE',
      original_quantity: '1000.00',
      current_quantity: '1000.00',
      unit: 'BAGS',
      received_date: '2026-10-01',
      created_at: '2026-10-01T10:00:00Z',
      updated_at: '2026-10-01T10:00:00Z',
      locations: [
        {
          id: 'loc-1',
          batch_id: 'batch-1',
          storage_slot_id: 'slot-1',
          storage_slot_code: 'SLOT-A1',
          current_quantity: '500.00',
          unit: 'BAGS',
        },
      ],
    },
  ],
  total: 1,
  limit: 100,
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

describe('Phase 5A.4.4: Outward Dispatch Orders, Batch Picking & Gate-Out UI', () => {
  beforeEach(() => {
    vi.clearAllMocks();

    // Default Auth: WAREHOUSE_MANAGER
    vi.spyOn(AuthContextModule, 'useAuth').mockReturnValue(createMockAuth('WAREHOUSE_MANAGER'));

    // Master data
    vi.spyOn(customerApi, 'getCustomers').mockResolvedValue({
      items: mockCustomers,
      total: 1,
      limit: 100,
      offset: 0,
    });
    vi.spyOn(customerApi, 'getCustomer').mockResolvedValue(mockCustomers[0]);
    vi.spyOn(warehouseApi, 'getWarehouses').mockResolvedValue(mockWarehouses);
    vi.spyOn(warehouseApi, 'getWarehouse').mockResolvedValue(mockWarehouses[0]);

    // Outward API mocks
    vi.spyOn(outwardApi, 'getOutwardOrders').mockResolvedValue({
      items: [mockOrderDraft],
      total: 1,
      limit: 20,
      offset: 0,
    } as OutwardOrderListResponse);

    vi.spyOn(outwardApi, 'getOutwardOrder').mockResolvedValue(mockOrderDraft);

    vi.spyOn(outwardApi, 'getOutwardDispatches').mockResolvedValue({
      items: [mockDispatchDraft],
      total: 1,
      limit: 20,
      offset: 0,
    } as OutwardDispatchListResponse);

    vi.spyOn(outwardApi, 'getOutwardDispatch').mockResolvedValue(mockDispatchDraft);

    vi.spyOn(outwardApi, 'getGatePasses').mockResolvedValue({
      items: [mockGatePassIssued],
      total: 1,
      limit: 20,
      offset: 0,
    } as GatePassListResponse);

    vi.spyOn(outwardApi, 'getGatePass').mockResolvedValue(mockGatePassIssued);
    vi.spyOn(outwardApi, 'getDispatchPickSheet').mockResolvedValue(mockPickSheet);

    vi.spyOn(apiClient, 'get').mockImplementation(async (url: string) => {
      if (url.includes('/api/v1/inventory/batches')) {
        return { data: mockBatches };
      }
      return { data: {} };
    });
  });

  it('renders OutwardOrderListPage with order directory, status badges, and tab navigation', async () => {
    const queryClient = createTestQueryClient();

    render(
      <QueryClientProvider client={queryClient}>
        <ToastProvider>
          <MemoryRouter initialEntries={['/outward']}>
            <OutwardOrderListPage />
          </MemoryRouter>
        </ToastProvider>
      </QueryClientProvider>
    );

    // Header & action button
    expect(await screen.findByText('Outward Fulfillment & Dispatch')).toBeInTheDocument();
    expect(screen.getByRole('button', { name: /New Outward Order/i })).toBeInTheDocument();

    // Directory items
    expect(await screen.findByText('ORD-2026-0001')).toBeInTheDocument();
    expect(screen.getByText('Draft')).toBeInTheDocument();
    expect(screen.getByText('500.00 BAGS')).toBeInTheDocument();

    // Switch to Dispatches tab
    const dispatchesTab = screen.getByRole('button', { name: /Dispatches/i });
    fireEvent.click(dispatchesTab);

    expect(await screen.findByText('DSP-2026-0001')).toBeInTheDocument();
    expect(screen.getByText('MH-15-AB-1234')).toBeInTheDocument();

    // Switch to Gate Passes tab
    const gatePassesTab = screen.getByRole('button', { name: /Security Gate Passes/i });
    fireEvent.click(gatePassesTab);

    expect(await screen.findByText('GP-2026-0001')).toBeInTheDocument();
    expect(screen.getByText('Issued (At Dock)')).toBeInTheDocument();
  });

  it('renders OutwardOrderFormModal and validates required multi-line produce request', async () => {
    const createOrderSpy = vi.spyOn(outwardApi, 'createOutwardOrder').mockResolvedValue(mockOrderDraft);

    const handleClose = vi.fn();
    const handleSuccess = vi.fn();

    render(
      <QueryClientProvider client={createTestQueryClient()}>
        <ToastProvider>
          <OutwardOrderFormModal
            isOpen={true}
            onClose={handleClose}
            onSuccess={handleSuccess}
          />
        </ToastProvider>
      </QueryClientProvider>
    );

    expect(await screen.findByText(/Create Customer Outward Order/i)).toBeInTheDocument();

    // Wait for customer and warehouse select options to populate
    expect(await screen.findByRole('option', { name: /Nashik Agro FPO/i })).toBeInTheDocument();
    expect(screen.getByRole('option', { name: /Nashik Central Cold Storage/i })).toBeInTheDocument();

    // Fill customer & warehouse
    fireEvent.change(screen.getByLabelText(/Requesting Customer/i), { target: { value: 'cust-1' } });
    fireEvent.change(screen.getByLabelText(/Fulfillment Warehouse/i), { target: { value: 'wh-1' } });

    // Fill produce line
    fireEvent.change(screen.getByLabelText(/Commodity/i), { target: { value: 'Potato' } });
    fireEvent.change(screen.getByLabelText(/Variety/i), { target: { value: 'Kufri Jyoti' } });
    fireEvent.change(screen.getByLabelText(/Requested Quantity/i), { target: { value: '350.00' } });

    // Submit form
    const submitBtn = screen.getByRole('button', { name: /Create Outward Order/i });
    fireEvent.click(submitBtn);

    await waitFor(() => {
      expect(createOrderSpy).toHaveBeenCalledWith(
        expect.objectContaining({
          customer_id: 'cust-1',
          warehouse_id: 'wh-1',
          lines: [
            expect.objectContaining({
              commodity: 'Potato',
              variety: 'Kufri Jyoti',
              requested_quantity: '350.00',
              unit: 'BAGS',
            }),
          ],
        })
      );
      expect(handleSuccess).toHaveBeenCalled();
    });
  });

  it('renders OutwardOrderDetailPage and supports manager confirmation', async () => {
    const confirmSpy = vi.spyOn(outwardApi, 'confirmOutwardOrder').mockResolvedValue(mockOrderConfirmed);

    const queryClient = createTestQueryClient();

    render(
      <QueryClientProvider client={queryClient}>
        <ToastProvider>
          <MemoryRouter initialEntries={['/outward/orders/ord-1']}>
            <Routes>
              <Route path="/outward/orders/:orderId" element={<OutwardOrderDetailPage />} />
            </Routes>
          </MemoryRouter>
        </ToastProvider>
      </QueryClientProvider>
    );

    expect(await screen.findByRole('heading', { name: 'ORD-2026-0001' })).toBeInTheDocument();
    const confirmButtons = screen.getAllByRole('button', { name: /Confirm Order/i });
    expect(confirmButtons.length).toBeGreaterThanOrEqual(1);
    expect(screen.getByRole('button', { name: /Cancel Order/i })).toBeInTheDocument();

    // Click Confirm Order on header
    fireEvent.click(confirmButtons[0]);

    // Confirm inside modal
    expect(await screen.findByText(/Are you sure you want to confirm this outward order\?/i)).toBeInTheDocument();
    const dialogConfirmBtns = screen.getAllByRole('button', { name: /Confirm Order/i });
    // Click the dialog confirm button (the last one)
    fireEvent.click(dialogConfirmBtns[dialogConfirmBtns.length - 1]);

    await waitFor(() => {
      expect(confirmSpy).toHaveBeenCalledWith('ord-1');
    });
  });

  it('blocks STAFF from confirming or cancelling outward orders', async () => {
    vi.spyOn(AuthContextModule, 'useAuth').mockReturnValue(createMockAuth('STAFF'));

    render(
      <QueryClientProvider client={createTestQueryClient()}>
        <ToastProvider>
          <MemoryRouter initialEntries={['/outward/orders/ord-1']}>
            <Routes>
              <Route path="/outward/orders/:orderId" element={<OutwardOrderDetailPage />} />
            </Routes>
          </MemoryRouter>
        </ToastProvider>
      </QueryClientProvider>
    );

    expect(await screen.findByRole('heading', { name: 'ORD-2026-0001' })).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: /Confirm Order/i })).not.toBeInTheDocument();
    expect(screen.queryByRole('button', { name: /Cancel Order/i })).not.toBeInTheDocument();
  });

  it('renders CreateDispatchModal and submits automatic FIFO dispatch reservation', async () => {
    const createDispatchSpy = vi.spyOn(outwardApi, 'createOutwardDispatch').mockResolvedValue(mockDispatchDraft);

    const handleClose = vi.fn();
    const handleSuccess = vi.fn();

    render(
      <QueryClientProvider client={createTestQueryClient()}>
        <ToastProvider>
          <CreateDispatchModal
            isOpen={true}
            onClose={handleClose}
            order={mockOrderConfirmed}
            onSuccess={handleSuccess}
          />
        </ToastProvider>
      </QueryClientProvider>
    );

    expect(await screen.findByText(/Create Outward Dispatch/i)).toBeInTheDocument();
    expect(screen.getByText(/Automatic FIFO Allocation/i)).toBeInTheDocument();

    // Fill logistics details
    fireEvent.change(screen.getByLabelText(/Vehicle Registration #/i), { target: { value: 'MH-15-AB-1234' } });
    fireEvent.change(screen.getByLabelText(/Driver Name/i), { target: { value: 'Ramesh Kumar' } });

    // Submit
    const submitBtn = screen.getByRole('button', { name: /Create Dispatch & Reserve Stock/i });
    fireEvent.click(submitBtn);

    await waitFor(() => {
      expect(createDispatchSpy).toHaveBeenCalledWith(
        expect.objectContaining({
          order_id: 'ord-1',
          auto_allocate_fifo: true,
          vehicle_number: 'MH-15-AB-1234',
          driver_name: 'Ramesh Kumar',
        })
      );
      expect(handleSuccess).toHaveBeenCalled();
    });
  });

  it('renders OutwardDispatchDetailPage, prints pick sheet, and confirms pick with short-pick adjustment', async () => {
    vi.spyOn(outwardApi, 'getOutwardDispatch').mockResolvedValue(mockDispatchDraft);
    const pickSheetSpy = vi.spyOn(outwardApi, 'getDispatchPickSheet').mockResolvedValue(mockPickSheet);
    const confirmPickSpy = vi.spyOn(outwardApi, 'confirmDispatchPick').mockResolvedValue(mockDispatchPicked);

    const printSpy = vi.spyOn(window, 'print').mockImplementation(() => {});

    render(
      <QueryClientProvider client={createTestQueryClient()}>
        <ToastProvider>
          <MemoryRouter initialEntries={['/outward/dispatches/disp-1']}>
            <Routes>
              <Route path="/outward/dispatches/:dispatchId" element={<OutwardDispatchDetailPage />} />
            </Routes>
          </MemoryRouter>
        </ToastProvider>
      </QueryClientProvider>
    );

    expect(await screen.findByRole('heading', { name: 'DSP-2026-0001' })).toBeInTheDocument();
    expect(screen.getByRole('button', { name: /Print Pick Sheet/i })).toBeInTheDocument();

    // Click Print Pick Sheet
    fireEvent.click(screen.getByRole('button', { name: /Print Pick Sheet/i }));

    await waitFor(() => {
      expect(pickSheetSpy).toHaveBeenCalledWith('disp-1');
      expect(printSpy).toHaveBeenCalled();
    });

    // Click Confirm Pick to open modal
    fireEvent.click(screen.getByRole('button', { name: /Confirm Pick/i }));

    expect(await screen.findByText(/Confirm Physical Pick Tallies/i)).toBeInTheDocument();

    // Enter short-pick quantity: 480 instead of 500
    const pickInput = screen.getByDisplayValue('500.00');
    fireEvent.change(pickInput, { target: { value: '480.00' } });

    // Submit pick verification
    fireEvent.click(screen.getByRole('button', { name: /Confirm Pick & Stage Stock/i }));

    await waitFor(() => {
      expect(confirmPickSpy).toHaveBeenCalledWith('disp-1', {
        items: [
          {
            item_id: 'disp-item-1',
            picked_quantity: '480.00',
          },
        ],
      });
    });

    printSpy.mockRestore();
  });

  it('updates dispatch logistics and scale weighbridge readings in DispatchLogisticsModal', async () => {
    const updateLogisticsSpy = vi.spyOn(outwardApi, 'updateDispatchLogistics').mockResolvedValue({
      ...mockDispatchPicked,
      weighbridge_slip_number: 'WB-OUT-999',
      gross_weight: '35000.00',
      tare_weight: '10000.00',
      net_weight: '25000.00',
    });

    const handleClose = vi.fn();
    const handleSuccess = vi.fn();

    render(
      <QueryClientProvider client={createTestQueryClient()}>
        <ToastProvider>
          <DispatchLogisticsModal
            isOpen={true}
            onClose={handleClose}
            dispatch={mockDispatchPicked}
            onSuccess={handleSuccess}
          />
        </ToastProvider>
      </QueryClientProvider>
    );

    expect(await screen.findByText(/Update Logistics & Weighbridge/i)).toBeInTheDocument();

    // Enter gross & tare
    fireEvent.change(screen.getByLabelText(/Gross Weight/i), { target: { value: '35000.00' } });
    fireEvent.change(screen.getByLabelText(/Tare Weight/i), { target: { value: '10000.00' } });

    expect(await screen.findByText(/25000\.00 KG/i)).toBeInTheDocument();

    // Save logistics
    fireEvent.click(screen.getByRole('button', { name: /Save Logistics & Weights/i }));

    await waitFor(() => {
      expect(updateLogisticsSpy).toHaveBeenCalledWith(
        'disp-1',
        expect.objectContaining({
          gross_weight: '35000.00',
          tare_weight: '10000.00',
          weight_unit: 'KG',
        })
      );
      expect(handleSuccess).toHaveBeenCalled();
    });
  });

  it('renders DispatchAuthorizationDialog with 4-step atomic stock deduction details and executes authorization', async () => {
    vi.spyOn(outwardApi, 'getOutwardDispatch').mockResolvedValue(mockDispatchPicked);
    const authorizeSpy = vi.spyOn(outwardApi, 'authorizeDispatch').mockResolvedValue(mockDispatchDispatched);

    render(
      <QueryClientProvider client={createTestQueryClient()}>
        <ToastProvider>
          <MemoryRouter initialEntries={['/outward/dispatches/disp-1']}>
            <Routes>
              <Route path="/outward/dispatches/:dispatchId" element={<OutwardDispatchDetailPage />} />
            </Routes>
          </MemoryRouter>
        </ToastProvider>
      </QueryClientProvider>
    );

    // Picked dispatch shows Authorize & Issue Gate Pass button for manager
    const authBtns = await screen.findAllByRole('button', { name: /Authorize & Issue Gate Pass/i });
    expect(authBtns.length).toBeGreaterThanOrEqual(1);

    fireEvent.click(authBtns[0]);

    // Dialog opens with atomic stock deduction notices
    expect(await screen.findByText('Authorize Outward Dispatch & Issue Gate Pass')).toBeInTheDocument();
    expect(screen.getByText(/Deducts physical inventory from batch locations under row locks/i)).toBeInTheDocument();
    expect(screen.getByText(/Appends immutable/i)).toBeInTheDocument();

    // Confirm authorization (last button with that name in the dialog)
    const modalAuthBtns = screen.getAllByRole('button', { name: /Authorize & Issue Gate Pass/i });
    fireEvent.click(modalAuthBtns[modalAuthBtns.length - 1]);

    await waitFor(() => {
      expect(authorizeSpy).toHaveBeenCalledWith('disp-1');
    });
  });

  it('renders GatePassDetailPage, printable GatePassSlip, and records vehicle gate exit', async () => {
    vi.spyOn(AuthContextModule, 'useAuth').mockReturnValue(createMockAuth('STAFF'));
    vi.spyOn(outwardApi, 'getGatePass').mockResolvedValue(mockGatePassIssued);
    const recordExitSpy = vi.spyOn(outwardApi, 'recordGatePassExit').mockResolvedValue({
      ...mockGatePassIssued,
      status: 'DEPARTED',
      departed_at: '2026-11-08T16:00:00Z',
    });

    render(
      <QueryClientProvider client={createTestQueryClient()}>
        <ToastProvider>
          <MemoryRouter initialEntries={['/outward/gate-passes/gp-1']}>
            <Routes>
              <Route path="/outward/gate-passes/:gatePassId" element={<GatePassDetailPage />} />
            </Routes>
          </MemoryRouter>
        </ToastProvider>
      </QueryClientProvider>
    );

    expect((await screen.findAllByText('GP-2026-0001')).length).toBeGreaterThanOrEqual(1);
    expect(screen.getByText('Official Security Gate Pass')).toBeInTheDocument();
    expect(screen.getByText('24000.00 KG')).toBeInTheDocument();
    expect(screen.getAllByText('480.00').length).toBeGreaterThanOrEqual(1);
    expect(screen.getByRole('button', { name: /Record Vehicle Exit/i })).toBeInTheDocument();

    // Record exit
    fireEvent.click(screen.getByRole('button', { name: /Record Vehicle Exit/i }));

    expect(await screen.findByText(/Confirm Gate-Out for/i)).toBeInTheDocument();

    fireEvent.change(screen.getByPlaceholderText(/e\.g\. Visual cargo seal verified intact/i), {
      target: { value: 'Driver physical count verified, exit permitted.' },
    });

    fireEvent.click(screen.getByRole('button', { name: /Confirm Vehicle Departure/i }));

    await waitFor(() => {
      expect(recordExitSpy).toHaveBeenCalledWith('gp-1', {
        gate_remarks: 'Driver physical count verified, exit permitted.',
      });
    });
  });

  it('renders ReturnToStockModal and enforces condition tracking and minimum 10-char reason', async () => {
    const returnSpy = vi.spyOn(outwardApi, 'returnToStock').mockResolvedValue({
      ...mockDispatchDispatched,
      status: 'PARTIALLY_RETURNED',
    });

    const handleClose = vi.fn();
    const handleSuccess = vi.fn();

    render(
      <QueryClientProvider client={createTestQueryClient()}>
        <ToastProvider>
          <ReturnToStockModal
            isOpen={true}
            onClose={handleClose}
            dispatch={mockDispatchDispatched}
            onSuccess={handleSuccess}
          />
        </ToastProvider>
      </QueryClientProvider>
    );

    expect(await screen.findByText(/Pre-Departure Return to Stock/i)).toBeInTheDocument();

    // Check validation on short reason
    fireEvent.change(screen.getByLabelText(/Mandatory Operational Reason for Return/i), { target: { value: 'short' } });
    fireEvent.click(screen.getByRole('button', { name: /Process Return to Stock/i }));

    expect(await screen.findByText(/Mandatory return reason must be at least 10 characters/i)).toBeInTheDocument();

    // Fill valid reason and change condition to QUARANTINE
    fireEvent.change(screen.getByLabelText(/Mandatory Operational Reason for Return/i), {
      target: { value: 'Customer rejected 20 bags due to packaging condensation.' },
    });
    fireEvent.change(screen.getByLabelText(/Produce Condition/i), { target: { value: 'QUARANTINE' } });
    fireEvent.change(screen.getByLabelText(/Return Quantity/i), { target: { value: '20.00' } });

    fireEvent.click(screen.getByRole('button', { name: /Process Return to Stock/i }));

    await waitFor(() => {
      expect(returnSpy).toHaveBeenCalledWith(
        'disp-1',
        expect.objectContaining({
          reason: 'Customer rejected 20 bags due to packaging condensation.',
          items: [
            expect.objectContaining({
              dispatch_item_id: 'disp-item-1',
              returned_quantity: '20.00',
              condition: 'QUARANTINE',
            }),
          ],
        })
      );
      expect(handleSuccess).toHaveBeenCalled();
    });
  });

  it('surfaces backend 409 conflict error clearly on insufficient stock or state mismatch', async () => {
    vi.spyOn(outwardApi, 'getOutwardDispatch').mockResolvedValue(mockDispatchPicked);

    // Mock 409 error on authorize
    vi.spyOn(outwardApi, 'authorizeDispatch').mockRejectedValue({
      response: {
        status: 409,
        data: {
          detail: 'Insufficient unreserved stock in slot SLOT-A1. Required: 480.00 BAGS, Available: 400.00 BAGS.',
        },
      },
    });

    render(
      <QueryClientProvider client={createTestQueryClient()}>
        <ToastProvider>
          <MemoryRouter initialEntries={['/outward/dispatches/disp-1']}>
            <Routes>
              <Route path="/outward/dispatches/:dispatchId" element={<OutwardDispatchDetailPage />} />
            </Routes>
          </MemoryRouter>
        </ToastProvider>
      </QueryClientProvider>
    );

    const authBtns = await screen.findAllByRole('button', { name: /Authorize & Issue Gate Pass/i });
    expect(authBtns.length).toBeGreaterThanOrEqual(1);

    fireEvent.click(authBtns[0]);
    expect(await screen.findByText('Authorize Outward Dispatch & Issue Gate Pass')).toBeInTheDocument();

    const modalAuthBtns = screen.getAllByRole('button', { name: /Authorize & Issue Gate Pass/i });
    fireEvent.click(modalAuthBtns[modalAuthBtns.length - 1]);

    expect(await screen.findByText(/Insufficient unreserved stock in slot SLOT-A1/i)).toBeInTheDocument();
  });
});
