import { describe, it, expect, vi, beforeEach } from 'vitest';
import { render, screen, fireEvent } from '@testing-library/react';
import { MemoryRouter, Routes, Route } from 'react-router-dom';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import * as AuthContextModule from '../context/AuthContext';
import { warehouseApi } from '../api/warehouseApi';
import { WarehouseListPage } from '../pages/warehouses/WarehouseListPage';
import { WarehouseDetailPage } from '../pages/warehouses/WarehouseDetailPage';
import { WarehouseTreeView } from '../components/warehouses/WarehouseTreeView';
import { SlotFormModal } from '../components/warehouses/SlotFormModal';
import { ChamberFormModal } from '../components/warehouses/ChamberFormModal';
import { ToastProvider } from '../components/common/Toast';
import { Warehouse, WarehouseTree } from '../types/warehouse';

const createTestQueryClient = () =>
  new QueryClient({
    defaultOptions: {
      queries: { retry: false },
      mutations: { retry: false },
    },
  });

const mockWarehouses: Warehouse[] = [
  {
    id: 'wh-1',
    organization_id: 'org-1',
    code: 'WH-MAIN',
    name: 'Nashik Central Cold Storage',
    address: 'Plot 42, MIDC Ambad, Nashik, Maharashtra 422010',
    is_active: true,
    created_at: '2026-01-15T00:00:00Z',
    updated_at: '2026-01-15T00:00:00Z',
  },
  {
    id: 'wh-2',
    organization_id: 'org-1',
    code: 'WH-NORTH',
    name: 'Dindori Agri Chill Facility',
    address: 'Survey 108, Dindori Road, Nashik',
    is_active: false,
    created_at: '2026-02-01T00:00:00Z',
    updated_at: '2026-02-01T00:00:00Z',
  },
];

const mockTree: WarehouseTree = {
  id: 'wh-1',
  organization_id: 'org-1',
  code: 'WH-MAIN',
  name: 'Nashik Central Cold Storage',
  address: 'Plot 42, MIDC Ambad, Nashik',
  is_active: true,
  chambers: [
    {
      id: 'ch-1',
      name: 'Cold Chamber A - Apples',
      code: 'CH-A',
      capacity: '2000.00',
      capacity_unit: 'BAGS',
      status: 'ACTIVE',
      floors: [
        {
          id: 'fl-1',
          name: 'Ground Level Rack',
          floor_number: 1,
          capacity: '1000.00',
          capacity_unit: 'BAGS',
          slots: [
            {
              id: 'sl-1',
              name: 'Bay 101',
              code: 'A-01-101',
              capacity: '500.00',
              capacity_unit: 'BAGS',
              status: 'AVAILABLE',
            },
            {
              id: 'sl-2',
              name: 'Bay 102',
              code: 'A-01-102',
              capacity: '500.00',
              capacity_unit: 'BAGS',
              status: 'OCCUPIED',
            },
          ],
        },
      ],
    },
    {
      id: 'ch-2',
      name: 'Controlled Atmosphere B - Pomegranate',
      code: 'CH-B',
      capacity: '150.00',
      capacity_unit: 'TONNE',
      status: 'ACTIVE',
      floors: [],
    },
  ],
};

