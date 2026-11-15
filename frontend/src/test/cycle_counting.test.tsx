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
import { StockCountModal } from '../components/inventory/StockCountModal';
import { StockCountAuditTable } from '../components/inventory/StockCountAuditTable';
import { StockCountPostDialog } from '../components/inventory/StockCountPostDialog';
import { StockCountRejectDialog } from '../components/inventory/StockCountRejectDialog';
import {
  InventorySummaryResponse,
  WarehouseInventorySummaryResponse,
  BatchListResponse,
  StockMovementListResponse,
  PhysicalStockCountListResponse,
  PhysicalStockCountResponse,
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

// Mock Manager User
const mockManagerUser: UserProfile = {
  id: 'user-mgr-1',
  organization_id: 'org-test-1',
  email: 'manager@coldchain360.demo',
  full_name: 'Warehouse Manager',
  role: 'WAREHOUSE_MANAGER',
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

// Mock Inventory Summary
const mockInventorySummary: InventorySummaryResponse = {
  organization_id: 'org-test-1',
  total_batches: 5,
  active_batches: 4,
  quarantined_batches: 1,
  damaged_batches: 0,
  depleted_batches: 0,
  total_physical_quantity: '1250.00',
  total_capacity: '5000.00',
  total_active_reservations: '300.00',
  total_available_capacity: '3450.00',
  unit: 'BAGS',
  warehouses: [
    {
      warehouse_id: 'wh-test-1',
      warehouse_name: 'Nashik Central Cold Storage',
      warehouse_code: 'WH-NSK-01',
      total_capacity: '5000.00',
      total_physical_inventory: '1250.00',
      total_active_reservations: '300.00',
      total_available_capacity: '3450.00',
      unit: 'BAGS',
      chambers: [],
    },
  ],
};

// Mock Warehouse Hierarchy
const mockWarehouseHierarchy: WarehouseInventorySummaryResponse = {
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
      chamber_name: 'Apple Cold Room 1',
      capacity: '2500.00',
      physical_inventory: '1250.00',
      active_reservations: '150.00',
      available_capacity: '1100.00',
      unit: 'BAGS',
      floors: [
        {
          floor_id: 'fl-1',
          floor_number: 1,
          floor_name: 'Ground Floor',
          capacity: '1250.00',
          physical_inventory: '1250.00',
          active_reservations: '150.00',
          available_capacity: '0.00',
          unit: 'BAGS',
          slots: [
            {
              slot_id: 'slot-1',
              slot_code: 'SLOT-A101',
              slot_name: 'A-Rack Row 1',
              status: 'OCCUPIED',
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
                  id: 'loc-1',
                  batch_id: 'batch-1',
                  batch_number: 'BAT-2026-0001',
                  commodity: 'Royal Delicious Apple',
                  variety: 'Shimla Grade A',
                  grade: 'A',
                  storage_slot_id: 'slot-1',
                  storage_slot_code: 'SLOT-A101',
                  warehouse_id: 'wh-test-1',
                  warehouse_name: 'Nashik Central Cold Storage',
                  current_quantity: '150.00',
                  unit: 'BAGS',
                },
              ],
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
      grade: 'A',
      original_quantity: '200.00',
      current_quantity: '150.00',
      unit: 'BAGS',
      received_date: '2026-11-01',
      status: 'ACTIVE',
      customer_id: 'cust-1',
      customer_name: 'Sahyadri Farmers Producer Co',
      goods_receipt_id: 'grn-1',
      goods_receipt_number: 'GRN-2026-0001',
      locations: [
        {
          id: 'loc-1',
          batch_id: 'batch-1',
          batch_number: 'BAT-2026-0001',
          storage_slot_id: 'slot-1',
          storage_slot_code: 'SLOT-A101',
          warehouse_id: 'wh-test-1',
          warehouse_name: 'Nashik Central Cold Storage',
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
  limit: 25,
  offset: 0,
};

// Mock Physical Stock Counts List
const mockStockCountsResponse: PhysicalStockCountListResponse = {
  items: [
    {
      id: 'count-1',
      count_number: 'CNT-20261115-0001',
      warehouse_id: 'wh-test-1',
      warehouse_name: 'Nashik Central Cold Storage',
      storage_slot_id: 'slot-1',
      storage_slot_code: 'SLOT-A101',
      batch_id: 'batch-1',
      batch_number: 'BAT-2026-0001',
      commodity: 'Royal Delicious Apple',
      variety: 'Shimla Grade A',
      expected_quantity: '150.00',
      counted_quantity: '145.00',
      variance_quantity: '-5.00',
      unit: 'BAGS',
      status: 'SUBMITTED',
      discrepancy_reason: 'Dehydration shrinkage observed during audit',
      counted_by_user_id: 'user-staff-1',
      counted_by_user_name: 'Warehouse Operator',
      counted_at: '2026-11-15T08:00:00Z',
      created_at: '2026-11-15T08:00:00Z',
      updated_at: '2026-11-15T08:00:00Z',
    },
    {
      id: 'count-2',
      count_number: 'CNT-20261115-0002',
      warehouse_id: 'wh-test-1',
      warehouse_name: 'Nashik Central Cold Storage',
      storage_slot_id: 'slot-1',
      storage_slot_code: 'SLOT-A101',
      batch_id: 'batch-1',
      batch_number: 'BAT-2026-0001',
      commodity: 'Royal Delicious Apple',
      variety: 'Shimla Grade A',
      expected_quantity: '150.00',
      counted_quantity: '150.00',
      variance_quantity: '0.00',
      unit: 'BAGS',
      status: 'POSTED',
      discrepancy_reason: 'Periodic routine verification',
      counted_by_user_id: 'user-staff-1',
      counted_by_user_name: 'Warehouse Operator',
      counted_at: '2026-11-14T08:00:00Z',
      approved_by_user_id: 'user-mgr-1',
      approved_by_user_name: 'Warehouse Manager',
      approved_at: '2026-11-14T09:00:00Z',
      posted_at: '2026-11-14T09:00:00Z',
      created_at: '2026-11-14T08:00:00Z',
      updated_at: '2026-11-14T09:00:00Z',
    },
  ],
  total: 2,
  limit: 20,
  offset: 0,
};

describe('Phase 5B.3: Cycle Counting & Stock Reconciliation', () => {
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
    setupAuthMock(mockStaffUser);

    vi.spyOn(inventoryApi, 'getInventorySummary').mockResolvedValue(mockInventorySummary);
    vi.spyOn(inventoryApi, 'getWarehouseInventory').mockResolvedValue(mockWarehouseHierarchy);
    vi.spyOn(inventoryApi, 'getBatches').mockResolvedValue(mockBatchesResponse);
    vi.spyOn(inventoryApi, 'getStockMovements').mockResolvedValue(mockMovementsResponse);
    vi.spyOn(inventoryApi, 'getStockCounts').mockResolvedValue(mockStockCountsResponse);
    vi.spyOn(warehouseApi, 'getWarehouses').mockResolvedValue(mockWarehouses);
    vi.spyOn(customerApi, 'getCustomers').mockResolvedValue(mockCustomersResponse);
  });

  it('1. Role Gating: Shows Physical Count button for STAFF, hides for CUSTOMER', async () => {
    const queryClient = createTestQueryClient();
    const { unmount } = render(
      <QueryClientProvider client={queryClient}>
        <MemoryRouter>
          <InventoryPage />
        </MemoryRouter>
      </QueryClientProvider>
    );

    await waitFor(() => {
      expect(screen.getByRole('button', { name: /Physical Count/i })).toBeInTheDocument();
    });

    unmount();

    // Verify CUSTOMER role hides Physical Count button
    setupAuthMock(mockCustomerUser);

    const custQueryClient = createTestQueryClient();
    render(
      <QueryClientProvider client={custQueryClient}>
        <MemoryRouter>
          <InventoryPage />
        </MemoryRouter>
      </QueryClientProvider>
    );

    await waitFor(() => {
      expect(screen.queryByRole('button', { name: /Physical Count/i })).not.toBeInTheDocument();
    });
  });

  it('2. Cycle Counts Tab: Renders audit ledger and displays count rows with variance badges', async () => {
    const queryClient = createTestQueryClient();
    render(
      <QueryClientProvider client={queryClient}>
        <MemoryRouter>
          <InventoryPage />
        </MemoryRouter>
      </QueryClientProvider>
    );

    // Click on Cycle Counts tab
    const countsTab = await screen.findByRole('button', { name: /Cycle Counts & Audits/i });
    fireEvent.click(countsTab);

    // Verify audit list headers and items appear
    await waitFor(() => {
      expect(screen.getByText('CNT-20261115-0001')).toBeInTheDocument();
      expect(screen.getByText('CNT-20261115-0002')).toBeInTheDocument();
      expect(screen.getByText('-5.00 BAGS')).toBeInTheDocument();
      expect(screen.getByText('0.00 BAGS')).toBeInTheDocument();
    });
  });

  it('3. Audit Table RBAC: STAFF sees "Awaiting Manager", while MANAGER sees "Review & Post" and "Reject"', async () => {
    // STAFF test
    const queryClient = createTestQueryClient();
    const { unmount } = render(
      <QueryClientProvider client={queryClient}>
        <MemoryRouter>
          <StockCountAuditTable />
        </MemoryRouter>
      </QueryClientProvider>
    );

    await waitFor(() => {
      expect(screen.getByText('CNT-20261115-0001')).toBeInTheDocument();
      expect(screen.getByText('Awaiting Manager')).toBeInTheDocument();
      expect(screen.queryByRole('button', { name: /Review & Post/i })).not.toBeInTheDocument();
    });

    unmount();

    // MANAGER test
    setupAuthMock(mockManagerUser);

    const mgrQueryClient = createTestQueryClient();
    render(
      <QueryClientProvider client={mgrQueryClient}>
        <MemoryRouter>
          <StockCountAuditTable />
        </MemoryRouter>
      </QueryClientProvider>
    );

    await waitFor(() => {
      expect(screen.getByRole('button', { name: /Review & Post/i })).toBeInTheDocument();
      expect(screen.getByRole('button', { name: /Reject/i })).toBeInTheDocument();
    });
  });

  it('4. StockCountModal: Pre-populates expected quantity and computes live variance', async () => {
    const queryClient = createTestQueryClient();
    render(
      <QueryClientProvider client={queryClient}>
        <StockCountModal
          isOpen={true}
          onClose={vi.fn()}
          initialWarehouseId="wh-test-1"
          initialStorageSlotId="slot-1"
          initialBatchId="batch-1"
        />
      </QueryClientProvider>
    );

    // Verify expected system quantity snapshot is rendered
    await waitFor(() => {
      expect(screen.getByText(/Authoritative System Expected Balance/i)).toBeInTheDocument();
      expect(screen.getAllByText(/150.00 BAGS/i).length).toBeGreaterThanOrEqual(1);
    });

    const countInput = screen.getByPlaceholderText('0.00');

    // Enter 140.00 (Shrinkage of -10.00 BAGS)
    fireEvent.change(countInput, { target: { value: '140' } });

    await waitFor(() => {
      expect(screen.getByText(/Negative Discrepancy \(Shrinkage \/ Deficit\)/i)).toBeInTheDocument();
      expect(screen.getByText('-10.00 BAGS')).toBeInTheDocument();
    });

    // Enter 160.00 (Surplus of +10.00 BAGS)
    fireEvent.change(countInput, { target: { value: '160' } });

    await waitFor(() => {
      expect(screen.getByText(/Positive Discrepancy \(Surplus\)/i)).toBeInTheDocument();
      expect(screen.getByText('+10.00 BAGS')).toBeInTheDocument();
    });

    // Enter 150.00 (Zero Variance)
    fireEvent.change(countInput, { target: { value: '150' } });

    await waitFor(() => {
      expect(screen.getByText(/Zero Variance \(Exact Match\)/i)).toBeInTheDocument();
    });
  });

  it('5. StockCountModal: Rejects variance submission when mandatory reason is missing or < 3 chars', async () => {
    const queryClient = createTestQueryClient();
    render(
      <QueryClientProvider client={queryClient}>
        <StockCountModal
          isOpen={true}
          onClose={vi.fn()}
          initialWarehouseId="wh-test-1"
          initialStorageSlotId="slot-1"
          initialBatchId="batch-1"
        />
      </QueryClientProvider>
    );

    await waitFor(() => {
      expect(screen.getByText(/Authoritative System Expected Balance/i)).toBeInTheDocument();
      expect(screen.getByPlaceholderText('0.00')).toBeInTheDocument();
    });

    const countInput = screen.getByPlaceholderText('0.00');
    fireEvent.change(countInput, { target: { value: '140' } }); // -10 variance

    const submitBtn = screen.getByRole('button', { name: /Record Count/i });
    fireEvent.click(submitBtn);

    await waitFor(() => {
      expect(
        screen.getByText(/Variance observed: Please provide an explanatory discrepancy reason/i)
      ).toBeInTheDocument();
    });
  });

  it('6. StockCountModal: Successfully submits physical count and renders confirmation voucher', async () => {
    const mockCreatedCount: PhysicalStockCountResponse = {
      id: 'count-new-1',
      count_number: 'CNT-20261115-9999',
      warehouse_id: 'wh-test-1',
      warehouse_name: 'Nashik Central Cold Storage',
      storage_slot_id: 'slot-1',
      storage_slot_code: 'SLOT-A101',
      batch_id: 'batch-1',
      batch_number: 'BAT-2026-0001',
      commodity: 'Royal Delicious Apple',
      variety: 'Shimla Grade A',
      expected_quantity: '150.00',
      counted_quantity: '145.00',
      variance_quantity: '-5.00',
      unit: 'BAGS',
      status: 'SUBMITTED',
      discrepancy_reason: 'Moisture weight loss',
      counted_by_user_id: 'user-staff-1',
      counted_by_user_name: 'Warehouse Operator',
      counted_at: '2026-11-15T10:00:00Z',
      created_at: '2026-11-15T10:00:00Z',
      updated_at: '2026-11-15T10:00:00Z',
    };

    vi.spyOn(inventoryApi, 'createStockCount').mockResolvedValue(mockCreatedCount);

    const queryClient = createTestQueryClient();
    render(
      <QueryClientProvider client={queryClient}>
        <StockCountModal
          isOpen={true}
          onClose={vi.fn()}
          initialWarehouseId="wh-test-1"
          initialStorageSlotId="slot-1"
          initialBatchId="batch-1"
        />
      </QueryClientProvider>
    );

    await waitFor(() => {
      expect(screen.getByText(/Authoritative System Expected Balance/i)).toBeInTheDocument();
      expect(screen.getByPlaceholderText('0.00')).toBeInTheDocument();
    });

    const countInput = screen.getByPlaceholderText('0.00');
    fireEvent.change(countInput, { target: { value: '145' } });

    // Select a quick chip reason
    const chipBtn = screen.getByRole('button', { name: /Shrinkage \/ Dehydration weight loss/i });
    fireEvent.click(chipBtn);

    const submitBtn = screen.getByRole('button', { name: /Record Count/i });
    fireEvent.click(submitBtn);

    await waitFor(() => {
      expect(inventoryApi.createStockCount).toHaveBeenCalledWith({
        warehouse_id: 'wh-test-1',
        storage_slot_id: 'slot-1',
        batch_id: 'batch-1',
        counted_quantity: 145,
        discrepancy_reason: 'Shrinkage / Dehydration weight loss',
      });
      expect(screen.getByText('Physical Count Audit Recorded')).toBeInTheDocument();
      expect(screen.getByText('CNT-20261115-9999')).toBeInTheDocument();
    });
  });

  it('7. Manager Reconciliation Dialog: Posts reconciliation to ledger upon approval', async () => {
    const postCountTarget = mockStockCountsResponse.items[0];
    const mockPostResult: PhysicalStockCountResponse = {
      ...postCountTarget,
      status: 'POSTED',
      approved_by_user_id: 'user-mgr-1',
      approved_at: '2026-11-15T10:30:00Z',
      posted_at: '2026-11-15T10:30:00Z',
    };

    vi.spyOn(inventoryApi, 'postStockCount').mockResolvedValue(mockPostResult);

    const onSuccessPost = vi.fn();
    const onClose = vi.fn();
    const queryClient = createTestQueryClient();

    render(
      <QueryClientProvider client={queryClient}>
        <StockCountPostDialog
          isOpen={true}
          onClose={onClose}
          count={postCountTarget}
          onSuccessPost={onSuccessPost}
        />
      </QueryClientProvider>
    );

    expect(screen.getByText('Reconcile & Post Physical Count')).toBeInTheDocument();
    expect(screen.getByText('CNT-20261115-0001')).toBeInTheDocument();
    expect(screen.getByText('150.00 BAGS')).toBeInTheDocument();
    expect(screen.getByText('145.00 BAGS')).toBeInTheDocument();

    const approveBtn = screen.getByRole('button', { name: /Approve & Reconcile Stock/i });
    fireEvent.click(approveBtn);

    await waitFor(() => {
      expect(inventoryApi.postStockCount).toHaveBeenCalledWith(postCountTarget.id);
      expect(onSuccessPost).toHaveBeenCalled();
      expect(onClose).toHaveBeenCalled();
    });
  });

  it('8. Concurrency & Stale Count: Handles 409 Conflict gracefully with stale count notice', async () => {
    const postCountTarget = mockStockCountsResponse.items[0];
    const conflictError = {
      response: {
        status: 409,
        data: {
          detail: 'Stale count: physical inventory has moved in slot since count was taken.',
        },
      },
    };

    vi.spyOn(inventoryApi, 'postStockCount').mockRejectedValue(conflictError);

    const queryClient = createTestQueryClient();
    render(
      <QueryClientProvider client={queryClient}>
        <StockCountPostDialog
          isOpen={true}
          onClose={vi.fn()}
          count={postCountTarget}
        />
      </QueryClientProvider>
    );

    const approveBtn = screen.getByRole('button', { name: /Approve & Reconcile Stock/i });
    fireEvent.click(approveBtn);

    await waitFor(() => {
      expect(
        screen.getByText(
          /Stale Count Conflict: Physical inventory moved in this slot after the count snapshot was taken/i
        )
      ).toBeInTheDocument();
    });
  });

  it('9. Manager Rejection Dialog: Rejects count audit and leaves inventory untouched', async () => {
    const rejectTarget = mockStockCountsResponse.items[0];
    const mockRejectResult: PhysicalStockCountResponse = {
      ...rejectTarget,
      status: 'REJECTED',
      approved_by_user_id: 'user-mgr-1',
      approved_at: '2026-11-15T11:00:00Z',
    };

    vi.spyOn(inventoryApi, 'rejectStockCount').mockResolvedValue(mockRejectResult);

    const onSuccessReject = vi.fn();
    const onClose = vi.fn();
    const queryClient = createTestQueryClient();

    render(
      <QueryClientProvider client={queryClient}>
        <StockCountRejectDialog
          isOpen={true}
          onClose={onClose}
          count={rejectTarget}
          onSuccessReject={onSuccessReject}
        />
      </QueryClientProvider>
    );

    expect(screen.getByText('Reject Physical Count Audit')).toBeInTheDocument();
    expect(screen.getByText(/Are you sure you want to reject this count/i)).toBeInTheDocument();

    const rejectBtn = screen.getByRole('button', { name: /^Reject Count$/i });
    fireEvent.click(rejectBtn);

    await waitFor(() => {
      expect(inventoryApi.rejectStockCount).toHaveBeenCalledWith(rejectTarget.id);
      expect(onSuccessReject).toHaveBeenCalled();
      expect(onClose).toHaveBeenCalled();
    });
  });
});
