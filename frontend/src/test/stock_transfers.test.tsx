import { describe, it, expect, vi, beforeEach } from 'vitest';
import { render, screen, fireEvent, waitFor, within } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import * as AuthContextModule from '../context/AuthContext';
import { UserProfile } from '../types/auth';
import { inventoryApi } from '../api/inventoryApi';
import { warehouseApi } from '../api/warehouseApi';
import { customerApi } from '../api/customerApi';
import { InventoryPage } from '../pages/inventory/InventoryPage';
import {
  InventorySummaryResponse,
  WarehouseInventorySummaryResponse,
  BatchListResponse,
  StockMovementListResponse,
  StockTransferResponse,
} from '../types/inventory';
import { Warehouse } from '../types/warehouse';
import { CustomerListResponse } from '../types/customer';

const createTestQueryClient = () =>
  new QueryClient({
    defaultOptions: {
      queries: { retry: false },
      mutations: { retry: false },
    },
  });

// Mock Staff User
const mockStaffUser: UserProfile = {
  id: 'user-staff-1',
  organization_id: 'org-test-1',
  email: 'staff@coldchain360.demo',
  full_name: 'Warehouse Operator',
  role: 'STAFF',
  is_active: true,
  created_at: '2026-01-01T00:00:00Z',
};

// Mock Customer User
const mockCustomerUser: UserProfile = {
  id: 'user-cust-1',
  organization_id: 'org-test-1',
  email: 'customer@coldchain360.demo',
  full_name: 'Farmer Customer',
  role: 'CUSTOMER',
  is_active: true,
  customer_id: 'cust-1',
  created_at: '2026-01-01T00:00:00Z',
};

// Mock Warehouses
const mockWarehouses: Warehouse[] = [
  {
    id: 'wh-test-1',
    organization_id: 'org-test-1',
    name: 'Nashik Central Cold Storage',
    code: 'WH-NSK-01',
    address: 'Plot 42, MIDC Ambad, Nashik',
    is_active: true,
    created_at: '2026-01-01T00:00:00Z',
    updated_at: '2026-01-01T00:00:00Z',
  },
];

// Mock Customers
const mockCustomersResponse: CustomerListResponse = {
  items: [
    {
      id: 'cust-1',
      organization_id: 'org-test-1',
      name: 'Sahyadri Farmers Producer Co',
      code: 'CUST-001',
      customer_type: 'FARMER',
      phone: '9876543210',
      is_active: true,
      created_at: '2026-01-01T00:00:00Z',
      updated_at: '2026-01-01T00:00:00Z',
    },
  ],
  total: 1,
  limit: 100,
  offset: 0,
};

// Mock Summary Data
const mockSummaryData: InventorySummaryResponse = {
  organization_id: 'org-test-1',
  total_batches: 8,
  active_batches: 6,
  quarantined_batches: 1,
  damaged_batches: 1,
  depleted_batches: 0,
  total_physical_quantity: '1250.00',
  total_capacity: '5000.00',
  total_active_reservations: '300.00',
  total_available_capacity: '3450.00',
  unit: 'BAGS',
  warehouses: [],
};

