import { describe, it, expect, vi, beforeEach } from 'vitest';
import { render, screen, waitFor } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import * as AuthContextModule from '../context/AuthContext';
import { ToastProvider } from '../components/common/Toast';
import { UserProfile } from '../types/auth';
import { dashboardApi } from '../api/dashboardApi';
import { OperationsDashboardPage } from '../pages/operational/OperationsDashboardPage';
import {
  DashboardSummaryResponse,
  WarehouseOverviewResponse,
} from '../types/dashboard';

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

// Mock Complete Dashboard Summary
const mockSummaryData: DashboardSummaryResponse = {
  organization_id: 'org-test-1',
  as_of: '2026-11-15T10:00:00Z',
  slot_statuses: {
    total_slots: 50,
    available_slots: 20,
    partial_slots: 10,
    occupied_slots: 15,
    reserved_slots: 3,
    maintenance_slots: 1,
    inactive_slots: 1,
  },
  physical_stock: [
    { unit: 'BAGS', quantity: '1200.00', batch_count: 5 },
    { unit: 'CRATES', quantity: '450.00', batch_count: 2 },
    { unit: 'TONNE', quantity: '25.00', batch_count: 1 },
  ],
  capacity: [
    {
      unit: 'BAGS',
      nominal_capacity: '2000.00',
      physical_stock: '1200.00',
      active_reservations: '300.00',
      available_capacity: '500.00',
      occupancy_percentage: '60.00',
    },
    {
      unit: 'CRATES',
      nominal_capacity: '500.00',
      physical_stock: '450.00',
      active_reservations: '30.00',
      available_capacity: '20.00',
      occupancy_percentage: '90.00',
    },
    {
      unit: 'TONNE',
      nominal_capacity: '20.00',
      physical_stock: '25.00',
      active_reservations: '0.00',
      available_capacity: '-5.00', // Signed overcapacity
      occupancy_percentage: '125.00',
    },
  ],
  over_capacity_slots_count: 2,
  throughput_today: {
    inward: {
      count: 4,
      total_weight_kg: '15000.00',
      quantities: [{ unit: 'BAGS', quantity: '300.00' }],
    },
    gross_outward: {
      count: 2,
      total_weight_kg: '6000.00',
      quantities: [{ unit: 'BAGS', quantity: '120.00' }],
    },
    returns: {
      count: 1,
      total_weight_kg: '500.00',
      quantities: [{ unit: 'BAGS', quantity: '10.00' }],
    },
    net_outward: {
      count: 1,
      total_weight_kg: '5500.00',
      quantities: [{ unit: 'BAGS', quantity: '110.00' }],
    },
  },
  operational_queues: {
    pending_bookings_count: 3,
    confirmed_bookings_awaiting_receipt_count: 2,
    draft_grns_count: 1,
    confirmed_orders_awaiting_dispatch_count: 4,
    dispatches_picking_count: 2,
    vehicles_at_gate_count: 1,
    quarantined_batches_count: 2,
    damaged_batches_count: 1,
    pending_stock_counts_count: 2,
    approved_stock_counts_count: 1,
    open_temperature_alerts_count: 1,
    acknowledged_temperature_alerts_count: 1,
  },
  recent_movements: [
    {
      id: 'mov-1',
      timestamp: '2026-11-15T09:30:00Z',
      movement_type: 'INWARD',
      batch_number: 'BATCH-2026-001',
      commodity: 'Potato',
      variety: 'Kufri Jyoti',
      quantity: '300.00',
      unit: 'BAGS',
      source_slot_code: null,
      destination_slot_code: 'SLOT-A1-01',
      reference_type: 'GRN',
      reference_id: 'grn-1',
      performed_by_name: 'Ramesh Staff',
    },
    {
      id: 'mov-2',
      timestamp: '2026-11-15T09:45:00Z',
      movement_type: 'TRANSFER',
      batch_number: 'BATCH-2026-002',
      commodity: 'Apple',
      variety: 'Royal Gala',
      quantity: '50.00',
      unit: 'CRATES',
      source_slot_code: 'SLOT-A1-01',
      destination_slot_code: 'SLOT-B2-04',
      reference_type: 'STOCK_TRANSFER',
      reference_id: 'tr-1',
      performed_by_name: 'Suresh Staff',
    },
  ],
};