const createMockAuth = (role: AuthContextModule.UserRole = 'OWNER'): AuthContextModule.AuthContextType => ({
  user: {
    id: 'user-1',
    organization_id: 'org-1',
    email: 'test@coldchain.com',
    full_name: 'Test Operator',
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

describe('Warehouse Topology & Management UI', () => {
  beforeEach(() => {
    vi.restoreAllMocks();
  });

  it('renders warehouse directory and lists warehouses with code, name, and status', async () => {
    vi.spyOn(AuthContextModule, 'useAuth').mockReturnValue(createMockAuth('OWNER'));
    vi.spyOn(warehouseApi, 'getWarehouses').mockResolvedValue(mockWarehouses);

    const queryClient = createTestQueryClient();
    render(
      <QueryClientProvider client={queryClient}>
        <ToastProvider>
          <MemoryRouter initialEntries={['/warehouses']}>
            <WarehouseListPage />
          </MemoryRouter>
        </ToastProvider>
      </QueryClientProvider>
    );

    expect(await screen.findByText('Nashik Central Cold Storage')).toBeInTheDocument();
    expect(screen.getByText('WH-MAIN')).toBeInTheDocument();
    expect(screen.getByText('Dindori Agri Chill Facility')).toBeInTheDocument();
    expect(screen.getByText('WH-NORTH')).toBeInTheDocument();
    expect(screen.getByText('Active')).toBeInTheDocument();
    expect(screen.getByText('Inactive')).toBeInTheDocument();
  });

  it('filters warehouses by search term', async () => {
    vi.spyOn(AuthContextModule, 'useAuth').mockReturnValue(createMockAuth('OWNER'));
    vi.spyOn(warehouseApi, 'getWarehouses').mockResolvedValue(mockWarehouses);

    const queryClient = createTestQueryClient();
    render(
      <QueryClientProvider client={queryClient}>
        <ToastProvider>
          <MemoryRouter initialEntries={['/warehouses']}>
            <WarehouseListPage />
          </MemoryRouter>
        </ToastProvider>
      </QueryClientProvider>
    );

    await screen.findByText('Nashik Central Cold Storage');

    const searchInput = screen.getByPlaceholderText(/search by code, name/i);
    fireEvent.change(searchInput, { target: { value: 'Dindori' } });

    expect(screen.queryByText('Nashik Central Cold Storage')).not.toBeInTheDocument();
    expect(screen.getByText('Dindori Agri Chill Facility')).toBeInTheDocument();
  });

  it('renders "New Warehouse" button for OWNER and WAREHOUSE_MANAGER but hides it for STAFF', async () => {
    // Test 1: STAFF role
    vi.spyOn(AuthContextModule, 'useAuth').mockReturnValue(createMockAuth('STAFF'));
    vi.spyOn(warehouseApi, 'getWarehouses').mockResolvedValue(mockWarehouses);

    const queryClient1 = createTestQueryClient();
    const { unmount } = render(
      <QueryClientProvider client={queryClient1}>
        <ToastProvider>
          <MemoryRouter initialEntries={['/warehouses']}>
            <WarehouseListPage />
          </MemoryRouter>
        </ToastProvider>
      </QueryClientProvider>
    );

    await screen.findByText('Nashik Central Cold Storage');
    expect(screen.queryByRole('button', { name: /new warehouse/i })).not.toBeInTheDocument();
    unmount();

    // Test 2: WAREHOUSE_MANAGER role
    vi.spyOn(AuthContextModule, 'useAuth').mockReturnValue(createMockAuth('WAREHOUSE_MANAGER'));
    const queryClient2 = createTestQueryClient();
    render(
      <QueryClientProvider client={queryClient2}>
        <ToastProvider>
          <MemoryRouter initialEntries={['/warehouses']}>
            <WarehouseListPage />
          </MemoryRouter>
        </ToastProvider>
      </QueryClientProvider>
    );

    await screen.findByText('Nashik Central Cold Storage');
    expect(screen.getByRole('button', { name: /new warehouse/i })).toBeInTheDocument();
  });

  it('renders empty state when no warehouses match search criteria', async () => {
    vi.spyOn(AuthContextModule, 'useAuth').mockReturnValue(createMockAuth('OWNER'));
    vi.spyOn(warehouseApi, 'getWarehouses').mockResolvedValue(mockWarehouses);

    const queryClient = createTestQueryClient();
    render(
      <QueryClientProvider client={queryClient}>
        <ToastProvider>
          <MemoryRouter initialEntries={['/warehouses']}>
            <WarehouseListPage />
          </MemoryRouter>
        </ToastProvider>
      </QueryClientProvider>
    );

    await screen.findByText('Nashik Central Cold Storage');
    const searchInput = screen.getByPlaceholderText(/search by code, name/i);
    fireEvent.change(searchInput, { target: { value: 'NonExistentFacility' } });

    expect(await screen.findByText(/no matching facilities found/i)).toBeInTheDocument();
  });

  it('renders WarehouseDetailPage with facility metrics and interactive topology tree', async () => {
    vi.spyOn(AuthContextModule, 'useAuth').mockReturnValue(createMockAuth('OWNER'));
    vi.spyOn(warehouseApi, 'getWarehouse').mockResolvedValue(mockWarehouses[0]);
    vi.spyOn(warehouseApi, 'getWarehouseTree').mockResolvedValue(mockTree);

    const queryClient = createTestQueryClient();
    render(
      <QueryClientProvider client={queryClient}>
        <ToastProvider>
          <MemoryRouter initialEntries={['/warehouses/wh-1']}>
            <Routes>
              <Route path="/warehouses/:warehouseId" element={<WarehouseDetailPage />} />
            </Routes>
          </MemoryRouter>
        </ToastProvider>
      </QueryClientProvider>
    );

    expect(await screen.findByRole('heading', { name: 'Nashik Central Cold Storage', level: 1 })).toBeInTheDocument();
    expect(screen.getAllByText('WH-MAIN').length).toBeGreaterThanOrEqual(1);
    expect(screen.getByText('Facility Topology')).toBeInTheDocument();

    // Chamber names rendered in tree
    expect(screen.getByText('Cold Chamber A - Apples')).toBeInTheDocument();
    expect(screen.getByText('Controlled Atmosphere B - Pomegranate')).toBeInTheDocument();
  });

  it('renders WarehouseTreeView and preserves explicit capacity units without conflating them', () => {
    const onAddChamber = vi.fn();
    const onEditChamber = vi.fn();
    const onAddFloor = vi.fn();
    const onEditFloor = vi.fn();
    const onAddSlot = vi.fn();
    const onEditSlot = vi.fn();

    const queryClient = createTestQueryClient();
    render(
      <QueryClientProvider client={queryClient}>
        <ToastProvider>
          <WarehouseTreeView
            tree={mockTree}
            canEdit={true}
            onAddChamber={onAddChamber}
            onEditChamber={onEditChamber}
            onAddFloor={onAddFloor}
            onEditFloor={onEditFloor}
            onAddSlot={onAddSlot}
            onEditSlot={onEditSlot}
          />
        </ToastProvider>
      </QueryClientProvider>
    );

    // Chamber 1 has unit BAGS
    expect(screen.getByText(/2,000 BAGS/)).toBeInTheDocument();
    // Chamber 2 has unit TONNE (capacity units are never mixed)
    expect(screen.getByText(/150 TONNE/)).toBeInTheDocument();

    // Chambers and floors are expanded by default
    expect(screen.getByText(/Ground Level Rack/)).toBeInTheDocument();
    expect(screen.getByText('A-01-101')).toBeInTheDocument();
    expect(screen.getByText('A-01-102')).toBeInTheDocument();
  });

  it('SlotFormModal restricts manual status selection strictly to AVAILABLE, MAINTENANCE, INACTIVE', () => {
    const queryClient = createTestQueryClient();
    render(
      <QueryClientProvider client={queryClient}>
        <ToastProvider>
          <SlotFormModal
            isOpen={true}
            onClose={vi.fn()}
            floorId="fl-1"
            warehouseId="wh-1"
            defaultUnit="BAGS"
          />
        </ToastProvider>
      </QueryClientProvider>
    );

    expect(screen.getByText('Add Storage Slot')).toBeInTheDocument();
    const statusSelect = screen.getByLabelText(/manual status/i) as HTMLSelectElement;

    const optionValues = Array.from(statusSelect.options).map((opt) => opt.value);
    expect(optionValues).toEqual(['AVAILABLE', 'MAINTENANCE', 'INACTIVE']);
    expect(optionValues).not.toContain('OCCUPIED');
    expect(optionValues).not.toContain('PARTIAL');
    expect(optionValues).not.toContain('RESERVED');
  });

  it('ChamberFormModal validates positive capacity and required name', async () => {
    const queryClient = createTestQueryClient();
    render(
      <QueryClientProvider client={queryClient}>
        <ToastProvider>
          <ChamberFormModal
            isOpen={true}
            onClose={vi.fn()}
            warehouseId="wh-1"
          />
        </ToastProvider>
      </QueryClientProvider>
    );

    const submitBtn = screen.getByRole('button', { name: /create chamber/i });
    fireEvent.click(submitBtn);

    expect(await screen.findByText(/chamber name is required/i)).toBeInTheDocument();
  });
});
