import { describe, it, expect, vi, beforeEach } from 'vitest';
import { render, screen, fireEvent, waitFor } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import * as AuthContextModule from '../context/AuthContext';
import { ToastProvider } from '../components/common/Toast';
import { UserProfile } from '../types/auth';
import { temperatureApi } from '../api/temperatureApi';
import { warehouseApi } from '../api/warehouseApi';
import { TemperatureMonitoringPage } from '../pages/operational/TemperatureMonitoringPage';
import { RecordTemperatureModal } from '../components/temperature/RecordTemperatureModal';
import { MonitoringLocationModal } from '../components/temperature/MonitoringLocationModal';
import { ResolveAlertModal } from '../components/temperature/ResolveAlertModal';
import {
  MonitoringLocationResponse,
  TemperatureReadingResponse,
  TemperatureAlertResponse,
  TemperatureOverviewResponse,
} from '../types/temperature';
import { Warehouse, WarehouseTree } from '../types/warehouse';

const createTestQueryClient = () =>
  new QueryClient({
    defaultOptions: {
      queries: { retry: false },
      mutations: { retry: false },
    },
  });

// Mock Users
const mockStaffUser: UserProfile = {
  id: 'user-staff-1',
  organization_id: 'org-test-1',
  email: 'staff@coldchain360.demo',
  full_name: 'Warehouse Operator',
  role: 'STAFF',
  is_active: true,
  created_at: '2026-01-01T00:00:00Z',
};

const mockManagerUser: UserProfile = {
  id: 'user-mgr-1',
  organization_id: 'org-test-1',
  email: 'manager@coldchain360.demo',
  full_name: 'Warehouse Manager',
  role: 'WAREHOUSE_MANAGER',
  is_active: true,
  created_at: '2026-01-01T00:00:00Z',
};

// Mock Warehouses
const mockWarehouses: Warehouse[] = [
  {
    id: 'wh-test-1',
    organization_id: 'org-test-1',
    name: 'Nashik Central Cold Hub',
    code: 'WH-NSK-01',
    address: 'Plot 42, MIDC Ambad, Nashik',
    is_active: true,
    created_at: '2026-01-01T00:00:00Z',
    updated_at: '2026-01-01T00:00:00Z',
  },
];

const mockWarehouseTrees: WarehouseTree[] = [
  {
    id: 'wh-test-1',
    organization_id: 'org-test-1',
    name: 'Nashik Central Cold Hub',
    code: 'WH-NSK-01',
    address: 'Plot 42, MIDC Ambad, Nashik',
    is_active: true,
    chambers: [
      {
        id: 'ch-test-1',
        name: 'Chamber 1 - Apple Cold Store',
        code: 'CH-01',
        capacity: '5000.00',
        capacity_unit: 'BAGS',
        status: 'ACTIVE',
        floors: [],
      },
    ],
  },
];

// Mock Temperature Overview
const mockOverview: TemperatureOverviewResponse = {
  total_locations: 3,
  active_locations: 3,
  normal_locations: 2,
  abnormal_locations: 1,
  open_alerts_count: 1,
  acknowledged_alerts_count: 0,
  total_readings_today: 12,
  latest_reading_at: '2026-03-03T14:30:00Z',
};

// Mock Monitoring Locations
const mockLocations: MonitoringLocationResponse[] = [
  {
    id: 'loc-1',
    organization_id: 'org-test-1',
    warehouse_id: 'wh-test-1',
    warehouse_name: 'Nashik Central Cold Hub',
    warehouse_code: 'WH-NSK-01',
    chamber_id: 'ch-test-1',
    chamber_name: 'Chamber 1 - Apple Cold Store',
    name: 'Chamber 1 Core Zone',
    code: 'CH1-CORE',
    min_temperature: 0.0,
    max_temperature: 4.0,
    unit: 'CELSIUS',
    is_active: true,
    description: 'Central sensor array mounted on mid-pillar',
    last_reading_value: 2.3,
    last_reading_at: '2026-03-03T14:30:00Z',
    last_condition: 'NORMAL',
    created_at: '2026-01-01T00:00:00Z',
    updated_at: '2026-01-01T00:00:00Z',
  },
  {
    id: 'loc-2',
    organization_id: 'org-test-1',
    warehouse_id: 'wh-test-1',
    warehouse_name: 'Nashik Central Cold Hub',
    warehouse_code: 'WH-NSK-01',
    name: 'Receiving Dock Staging',
    code: 'DOCK-STG',
    min_temperature: 10.0,
    max_temperature: 16.0,
    unit: 'CELSIUS',
    is_active: true,
    description: 'Pre-cooling ante-room',
    last_reading_value: 18.5,
    last_reading_at: '2026-03-03T13:45:00Z',
    last_condition: 'ABOVE_MAXIMUM',
    created_at: '2026-01-01T00:00:00Z',
    updated_at: '2026-01-01T00:00:00Z',
  },
];