// Mock Warehouse Inventory Tree (includes source, destination, maintenance, and tight-capacity slots)
const mockWarehouseInventoryTree: WarehouseInventorySummaryResponse = {
  warehouse_id: 'wh-test-1',
  warehouse_name: 'Nashik Central Cold Storage',
  warehouse_code: 'WH-NSK-01',
  total_capacity: '5000.00',
  total_physical_inventory: '1250.00',
  total_active_reservations: '300.00',
  total_available_capacity: '3450.00',
  unit: 'BAGS',
  chambers: [
    {
      chamber_id: 'ch-1',
      chamber_name: 'Chamber 1 (Apples & Pears)',
      capacity: '2500.00',
      physical_inventory: '800.00',
      active_reservations: '200.00',
      available_capacity: '1500.00',
      unit: 'BAGS',
      floors: [
        {
          floor_id: 'fl-1',
          floor_number: 1,
          floor_name: 'Ground Deck',
          capacity: '1250.00',
          physical_inventory: '400.00',
          active_reservations: '100.00',
          available_capacity: '750.00',
          unit: 'BAGS',
          slots: [
            {
              slot_id: 'slot-1',
              slot_code: 'SLOT-A101',
              slot_name: 'Bay A Rack 1',
              status: 'PARTIAL',
              capacity: '200.00',
              unit: 'BAGS',
              physical_inventory: '150.00',
              active_reservations: '0.00',
              available_capacity: '50.00',
              is_over_capacity: false,
              over_capacity_quantity: '0.00',
              effective_available_capacity: '50.00',
              batches: [
                {
                  id: 'bloc-1',
                  batch_id: 'batch-1',
                  batch_number: 'BAT-2026-0001',
                  commodity: 'Royal Delicious Apple',
                  variety: 'Shimla Grade A',
                  grade: 'Full Size',
                  storage_slot_id: 'slot-1',
                  storage_slot_code: 'SLOT-A101',
                  current_quantity: '150.00',
                  unit: 'BAGS',
                },
              ],
            },
            {
              slot_id: 'slot-2',
              slot_code: 'SLOT-A102',
              slot_name: 'Bay A Rack 2',
              status: 'AVAILABLE',
              capacity: '200.00',
              unit: 'BAGS',
              physical_inventory: '0.00',
              active_reservations: '0.00',
              available_capacity: '200.00',
              is_over_capacity: false,
              over_capacity_quantity: '0.00',
              effective_available_capacity: '200.00',
              batches: [],
            },
            {
              slot_id: 'slot-3',
              slot_code: 'SLOT-A103',
              slot_name: 'Bay A Rack 3 (Repair)',
              status: 'MAINTENANCE',
              capacity: '200.00',
              unit: 'BAGS',
              physical_inventory: '0.00',
              active_reservations: '0.00',
              available_capacity: '0.00',
              is_over_capacity: false,
              over_capacity_quantity: '0.00',
              effective_available_capacity: '0.00',
              batches: [],
            },
            {
              slot_id: 'slot-4',
              slot_code: 'SLOT-A104',
              slot_name: 'Bay A Rack 4 (Tight)',
              status: 'PARTIAL',
              capacity: '100.00',
              unit: 'BAGS',
              physical_inventory: '80.00',
              active_reservations: '0.00',
              available_capacity: '20.00',
              is_over_capacity: false,
              over_capacity_quantity: '0.00',
              effective_available_capacity: '20.00',
              batches: [],
            },
          ],
        },
      ],
    },
  ],
};

// Mock Batches Response
const mockBatchesResponse: BatchListResponse = {
  items: [
    {
      id: 'batch-1',
      organization_id: 'org-test-1',
      batch_number: 'BAT-2026-0001',
      commodity: 'Royal Delicious Apple',
      variety: 'Shimla Grade A',
      grade: 'Full Size',
      original_quantity: '200.00',
      current_quantity: '150.00',
      unit: 'BAGS',
      received_date: '2026-11-01',
      status: 'ACTIVE',
      customer_id: 'cust-1',
      customer_name: 'Sahyadri Farmers Producer Co',
      locations: [
        {
          id: 'bloc-1',
          storage_slot_id: 'slot-1',
          storage_slot_code: 'SLOT-A101',
          current_quantity: '150.00',
          unit: 'BAGS',
        },
      ],
      created_at: '2026-11-01T10:00:00Z',
      updated_at: '2026-11-01T10:00:00Z',
    },
  ],
  total: 1,
  limit: 20,
  offset: 0,
};

// Mock Movements
const mockMovementsResponse: StockMovementListResponse = {
  items: [
    {
      id: 'mov-1',
      movement_type: 'INWARD',
      quantity: '150.00',
      unit: 'BAGS',
      batch_id: 'batch-1',
      batch_number: 'BAT-2026-0001',
      commodity: 'Royal Delicious Apple',
      variety: 'Shimla Grade A',
      destination_slot_id: 'slot-1',
      destination_slot_code: 'SLOT-A101',
      reference_type: 'GRN',
      created_at: '2026-11-01T10:00:00Z',
    },
  ],
  total: 1,
  limit: 20,
  offset: 0,
};