// Mock Warehouse Overview Data
const mockWarehouseOverviewData: WarehouseOverviewResponse = {
  organization_id: 'org-test-1',
  as_of: '2026-11-15T10:00:00Z',
  warehouses: [
    {
      warehouse_id: 'wh-1',
      warehouse_name: 'Nashik Main Cold Facility',
      warehouse_code: 'WH-NSK-01',
      is_active: true,
      total_chambers: 3,
      total_floors: 6,
      slot_statuses: {
        total_slots: 30,
        available_slots: 12,
        partial_slots: 6,
        occupied_slots: 10,
        reserved_slots: 2,
        maintenance_slots: 0,
        inactive_slots: 0,
      },
      capacity: [
        {
          unit: 'BAGS',
          nominal_capacity: '1500.00',
          physical_stock: '1000.00',
          active_reservations: '200.00',
          available_capacity: '300.00',
          occupancy_percentage: '66.7',
        },
      ],
      over_capacity_slots_count: 1,
      throughput_today: mockSummaryData.throughput_today,
    },
  ],
};

const renderWithProviders = (ui: React.ReactElement) => {
  const queryClient = createTestQueryClient();
  return render(
    <QueryClientProvider client={queryClient}>
      <MemoryRouter>
        <ToastProvider>{ui}</ToastProvider>
      </MemoryRouter>
    </QueryClientProvider>
  );
};

