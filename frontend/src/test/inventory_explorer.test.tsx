import { describe, it, expect, vi, beforeEach } from 'vitest';
import { render, screen, fireEvent, waitFor } from '@testing-library/react';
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

// Mock Operational User (Staff)
const mockStaffUser: UserProfile = {
  id: 'user-staff-1',
  organization_id: 'org-test-1',
  email: 'staff@coldchain360.demo',
  full_name: 'Warehouse Operator',
  role: 'STAFF',
  is_active: true,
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

// Mock Summary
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

// Mock Warehouse Tree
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
          ],
        },
      ],
    },
  ],
};

// Mock Batches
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
      goods_receipt_id: 'grn-1',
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
    {
      id: 'batch-2',
      organization_id: 'org-test-1',
      batch_number: 'BAT-2026-0002',
      commodity: 'Nagpur Mandarin Orange',
      variety: 'Nagpur Organic',
      grade: 'Medium',
      original_quantity: '100.00',
      current_quantity: '100.00',
      unit: 'CRATES',
      received_date: '2026-11-05',
      status: 'QUARANTINE',
      customer_id: 'cust-1',
      customer_name: 'Sahyadri Farmers Producer Co',
      locations: [],
      created_at: '2026-11-05T10:00:00Z',
      updated_at: '2026-11-05T10:00:00Z',
    },
  ],
  total: 2,
  limit: 20,
  offset: 0,
};

// Mock Movements
const mockMovementsResponse: StockMovementListResponse = {
  items: [
    {
      id: 'mov-1',
      movement_type: 'INWARD',
      quantity: '200.00',
      unit: 'BAGS',
      batch_id: 'batch-1',
      batch_number: 'BAT-2026-0001',
      commodity: 'Royal Delicious Apple',
      variety: 'Shimla Grade A',
      source_slot_id: null,
      source_slot_code: null,
      destination_slot_id: 'slot-1',
      destination_slot_code: 'SLOT-A101',
      reference_type: 'GOODS_RECEIPT',
      reference_id: 'grn-1',
      performed_by_user_id: 'user-staff-1',
      performed_by_user_name: 'Warehouse Operator',
      remarks: 'Dock intake from truck MH-15-AB-1234',
      created_at: '2026-11-01T10:15:00Z',
    },
    {
      id: 'mov-2',
      movement_type: 'TRANSFER',
      quantity: '50.00',
      unit: 'BAGS',
      batch_id: 'batch-1',
      batch_number: 'BAT-2026-0001',
      commodity: 'Royal Delicious Apple',
      variety: 'Shimla Grade A',
      source_slot_id: 'slot-1',
      source_slot_code: 'SLOT-A101',
      destination_slot_id: 'slot-2',
      destination_slot_code: 'SLOT-A102',
      reference_type: 'TRANSFER',
      reference_id: null,
      performed_by_user_id: 'user-staff-1',
      performed_by_user_name: 'Warehouse Operator',
      remarks: 'Re-balancing slot capacity',
      created_at: '2026-11-03T14:30:00Z',
    },
  ],
  total: 2,
  limit: 25,
  offset: 0,
};