// Mock Readings
const mockReadings: TemperatureReadingResponse[] = [
  {
    id: 'reading-1',
    organization_id: 'org-test-1',
    monitoring_location_id: 'loc-1',
    location_name: 'Chamber 1 Core Zone',
    location_code: 'CH1-CORE',
    warehouse_id: 'wh-test-1',
    warehouse_name: 'Nashik Central Cold Hub',
    chamber_id: 'ch-test-1',
    chamber_name: 'Chamber 1 - Apple Cold Store',
    temperature: 2.3,
    unit: 'CELSIUS',
    condition: 'NORMAL',
    min_threshold_snapshot: 0.0,
    max_threshold_snapshot: 4.0,
    recorded_at: '2026-03-03T14:30:00Z',
    recorded_by_user_id: 'user-staff-1',
    recorded_by_user_name: 'Warehouse Operator',
    remarks: 'Routine 2-hour log',
    created_at: '2026-03-03T14:30:00Z',
  },
  {
    id: 'reading-2',
    organization_id: 'org-test-1',
    monitoring_location_id: 'loc-2',
    location_name: 'Receiving Dock Staging',
    location_code: 'DOCK-STG',
    warehouse_id: 'wh-test-1',
    warehouse_name: 'Nashik Central Cold Hub',
    temperature: 18.5,
    unit: 'CELSIUS',
    condition: 'ABOVE_MAXIMUM',
    min_threshold_snapshot: 10.0,
    max_threshold_snapshot: 16.0,
    recorded_at: '2026-03-03T13:45:00Z',
    recorded_by_user_id: 'user-staff-1',
    recorded_by_user_name: 'Warehouse Operator',
    remarks: 'Ante-room roll-up door open for truck staging',
    created_at: '2026-03-03T13:45:00Z',
  },
];

// Mock Alerts
const mockAlerts: TemperatureAlertResponse[] = [
  {
    id: 'alert-1',
    organization_id: 'org-test-1',
    monitoring_location_id: 'loc-2',
    location_name: 'Receiving Dock Staging',
    location_code: 'DOCK-STG',
    warehouse_id: 'wh-test-1',
    warehouse_name: 'Nashik Central Cold Hub',
    condition: 'ABOVE_MAXIMUM',
    severity: 'WARNING',
    status: 'OPEN',
    initial_reading_id: 'reading-2',
    latest_reading_id: 'reading-2',
    trigger_temperature: 18.5,
    latest_temperature: 18.5,
    min_threshold: 10.0,
    max_threshold: 16.0,
    unit: 'CELSIUS',
    occurrences_count: 1,
    triggered_at: '2026-03-03T13:45:00Z',
    last_observed_at: '2026-03-03T13:45:00Z',
    created_at: '2026-03-03T13:45:00Z',
    updated_at: '2026-03-03T13:45:00Z',
  },
];