describe('Phase 5B.5 — Warehouse Operations Dashboard', () => {
  beforeEach(() => {
    vi.clearAllMocks();
    vi.spyOn(AuthContextModule, 'useAuth').mockReturnValue({
      user: mockStaffUser,
      isAuthenticated: true,
      isLoading: false,
      error: null,
      role: 'STAFF',
      isCustomer: false,
      token: 'mock-token',
      login: vi.fn(),
      logout: vi.fn(),
      refreshSession: vi.fn().mockResolvedValue(true),
      clearError: vi.fn(),
    });

    vi.spyOn(dashboardApi, 'getSummary').mockResolvedValue(mockSummaryData);
    vi.spyOn(dashboardApi, 'getWarehouseOverview').mockResolvedValue(mockWarehouseOverviewData);
  });

  it('renders the operations dashboard header and breadcrumbs', async () => {
    renderWithProviders(<OperationsDashboardPage />);

    expect(screen.getByText('Loading warehouse operations command center...')).toBeInTheDocument();

    await waitFor(() => {
      expect(screen.getByText('Warehouse Operations Dashboard')).toBeInTheDocument();
    });

    expect(
      screen.getByText(/Unified cold-chain command center/i)
    ).toBeInTheDocument();
    expect(screen.getByText('Refresh Data')).toBeInTheDocument();
  });

  it('safeguard 3: enforces segregated capacity by unit and displays signed overcapacity without clamping to zero', async () => {
    renderWithProviders(<OperationsDashboardPage />);

    await waitFor(() => {
      expect(screen.getByText('Warehouse Operations Dashboard')).toBeInTheDocument();
    });

    // Check BAGS capacity card
    const bagsCard = screen.getByTestId('capacity-card-bags');
    expect(bagsCard).toBeInTheDocument();
    expect(bagsCard).toHaveTextContent('Bags');
    expect(bagsCard).toHaveTextContent('2,000'); // Nominal
    expect(bagsCard).toHaveTextContent('1,200'); // Physical
    expect(bagsCard).toHaveTextContent('500'); // Available
    expect(bagsCard).toHaveTextContent('Normal (60.0%)');

    // Check CRATES capacity card (90% Near Capacity tier)
    const cratesCard = screen.getByTestId('capacity-card-crates');
    expect(cratesCard).toBeInTheDocument();
    expect(cratesCard).toHaveTextContent('Crates');
    expect(cratesCard).toHaveTextContent('Near Capacity (90.0%)');

    // Check TONNE capacity card with signed overcapacity (-5.00 available, 125% occupancy)
    const tonneCard = screen.getByTestId('capacity-card-tonne');
    expect(tonneCard).toBeInTheDocument();
    expect(tonneCard).toHaveTextContent('Tonnes');
    expect(tonneCard).toHaveTextContent('Over Capacity (125.0%)');
    expect(tonneCard).toHaveTextContent('- 5'); // Explicit negative sign
    expect(tonneCard).toHaveTextContent('Overcapacity by 5 Tonnes'); // Alert badge
  });

  it('renders storage slot operational status breakdown and overcapacity indicator', async () => {
    renderWithProviders(<OperationsDashboardPage />);

    await waitFor(() => {
      expect(screen.getByText('Storage Slot Status Breakdown')).toBeInTheDocument();
    });

    expect(screen.getByTestId('status-total-slots')).toHaveTextContent('50');
    expect(screen.getByTestId('status-available-slots')).toHaveTextContent('20');
    expect(screen.getByTestId('status-partial-slots')).toHaveTextContent('10');
    expect(screen.getByTestId('status-occupied-slots')).toHaveTextContent('15');
    expect(screen.getByText(/2 Overcapacity Slots Detected/i)).toBeInTheDocument();
  });

  it('renders warehouse comparative occupancy cards with hierarchy metrics and unit meters', async () => {
    renderWithProviders(<OperationsDashboardPage />);

    await waitFor(() => {
      expect(screen.getByText('Warehouse Comparative Occupancy')).toBeInTheDocument();
    });

    const whCard = screen.getByTestId('warehouse-card-wh-nsk-01');
    expect(whCard).toBeInTheDocument();
    expect(whCard).toHaveTextContent('Nashik Main Cold Facility');
    expect(whCard).toHaveTextContent('3 Chambers');
    expect(whCard).toHaveTextContent('6 Floors');
    expect(whCard).toHaveTextContent('30 Slots');
    expect(whCard).toHaveTextContent(/1 slots exceed nominal capacity threshold/i);
  });

  it('safeguard 1: segregates cycle-count pending manager reviews from approved awaiting posting', async () => {
    renderWithProviders(<OperationsDashboardPage />);

    await waitFor(() => {
      expect(
        screen.getByText('Cycle Counting & Stock Reconciliation')
      ).toBeInTheDocument();
    });

    const pendingReviewCard = screen.getByTestId('cycle-count-pending-review');
    expect(pendingReviewCard).toHaveTextContent('Pending Manager Review');
    expect(pendingReviewCard).toHaveTextContent('2'); // pending_stock_counts_count

    const approvedPostingCard = screen.getByTestId('cycle-count-approved-posting');
    expect(approvedPostingCard).toHaveTextContent('Approved Awaiting Posting');
    expect(approvedPostingCard).toHaveTextContent('1'); // approved_stock_counts_count
  });

  it('safeguard 2: segregates open temperature alerts from acknowledged temperature alerts', async () => {
    renderWithProviders(<OperationsDashboardPage />);

    await waitFor(() => {
      expect(
        screen.getByText('Chamber Temperature & Condition Monitoring')
      ).toBeInTheDocument();
    });

    const openAlertsCard = screen.getByTestId('temp-open-alerts-card');
    expect(openAlertsCard).toHaveTextContent('Open Alerts (Critical)');
    expect(openAlertsCard).toHaveTextContent('1'); // open_temperature_alerts_count

    const ackAlertsCard = screen.getByTestId('temp-ack-alerts-card');
    expect(ackAlertsCard).toHaveTextContent('Acknowledged Alerts');
    expect(ackAlertsCard).toHaveTextContent('1'); // acknowledged_temperature_alerts_count

    expect(
      screen.getByText(/Critical Temperature Excursion: Immediate inspection/i)
    ).toBeInTheDocument();
  });

  it('safeguard 5: renders real-condition actionable alert banners for critical conditions', async () => {
    renderWithProviders(<OperationsDashboardPage />);

    await waitFor(() => {
      expect(screen.getByTestId('actionable-alerts-container')).toBeInTheDocument();
    });

    // Temperature excursion banner
    expect(screen.getByTestId('alert-banner-temperature')).toHaveTextContent(
      '1 Unresolved Critical Temperature Excursion'
    );

    // Overcapacity slot banner
    expect(screen.getByTestId('alert-banner-overcapacity')).toHaveTextContent(
      '2 Storage Slots Exceed Nominal Capacity'
    );

    // Quarantine banner
    expect(screen.getByTestId('alert-banner-quarantine')).toHaveTextContent(
      '2 Produce Batches Quarantined'
    );

    // Pending cycle counts banner
    expect(screen.getByTestId('alert-banner-cycle-counts')).toHaveTextContent(
      '2 Physical Stock Counts Awaiting Manager Review'
    );

    // Vehicles at gate banner
    expect(screen.getByTestId('alert-banner-gate')).toHaveTextContent(
      '1 Transport Vehicle Staged at Gate'
    );
  });

  it('renders inward and outward throughput operations and operational bottleneck queues', async () => {
    renderWithProviders(<OperationsDashboardPage />);

    await waitFor(() => {
      expect(screen.getByText('Inward Receiving Operations')).toBeInTheDocument();
      expect(screen.getByText('Outward Fulfillment & Gate Logistics')).toBeInTheDocument();
    });

    // Inward queues
    expect(screen.getByTestId('queue-pending-bookings')).toHaveTextContent('3');
    expect(screen.getByTestId('queue-confirmed-bookings')).toHaveTextContent('2');
    expect(screen.getByTestId('queue-draft-grns')).toHaveTextContent('1');

    // Outward queues
    expect(screen.getByTestId('queue-confirmed-orders')).toHaveTextContent('4');
    expect(screen.getByTestId('queue-picking')).toHaveTextContent('2');
    expect(screen.getByTestId('queue-vehicles-gate')).toHaveTextContent('1');
  });

  it('renders live stock movement feed with transaction badges and operator attribution', async () => {
    renderWithProviders(<OperationsDashboardPage />);

    await waitFor(() => {
      expect(screen.getByText('Live Stock Movement Feed')).toBeInTheDocument();
    });

    expect(screen.getByText('BATCH-2026-001')).toBeInTheDocument();
    expect(screen.getByText('Potato - Kufri Jyoti')).toBeInTheDocument();
    expect(screen.getByText('Ramesh Staff')).toBeInTheDocument();

    expect(screen.getByText('BATCH-2026-002')).toBeInTheDocument();
    expect(screen.getByText('Apple - Royal Gala')).toBeInTheDocument();
    expect(screen.getByText('Suresh Staff')).toBeInTheDocument();
    expect(screen.getAllByText('SLOT-A1-01').length).toBeGreaterThanOrEqual(1);
    expect(screen.getByText('SLOT-B2-04')).toBeInTheDocument();
  });

  it('handles error state gracefully with retry button', async () => {
    vi.spyOn(dashboardApi, 'getSummary').mockRejectedValue(new Error('Backend connection timeout'));

    renderWithProviders(<OperationsDashboardPage />);

    await waitFor(() => {
      expect(screen.getByText('Backend connection timeout')).toBeInTheDocument();
    });

    expect(screen.getByText('Retry Connection')).toBeInTheDocument();
  });
});