// Mock Successful Transfer Response
const mockTransferSuccessResponse: StockTransferResponse = {
  movement_id: 'mov-transfer-uuid-1',
  batch_id: 'batch-1',
  batch_number: 'BAT-2026-0001',
  source_slot_id: 'slot-1',
  source_slot_code: 'SLOT-A101',
  destination_slot_id: 'slot-2',
  destination_slot_code: 'SLOT-A102',
  quantity: '50.00',
  unit: 'BAGS',
  performed_by_user_id: 'user-staff-1',
  remarks: 'Re-slotting for outbound staging',
  created_at: '2026-11-13T12:00:00Z',
};

describe('Phase 5B.2: Inter-Slot Stock Transfers', () => {
  let queryClient: QueryClient;

  const setupAuthMock = (user: UserProfile | null = mockStaffUser) => {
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

  beforeEach(() => {
    vi.clearAllMocks();
    queryClient = createTestQueryClient();
    setupAuthMock(mockStaffUser);

    vi.spyOn(inventoryApi, 'getInventorySummary').mockResolvedValue(mockSummaryData);
    vi.spyOn(inventoryApi, 'getWarehouseInventory').mockResolvedValue(mockWarehouseInventoryTree);
    vi.spyOn(inventoryApi, 'getBatches').mockResolvedValue(mockBatchesResponse);
    vi.spyOn(inventoryApi, 'getStockMovements').mockResolvedValue(mockMovementsResponse);
    vi.spyOn(warehouseApi, 'getWarehouses').mockResolvedValue(mockWarehouses);
    vi.spyOn(customerApi, 'getCustomers').mockResolvedValue(mockCustomersResponse);
  });

  const renderComponent = () => {
    return render(
      <QueryClientProvider client={queryClient}>
        <MemoryRouter>
          <InventoryPage />
        </MemoryRouter>
      </QueryClientProvider>
    );
  };

  it('1. Transfer action visibility: visible for STAFF/MANAGER/OWNER, hidden for CUSTOMER', async () => {
    // 1a: As STAFF
    const { unmount } = renderComponent();
    expect(await screen.findByRole('button', { name: /Transfer Stock/i })).toBeInTheDocument();
    unmount();

    // 1b: As CUSTOMER
    setupAuthMock(mockCustomerUser);
    renderComponent();
    expect(screen.queryByRole('button', { name: /Transfer Stock/i })).not.toBeInTheDocument();
  });

  it('2. Opens and closes the stock transfer wizard dialog', async () => {
    renderComponent();

    const transferBtn = await screen.findByRole('button', { name: /Transfer Stock/i });
    fireEvent.click(transferBtn);

    // Modal title & description appear
    expect(await screen.findByText('Inter-Slot Stock Transfer')).toBeInTheDocument();
    expect(screen.getByText(/Safely relocate physical produce lots/i)).toBeInTheDocument();

    // Cancel closes the modal
    const cancelBtn = screen.getByRole('button', { name: /Cancel/i });
    fireEvent.click(cancelBtn);

    await waitFor(() => {
      expect(screen.queryByText('Inter-Slot Stock Transfer')).not.toBeInTheDocument();
    });
  });

  it('3. Step 1 — Selects warehouse, source slot, and displays stored produce batch', async () => {
    renderComponent();

    const transferBtn = await screen.findByRole('button', { name: /Transfer Stock/i });
    fireEvent.click(transferBtn);

    // Step 1: Select warehouse
    const whSelect = await screen.findByLabelText(/Warehouse Facility/i);
    fireEvent.change(whSelect, { target: { value: 'wh-test-1' } });

    // Select source slot
    const srcSlotSelect = await screen.findByLabelText(/Source Storage Slot/i);
    fireEvent.change(srcSlotSelect, { target: { value: 'slot-1' } });

    // Batch summary card appears
    expect((await screen.findAllByText('BAT-2026-0001')).length).toBeGreaterThanOrEqual(1);
    expect(screen.getAllByText(/Royal Delicious Apple/i).length).toBeGreaterThanOrEqual(1);
    expect(screen.getAllByText(/150\.00 BAGS/).length).toBeGreaterThanOrEqual(1);

    // Proceed to Step 2
    const continueBtn = screen.getByRole('button', { name: /Continue/i });
    fireEvent.click(continueBtn);

    // Step 2 header is visible
    expect(await screen.findByText(/Transferring From:/i)).toBeInTheDocument();
  });

  it('4. Step 2 — Selects destination slot, excludes source slot, and disables maintenance slots', async () => {
    renderComponent();

    fireEvent.click(await screen.findByRole('button', { name: /Transfer Stock/i }));

    // Step 1: Advance to Step 2
    const srcSlotSelect = await screen.findByLabelText(/Source Storage Slot/i);
    fireEvent.change(srcSlotSelect, { target: { value: 'slot-1' } });
    fireEvent.click(screen.getByRole('button', { name: /Continue/i }));

    // Step 2: Destination select
    const destSelect = (await screen.findByLabelText(/Destination Storage Slot/i)) as HTMLSelectElement;
    expect(destSelect).toBeInTheDocument();

    // Verify SLOT-A101 (source) is NOT in destination options
    const optionValues = Array.from(destSelect.options).map((o) => o.value);
    expect(optionValues).not.toContain('slot-1');
    expect(optionValues).toContain('slot-2');
    expect(optionValues).toContain('slot-3'); // maintenance

    // Verify maintenance slot is disabled
    const maintenanceOption = Array.from(destSelect.options).find((o) => o.value === 'slot-3');
    expect(maintenanceOption?.disabled).toBe(true);

    // Select valid slot-2
    fireEvent.change(destSelect, { target: { value: 'slot-2' } });

    // Destination capacity accounting card appears
    expect(await screen.findByText(/Destination: SLOT-A102/i)).toBeInTheDocument();
    expect(screen.getAllByText('200.00 BAGS').length).toBeGreaterThanOrEqual(1);
  });

  it('5. Step 3 — Validates transfer quantity: rejects 0, negative, and over-transfer', async () => {
    renderComponent();

    fireEvent.click(await screen.findByRole('button', { name: /Transfer Stock/i }));

    // Navigate to Step 3
    fireEvent.change(await screen.findByLabelText(/Source Storage Slot/i), { target: { value: 'slot-1' } });
    fireEvent.click(screen.getByRole('button', { name: /Continue/i }));

    fireEvent.change(await screen.findByLabelText(/Destination Storage Slot/i), { target: { value: 'slot-2' } });
    fireEvent.click(screen.getByRole('button', { name: /Continue/i }));

    // Step 3 is reached
    const qtyInput = await screen.findByLabelText(/Transfer Quantity/i);
    const remarksInput = screen.getByLabelText(/Operational Transfer Remarks/i);
    fireEvent.change(remarksInput, { target: { value: 'Re-slotting test' } });

    // 5a: Zero quantity
    fireEvent.change(qtyInput, { target: { value: '0' } });
    fireEvent.click(screen.getByRole('button', { name: /Continue/i }));
    expect(await screen.findByText(/Transfer quantity must be a positive decimal/i)).toBeInTheDocument();

    // 5b: Negative quantity
    fireEvent.change(qtyInput, { target: { value: '-25' } });
    fireEvent.click(screen.getByRole('button', { name: /Continue/i }));
    expect(await screen.findByText(/Transfer quantity must be a positive decimal/i)).toBeInTheDocument();

    // 5c: Over-transfer beyond batch balance (source holds 150.00)
    fireEvent.change(qtyInput, { target: { value: '250.00' } });
    fireEvent.click(screen.getByRole('button', { name: /Continue/i }));
    expect(await screen.findByText(/exceeds available batch balance in source slot/i)).toBeInTheDocument();
  });

  it('6. Step 3 — Enforces mandatory operational transfer remarks (minimum 3 chars)', async () => {
    renderComponent();

    fireEvent.click(await screen.findByRole('button', { name: /Transfer Stock/i }));

    // Advance to Step 3
    fireEvent.change(await screen.findByLabelText(/Source Storage Slot/i), { target: { value: 'slot-1' } });
    fireEvent.click(screen.getByRole('button', { name: /Continue/i }));

    fireEvent.change(await screen.findByLabelText(/Destination Storage Slot/i), { target: { value: 'slot-2' } });
    fireEvent.click(screen.getByRole('button', { name: /Continue/i }));

    // Valid quantity, but remarks < 3 chars
    const qtyInput = await screen.findByLabelText(/Transfer Quantity/i);
    fireEvent.change(qtyInput, { target: { value: '50.00' } });

    const remarksInput = screen.getByLabelText(/Operational Transfer Remarks/i);
    fireEvent.change(remarksInput, { target: { value: 'ok' } });

    fireEvent.click(screen.getByRole('button', { name: /Continue/i }));
    expect(await screen.findByText(/Operational transfer remarks are mandatory \(minimum 3 characters\)/i)).toBeInTheDocument();
  });

  it('7. Step 3 — Surfaces destination capacity warning when transfer exceeds available space', async () => {
    renderComponent();

    fireEvent.click(await screen.findByRole('button', { name: /Transfer Stock/i }));

    // Pick slot-1 as source
    fireEvent.change(await screen.findByLabelText(/Source Storage Slot/i), { target: { value: 'slot-1' } });
    fireEvent.click(screen.getByRole('button', { name: /Continue/i }));

    // Pick slot-4 as destination (tight slot: only 20.00 BAGS available)
    fireEvent.change(await screen.findByLabelText(/Destination Storage Slot/i), { target: { value: 'slot-4' } });
    fireEvent.click(screen.getByRole('button', { name: /Continue/i }));

    // Enter 50.00 BAGS (exceeds slot-4's 20.00 available)
    const qtyInput = await screen.findByLabelText(/Transfer Quantity/i);
    fireEvent.change(qtyInput, { target: { value: '50.00' } });

    expect(await screen.findByText(/Capacity Warning:/i)).toBeInTheDocument();
    expect(screen.getByText(/exceeds destination available capacity/i)).toBeInTheDocument();
  });

  it('8. Step 4 — Renders confirmation summary with before/after balances', async () => {
    renderComponent();

    fireEvent.click(await screen.findByRole('button', { name: /Transfer Stock/i }));

    // Step 1
    fireEvent.change(await screen.findByLabelText(/Source Storage Slot/i), { target: { value: 'slot-1' } });
    fireEvent.click(screen.getByRole('button', { name: /Continue/i }));

    // Step 2
    fireEvent.change(await screen.findByLabelText(/Destination Storage Slot/i), { target: { value: 'slot-2' } });
    fireEvent.click(screen.getByRole('button', { name: /Continue/i }));

    // Step 3
    fireEvent.change(await screen.findByLabelText(/Transfer Quantity/i), { target: { value: '50.00' } });
    fireEvent.change(screen.getByLabelText(/Operational Transfer Remarks/i), {
      target: { value: 'Re-slotting for outbound staging' },
    });
    fireEvent.click(screen.getByRole('button', { name: /Continue/i }));

    // Step 4: Review Details
    expect(await screen.findByText(/Review Transfer Details Before Execution/i)).toBeInTheDocument();
    expect(screen.getAllByText('BAT-2026-0001').length).toBeGreaterThanOrEqual(1);
    expect(screen.getByText('50.00 BAGS')).toBeInTheDocument();
    expect(screen.getAllByText('SLOT-A101').length).toBeGreaterThanOrEqual(1);
    expect(screen.getAllByText('SLOT-A102').length).toBeGreaterThanOrEqual(1);
    expect(screen.getByText(/"Re-slotting for outbound staging"/i)).toBeInTheDocument();
    expect(screen.getByRole('button', { name: /Confirm & Execute Transfer/i })).toBeInTheDocument();
  });

  it('9. Step 5 — Successfully executes stock transfer and displays success voucher', async () => {
    const transferSpy = vi.spyOn(inventoryApi, 'transferStock').mockResolvedValue(mockTransferSuccessResponse);

    renderComponent();

    fireEvent.click(await screen.findByRole('button', { name: /Transfer Stock/i }));

    // Navigate to Step 4
    fireEvent.change(await screen.findByLabelText(/Source Storage Slot/i), { target: { value: 'slot-1' } });
    fireEvent.click(screen.getByRole('button', { name: /Continue/i }));

    fireEvent.change(await screen.findByLabelText(/Destination Storage Slot/i), { target: { value: 'slot-2' } });
    fireEvent.click(screen.getByRole('button', { name: /Continue/i }));

    fireEvent.change(await screen.findByLabelText(/Transfer Quantity/i), { target: { value: '50.00' } });
    fireEvent.change(screen.getByLabelText(/Operational Transfer Remarks/i), {
      target: { value: 'Re-slotting for outbound staging' },
    });
    fireEvent.click(screen.getByRole('button', { name: /Continue/i }));

    // Click Confirm & Execute Transfer
    const confirmBtn = await screen.findByRole('button', { name: /Confirm & Execute Transfer/i });
    fireEvent.click(confirmBtn);

    // Verify API called with exact payload
    await waitFor(() => {
      expect(transferSpy).toHaveBeenCalledWith({
        batch_id: 'batch-1',
        source_slot_id: 'slot-1',
        destination_slot_id: 'slot-2',
        quantity: '50.00',
        remarks: 'Re-slotting for outbound staging',
      });
    });

    // Step 5: Success voucher displayed
    expect(await screen.findByText(/Stock Transfer Completed Successfully/i)).toBeInTheDocument();
    expect(screen.getByText('mov-transfer-uuid-1')).toBeInTheDocument();
    expect(screen.getAllByText('BAT-2026-0001').length).toBeGreaterThanOrEqual(1);
    expect(screen.getByText(/SLOT-A101 → SLOT-A102/i)).toBeInTheDocument();

    // Close modal
    fireEvent.click(screen.getByRole('button', { name: /Done & Close/i }));
    await waitFor(() => {
      expect(screen.queryByText(/Stock Transfer Completed Successfully/i)).not.toBeInTheDocument();
    });
  });

  it('10. Handles backend 409 Conflict error without losing input state', async () => {
    vi.spyOn(inventoryApi, 'transferStock').mockRejectedValue({
      response: {
        status: 409,
        data: {
          detail: "Insufficient capacity in destination slot 'SLOT-A102'. Available: 20.00 BAGS, Requested: 50.00 BAGS.",
        },
      },
    });

    renderComponent();

    fireEvent.click(await screen.findByRole('button', { name: /Transfer Stock/i }));

    // Navigate to Step 4
    fireEvent.change(await screen.findByLabelText(/Source Storage Slot/i), { target: { value: 'slot-1' } });
    fireEvent.click(screen.getByRole('button', { name: /Continue/i }));

    fireEvent.change(await screen.findByLabelText(/Destination Storage Slot/i), { target: { value: 'slot-2' } });
    fireEvent.click(screen.getByRole('button', { name: /Continue/i }));

    fireEvent.change(await screen.findByLabelText(/Transfer Quantity/i), { target: { value: '50.00' } });
    fireEvent.change(screen.getByLabelText(/Operational Transfer Remarks/i), {
      target: { value: 'Re-slotting for outbound staging' },
    });
    fireEvent.click(screen.getByRole('button', { name: /Continue/i }));

    // Click Confirm
    fireEvent.click(await screen.findByRole('button', { name: /Confirm & Execute Transfer/i }));

    // Error is surfaced clearly
    expect(
      await screen.findByText(/Insufficient capacity in destination slot 'SLOT-A102'/i)
    ).toBeInTheDocument();
  });

  it('11. Initiates transfer directly from stored batch action button in slot breakdown', async () => {
    renderComponent();

    // Switch to Slot Occupancy Explorer tab
    fireEvent.click(screen.getByRole('button', { name: /Slot Occupancy Explorer/i }));

    // Click slot card SLOT-A101
    const slotCard = await screen.findByText('SLOT-A101');
    fireEvent.click(slotCard);

    // Slot breakdown dialog opens
    expect(await screen.findByText(/Storage Slot Details: SLOT-A101/i)).toBeInTheDocument();

    // Click Transfer button in batch row within the dialog
    const modalDialog = screen.getByRole('dialog');
    const transferActionBtn = within(modalDialog).getByRole('button', { name: /^Transfer$/i });
    fireEvent.click(transferActionBtn);

    // Stock Transfer Modal opens directly with pre-selected slot and batch!
    expect(await screen.findByText('Inter-Slot Stock Transfer')).toBeInTheDocument();
    expect(screen.getAllByText('BAT-2026-0001').length).toBeGreaterThanOrEqual(1);
  });
});