describe('Phase 5B.1: Physical Inventory Explorer', () => {
  let queryClient: QueryClient;

  beforeEach(() => {
    vi.clearAllMocks();
    queryClient = createTestQueryClient();

    // Mock Auth
    vi.spyOn(AuthContextModule, 'useAuth').mockReturnValue({
      user: mockStaffUser,
      isAuthenticated: true,
      isLoading: false,
      error: null,
      role: 'STAFF',
      isCustomer: false,
      token: 'mock-jwt-token',
      login: vi.fn(),
      logout: vi.fn(),
      refreshSession: vi.fn().mockResolvedValue(true),
      clearError: vi.fn(),
    });

    // Mock API calls
    vi.spyOn(inventoryApi, 'getInventorySummary').mockResolvedValue(mockSummaryData);
    vi.spyOn(inventoryApi, 'getWarehouseInventory').mockResolvedValue(mockWarehouseInventoryTree);
    vi.spyOn(inventoryApi, 'getBatches').mockResolvedValue(mockBatchesResponse);
    vi.spyOn(inventoryApi, 'getStockMovements').mockResolvedValue(mockMovementsResponse);
    vi.spyOn(warehouseApi, 'getWarehouses').mockResolvedValue(mockWarehouses);
    vi.spyOn(customerApi, 'getCustomers').mockResolvedValue(mockCustomersResponse);
  });

  const renderComponent = () =>
    render(
      <QueryClientProvider client={queryClient}>
        <MemoryRouter>
          <InventoryPage />
        </MemoryRouter>
      </QueryClientProvider>
    );

  it('1. Renders Inventory Page header, breadcrumbs, and overview KPI cards', async () => {
    renderComponent();

    // Check title
    expect(screen.getByText('Physical Inventory & Slots Explorer')).toBeInTheDocument();
    expect(
      screen.getByText(/Real-time produce lot balances, storage slot capacity accounting/i)
    ).toBeInTheDocument();

    // Check overview cards with exact decimal-safe values
    await waitFor(() => {
      expect(screen.getByText('1250.00')).toBeInTheDocument();
      expect(screen.getByText('Total Physical Stock')).toBeInTheDocument();
      expect(screen.getAllByText('8').length).toBeGreaterThanOrEqual(1);
      expect(screen.getByText('5000.00')).toBeInTheDocument(); // nominal capacity
      expect(screen.getByText('3450.00')).toBeInTheDocument(); // available capacity
    });

    // Check batch status breakdown chips in card 2
    expect(screen.getByText('6 Active')).toBeInTheDocument();
    expect(screen.getByText('1 Quarantine')).toBeInTheDocument();
    expect(screen.getByText('1 Damaged')).toBeInTheDocument();
  });

  it('2. Displays Produce Batches table with filters and decimal quantities', async () => {
    renderComponent();

    // By default, Produce Batches tab is active
    await waitFor(() => {
      expect(screen.getByText('BAT-2026-0001')).toBeInTheDocument();
      expect(screen.getByText('Royal Delicious Apple')).toBeInTheDocument();
      expect(screen.getByText('BAT-2026-0002')).toBeInTheDocument();
      expect(screen.getByText('Nagpur Mandarin Orange')).toBeInTheDocument();
    });

    // Check physical quantity formatting
    expect(screen.getByText(/150\.00 BAGS/)).toBeInTheDocument();
    expect(screen.getByText(/Orig: 200\.00/)).toBeInTheDocument();

    // Check status badges
    expect(screen.getAllByText('Active').length).toBeGreaterThanOrEqual(1);
    expect(screen.getAllByText('Quarantine').length).toBeGreaterThanOrEqual(1);

    // Check slot location tag
    expect(screen.getByText('SLOT-A101')).toBeInTheDocument();
  });

  it('3. Filters batches locally via search input', async () => {
    renderComponent();

    await waitFor(() => {
      expect(screen.getByText('BAT-2026-0001')).toBeInTheDocument();
    });

    const searchInput = screen.getByPlaceholderText(/Search batch # or commodity.../i);
    fireEvent.change(searchInput, { target: { value: 'Mandarin' } });

    // Apple batch filtered out; Mandarin remains
    expect(screen.queryByText('BAT-2026-0001')).not.toBeInTheDocument();
    expect(screen.getByText('BAT-2026-0002')).toBeInTheDocument();
  });

  it('4. Switches to Slot Occupancy Explorer tab and renders facility hierarchy', async () => {
    renderComponent();

    // Switch to Slot Occupancy Explorer tab
    const slotsTab = screen.getByRole('button', { name: /Slot Occupancy Explorer/i });
    fireEvent.click(slotsTab);

    // Facility Overview banner
    await waitFor(() => {
      expect(
        screen.getAllByText(/Nashik Central Cold Storage \(WH-NSK-01\)/i).length
      ).toBeGreaterThanOrEqual(1);
      expect(screen.getByText('Chamber 1 (Apples & Pears)')).toBeInTheDocument();
      expect(screen.getByText(/Ground Deck \(Level #1\)/i)).toBeInTheDocument();
    });

    // Slots rendered in grid
    expect(screen.getByText('SLOT-A101')).toBeInTheDocument();
    expect(screen.getByText('SLOT-A102')).toBeInTheDocument();
  });

  it('5. Opens Slot Detail Dialog when clicking a slot card and displays stored batches', async () => {
    renderComponent();

    // Switch to Slot Occupancy Explorer
    const slotsTab = screen.getByRole('button', { name: /Slot Occupancy Explorer/i });
    fireEvent.click(slotsTab);

    // Wait for slot to appear and click it
    await waitFor(() => {
      expect(screen.getByText('SLOT-A101')).toBeInTheDocument();
    });

    const slotCard = screen.getByText('SLOT-A101').closest('div[class*="cursor-pointer"]');
    expect(slotCard).not.toBeNull();
    fireEvent.click(slotCard!);

    // Modal opens showing slot breakdown
    await waitFor(() => {
      expect(screen.getByText('Storage Slot Details: SLOT-A101')).toBeInTheDocument();
      expect(screen.getAllByText('Nominal Capacity').length).toBeGreaterThanOrEqual(1);
      expect(screen.getAllByText('Active Reservations').length).toBeGreaterThanOrEqual(1);
      expect(screen.getByText('Physically Stored Produce Batches (1)')).toBeInTheDocument();
    });

    // Stored batch row details
    expect(screen.getByText('BAT-2026-0001')).toBeInTheDocument();
    expect(screen.getByText(/150\.00 BAGS/)).toBeInTheDocument();

    // Invariant reminder text present
    expect(screen.getByText(/Capacity Accounting Invariant:/i)).toBeInTheDocument();

    // Close modal
    const closeBtn = screen.getByRole('button', { name: /close modal/i });
    fireEvent.click(closeBtn);

    await waitFor(() => {
      expect(screen.queryByText('Storage Slot Details: SLOT-A101')).not.toBeInTheDocument();
    });
  });

  it('6. Switches to Stock Movement Ledger tab and renders movement audit history', async () => {
    renderComponent();

    // Switch to Movement Ledger tab
    const movementsTab = screen.getByRole('button', { name: /Stock Movement Ledger/i });
    fireEvent.click(movementsTab);

    // Verify movements table
    await waitFor(() => {
      expect(screen.getByText('Inward Intake')).toBeInTheDocument();
      expect(screen.getByText('Slot Transfer')).toBeInTheDocument();
    });

    // Verify quantities and directions
    expect(screen.getByText('+200.00')).toBeInTheDocument();
    expect(screen.getByText('50.00')).toBeInTheDocument();
    expect(screen.getAllByText(/Dock Intake/i).length).toBeGreaterThanOrEqual(1);
    expect(screen.getByText(/Re-balancing slot capacity/i)).toBeInTheDocument();
  });

  it('7. Handles empty batches state gracefully', async () => {
    vi.spyOn(inventoryApi, 'getBatches').mockResolvedValue({
      items: [],
      total: 0,
      limit: 20,
      offset: 0,
    });

    renderComponent();

    await waitFor(() => {
      expect(screen.getByText('No Produce Batches Found')).toBeInTheDocument();
    });
  });

  it('8. Handles API error alert cleanly', async () => {
    vi.spyOn(inventoryApi, 'getBatches').mockRejectedValue(new Error('Network error loading batches'));

    renderComponent();

    await waitFor(() => {
      expect(screen.getByText('Failed to Load Inventory Batches')).toBeInTheDocument();
      expect(screen.getByText('Network error loading batches')).toBeInTheDocument();
    });
  });
});