describe('Phase 5B.4: Warehouse Condition & Temperature Monitoring UI', () => {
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

    // Mock API implementations
    vi.spyOn(temperatureApi, 'getOverview').mockResolvedValue(mockOverview);
    vi.spyOn(temperatureApi, 'listLocations').mockResolvedValue({
      items: mockLocations,
      total: mockLocations.length,
      limit: 100,
      offset: 0,
    });
    vi.spyOn(temperatureApi, 'listReadings').mockResolvedValue({
      items: mockReadings,
      total: mockReadings.length,
      limit: 100,
      offset: 0,
    });
    vi.spyOn(temperatureApi, 'listAlerts').mockResolvedValue({
      items: mockAlerts,
      total: mockAlerts.length,
      limit: 100,
      offset: 0,
    });
    vi.spyOn(temperatureApi, 'recordReading').mockResolvedValue(mockReadings[0]);
    vi.spyOn(temperatureApi, 'acknowledgeAlert').mockResolvedValue({
      ...mockAlerts[0],
      status: 'ACKNOWLEDGED',
      acknowledged_at: '2026-03-03T15:00:00Z',
      acknowledged_by_user_id: 'user-staff-1',
      acknowledged_by_user_name: 'Warehouse Operator',
    });
    vi.spyOn(temperatureApi, 'resolveAlert').mockResolvedValue({
      ...mockAlerts[0],
      status: 'RESOLVED',
      resolved_at: '2026-03-03T15:30:00Z',
      resolved_by_user_id: 'user-mgr-1',
      resolved_by_user_name: 'Warehouse Manager',
      resolution_notes: 'Roll-up door closed, ante-room temperature back to 13.8C',
    });
    vi.spyOn(temperatureApi, 'createLocation').mockResolvedValue(mockLocations[0]);
    vi.spyOn(warehouseApi, 'getWarehouses').mockResolvedValue(mockWarehouses);
    vi.spyOn(warehouseApi, 'getWarehouse').mockResolvedValue(mockWarehouses[0]);
    vi.spyOn(warehouseApi, 'getWarehouseTree').mockResolvedValue(mockWarehouseTrees[0]);
  });

  it('1. Renders overview KPI metrics and active monitoring locations', async () => {
    setupAuthMock(mockStaffUser);

    render(
      <QueryClientProvider client={queryClient}>
        <ToastProvider>
          <MemoryRouter>
            <TemperatureMonitoringPage />
          </MemoryRouter>
        </ToastProvider>
      </QueryClientProvider>
    );

    // Verify Overview KPI metrics appear
    expect(await screen.findByText('Warehouse Condition & Temperature Monitoring')).toBeInTheDocument();
    expect(await screen.findByText('Normal Conditions')).toBeInTheDocument();
    expect(screen.getAllByText('Monitoring Points').length).toBeGreaterThan(0);
    expect(screen.getByText('Open Alerts')).toBeInTheDocument();
    expect(screen.getByText('Readings Recorded Today')).toBeInTheDocument();

    // Verify Monitoring Locations Table contents
    expect(await screen.findByText('Chamber 1 Core Zone')).toBeInTheDocument();
    expect(screen.getByText('CH1-CORE')).toBeInTheDocument();
    expect(screen.getByText('Receiving Dock Staging')).toBeInTheDocument();
    expect(screen.getByText('DOCK-STG')).toBeInTheDocument();
  });

  it('2. Live condition evaluation preview in RecordTemperatureModal', async () => {
    const handleSubmit = vi.fn().mockResolvedValue(undefined);

    render(
      <RecordTemperatureModal
        isOpen={true}
        onClose={vi.fn()}
        location={mockLocations[0]} // Target range: 0.00 to 4.00 C
        onSubmitReading={handleSubmit}
      />
    );

    expect(screen.getByText('Record Temperature Observation')).toBeInTheDocument();
    expect(screen.getByText(/Target: 0° to 4° C/i)).toBeInTheDocument();

    const tempInput = screen.getByPlaceholderText('e.g. 2.4');

    // Case A: Within range (2.5°C) -> NORMAL
    fireEvent.change(tempInput, { target: { value: '2.5' } });
    expect(screen.getByText(/Evaluation: NORMAL/i)).toBeInTheDocument();
    expect(screen.getByText('Within safe boundaries')).toBeInTheDocument();

    // Case B: Above maximum (5.8°C) -> ABOVE_MAXIMUM
    fireEvent.change(tempInput, { target: { value: '5.8' } });
    expect(screen.getByText(/Evaluation: ABOVE_MAXIMUM/i)).toBeInTheDocument();

    // Case C: Below minimum (-1.2°C) -> BELOW_MINIMUM
    fireEvent.change(tempInput, { target: { value: '-1.2' } });
    expect(screen.getByText(/Evaluation: BELOW_MINIMUM/i)).toBeInTheDocument();

    // Submit valid reading
    fireEvent.change(tempInput, { target: { value: '2.1' } });
    const saveButton = screen.getByText('Save Observation');
    fireEvent.click(saveButton);

    await waitFor(() => {
      expect(handleSubmit).toHaveBeenCalledWith({
        monitoring_location_id: 'loc-1',
        temperature: 2.1,
        remarks: undefined,
      });
    });
  });

  it('3. Staff can acknowledge an open alert', async () => {
    setupAuthMock(mockStaffUser);

    render(
      <QueryClientProvider client={queryClient}>
        <ToastProvider>
          <MemoryRouter>
            <TemperatureMonitoringPage />
          </MemoryRouter>
        </ToastProvider>
      </QueryClientProvider>
    );

    // Switch to Condition Alerts tab
    const alertsTab = await screen.findByRole('button', { name: /Condition Alerts/i });
    fireEvent.click(alertsTab);

    // Verify open alert row is displayed
    expect(await screen.findByText('Receiving Dock Staging')).toBeInTheDocument();
    expect(screen.getByText(/18.50° C/i)).toBeInTheDocument();

    // Acknowledge button should be visible for staff
    const ackButton = screen.getByRole('button', { name: /Acknowledge/i });
    expect(ackButton).toBeInTheDocument();
    fireEvent.click(ackButton);

    await waitFor(() => {
      expect(temperatureApi.acknowledgeAlert).toHaveBeenCalledWith('alert-1');
    });
  });

  it('4. Manager resolves an alert with mandatory resolution notes in ResolveAlertModal', async () => {
    setupAuthMock(mockManagerUser);
    const handleResolve = vi.fn().mockResolvedValue(undefined);

    render(
      <ResolveAlertModal
        isOpen={true}
        onClose={vi.fn()}
        alert={mockAlerts[0]}
        onResolve={handleResolve}
      />
    );

    expect(screen.getByText('Resolve Temperature Alert')).toBeInTheDocument();
    expect(screen.getByText(/Receiving Dock Staging/i)).toBeInTheDocument();

    const notesTextarea = screen.getByPlaceholderText(/e.g. Evaporator fan replaced/i);
    const confirmButton = screen.getByRole('button', { name: /Confirm Resolution/i });

    // Reject short notes (< 3 characters)
    fireEvent.change(notesTextarea, { target: { value: 'ok' } });
    fireEvent.click(confirmButton);
    expect(await screen.findByText(/Resolution notes are mandatory and must be at least 3 characters/i)).toBeInTheDocument();
    expect(handleResolve).not.toHaveBeenCalled();

    // Valid resolution notes
    fireEvent.change(notesTextarea, {
      target: { value: 'Ante-room door closed, evaporator brought temperature down to 12.5C' },
    });
    fireEvent.click(confirmButton);

    await waitFor(() => {
      expect(handleResolve).toHaveBeenCalledWith(
        'alert-1',
        'Ante-room door closed, evaporator brought temperature down to 12.5C'
      );
    });
  });

  it('5. Manager configures a new monitoring location with threshold validation', async () => {
    const handleCreate = vi.fn().mockResolvedValue(undefined);

    render(
      <QueryClientProvider client={queryClient}>
        <MonitoringLocationModal
          isOpen={true}
          onClose={vi.fn()}
          onSubmitCreate={handleCreate}
          onSubmitUpdate={vi.fn()}
        />
      </QueryClientProvider>
    );

    expect(screen.getByText('Configure New Monitoring Point')).toBeInTheDocument();

    // Wait for warehouse options to load
    await screen.findByText('Nashik Central Cold Hub (WH-NSK-01)');
    const selects = screen.getAllByRole('combobox');
    fireEvent.change(selects[0], { target: { value: 'wh-test-1' } });

    // Fill valid data
    fireEvent.change(screen.getByPlaceholderText('e.g. Chamber 1 Central Zone'), {
      target: { value: 'Chamber 2 Deep Freeze' },
    });
    fireEvent.change(screen.getByPlaceholderText('e.g. CH1-S01'), {
      target: { value: 'CH2-DF' },
    });

    const createButton = screen.getByRole('button', { name: /Create Point/i });
    fireEvent.click(createButton);

    await waitFor(() => {
      expect(handleCreate).toHaveBeenCalledWith(
        expect.objectContaining({
          name: 'Chamber 2 Deep Freeze',
          code: 'CH2-DF',
          min_temperature: 0,
          max_temperature: 4,
          unit: 'CELSIUS',
        })
      );
    });
  });

  it('6. RBAC: Staff user cannot see Add Zone or Resolve Alert buttons', async () => {
    setupAuthMock(mockStaffUser);

    render(
      <QueryClientProvider client={queryClient}>
        <ToastProvider>
          <MemoryRouter>
            <TemperatureMonitoringPage />
          </MemoryRouter>
        </ToastProvider>
      </QueryClientProvider>
    );

    // Add Zone button should NOT be rendered for STAFF
    expect(screen.queryByRole('button', { name: /Add Zone/i })).not.toBeInTheDocument();

    // Record Observation SHOULD be rendered for STAFF
    expect(screen.getByRole('button', { name: /Record Observation/i })).toBeInTheDocument();

    // Switch to Condition Alerts tab
    const alertsTab = await screen.findByRole('button', { name: /Condition Alerts/i });
    fireEvent.click(alertsTab);

    // Resolve button should NOT be rendered for STAFF
    expect(screen.queryByRole('button', { name: /^Resolve$/i })).not.toBeInTheDocument();
  });

  it('7. Renders the observation ledger table with operator attribution', async () => {
    setupAuthMock(mockStaffUser);

    render(
      <QueryClientProvider client={queryClient}>
        <ToastProvider>
          <MemoryRouter>
            <TemperatureMonitoringPage />
          </MemoryRouter>
        </ToastProvider>
      </QueryClientProvider>
    );

    // Switch to Observation Ledger tab
    const ledgerTab = await screen.findByRole('button', { name: /Observation Ledger/i });
    fireEvent.click(ledgerTab);

    expect(await screen.findByText('Observation Log & Readings Ledger')).toBeInTheDocument();
    expect(screen.getByText('Routine 2-hour log')).toBeInTheDocument();
    expect(screen.getByText('Ante-room roll-up door open for truck staging')).toBeInTheDocument();
    expect(screen.getAllByText('Warehouse Operator').length).toBeGreaterThan(0);
  });
});
