import React from 'react';
import { RefreshCw } from 'lucide-react';
import { PageHeader } from '../../components/common/PageHeader';
import { Button } from '../../components/common/Button';
import { LoadingSpinner } from '../../components/common/LoadingSpinner';
import { ErrorAlert } from '../../components/common/ErrorAlert';
import { useDashboardSummary, useWarehouseOverview } from '../../hooks/useDashboard';
import { FacilityOverviewCards } from '../../components/dashboard/FacilityOverviewCards';
import { WarehouseOccupancySection } from '../../components/dashboard/WarehouseOccupancySection';
import { InventoryOverviewSection } from '../../components/dashboard/InventoryOverviewSection';
import { InwardOperationsSection } from '../../components/dashboard/InwardOperationsSection';
import { OutwardOperationsSection } from '../../components/dashboard/OutwardOperationsSection';
import { CycleCountOverviewSection } from '../../components/dashboard/CycleCountOverviewSection';
import { TemperatureConditionSection } from '../../components/dashboard/TemperatureConditionSection';
import { OperationalAlertsAndActivity } from '../../components/dashboard/OperationalAlertsAndActivity';

export const OperationsDashboardPage: React.FC = () => {
  const {
    data: summary,
    isLoading: isSummaryLoading,
    isError: isSummaryError,
    error: summaryError,
    refetch: refetchSummary,
    isFetching: isSummaryFetching,
  } = useDashboardSummary();

  const {
    data: warehouseOverview,
    isLoading: isWarehouseLoading,
    isError: isWarehouseError,
    error: warehouseError,
    refetch: refetchWarehouse,
    isFetching: isWarehouseFetching,
  } = useWarehouseOverview();

  const isInitialLoading = isSummaryLoading || isWarehouseLoading;
  const isFetching = isSummaryFetching || isWarehouseFetching;

  const handleRefresh = () => {
    refetchSummary();
    refetchWarehouse();
  };

  if (isInitialLoading) {
    return (
      <div className="flex flex-col items-center justify-center min-h-[400px]">
        <LoadingSpinner size="lg" />
        <p className="text-xs text-slate-500 mt-3">Loading warehouse operations command center...</p>
      </div>
    );
  }

  if (isSummaryError || isWarehouseError || !summary) {
    const errorMsg =
      (summaryError as Error)?.message ||
      (warehouseError as Error)?.message ||
      'Failed to load operational dashboard summary.';
    return (
      <div className="space-y-4">
        <PageHeader
          title="Warehouse Operations Dashboard"
          breadcrumbs={[{ label: 'Operations' }, { label: 'Dashboard' }]}
        />
        <ErrorAlert message={errorMsg} />
        <Button variant="secondary" onClick={handleRefresh}>
          Retry Connection
        </Button>
      </div>
    );
  }

  const {
    capacity,
    slot_statuses,
    over_capacity_slots_count,
    physical_stock,
    throughput_today,
    operational_queues,
    recent_movements,
  } = summary;

  const warehouses = warehouseOverview?.warehouses || [];

  return (
    <div className="space-y-6 pb-12">
      {/* Header */}
      <PageHeader
        title="Warehouse Operations Dashboard"
        subtitle="Unified cold-chain command center: live facility capacity, chamber conditions, dock queues, and physical inventory."
        breadcrumbs={[{ label: 'Operations' }, { label: 'Dashboard' }]}
        actionSlot={
          <Button
            variant="secondary"
            size="sm"
            onClick={handleRefresh}
            isLoading={isFetching}
            leftIcon={<RefreshCw className={`w-3.5 h-3.5 ${isFetching ? 'animate-spin' : ''}`} />}
          >
            Refresh Data
          </Button>
        }
      />

      {/* Actionable Alerts (Top Priority) */}
      <OperationalAlertsAndActivity
        openTemperatureAlertsCount={operational_queues.open_temperature_alerts_count}
        overCapacitySlotsCount={over_capacity_slots_count}
        quarantinedBatchesCount={operational_queues.quarantined_batches_count}
        pendingStockCountsCount={operational_queues.pending_stock_counts_count}
        vehiclesAtGateCount={operational_queues.vehicles_at_gate_count}
        recentMovements={recent_movements}
      />

      {/* Facility Topology & Unit-Segregated Capacity */}
      <FacilityOverviewCards
        capacity={capacity}
        slotStatuses={slot_statuses}
        overCapacitySlotsCount={over_capacity_slots_count}
      />

      {/* Warehouse Comparative Occupancy */}
      <WarehouseOccupancySection warehouses={warehouses} />

      {/* Inward & Outward Operational Queues */}
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
        <InwardOperationsSection
          inwardThroughput={throughput_today.inward}
          pendingBookingsCount={operational_queues.pending_bookings_count}
          confirmedBookingsCount={operational_queues.confirmed_bookings_awaiting_receipt_count}
          draftGrnsCount={operational_queues.draft_grns_count}
        />
        <OutwardOperationsSection
          throughputToday={throughput_today}
          confirmedOrdersCount={operational_queues.confirmed_orders_awaiting_dispatch_count}
          pickingCount={operational_queues.dispatches_picking_count}
          vehiclesAtGateCount={operational_queues.vehicles_at_gate_count}
        />
      </div>

      {/* Cycle Counts & Temperature Monitoring Controls */}
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
        <CycleCountOverviewSection
          pendingStockCountsCount={operational_queues.pending_stock_counts_count}
          approvedStockCountsCount={operational_queues.approved_stock_counts_count}
        />
        <TemperatureConditionSection
          openTemperatureAlertsCount={operational_queues.open_temperature_alerts_count}
          acknowledgedTemperatureAlertsCount={
            operational_queues.acknowledged_temperature_alerts_count
          }
        />
      </div>

      {/* Physical Inventory Breakdown */}
      <InventoryOverviewSection
        physicalStock={physical_stock}
        quarantinedBatchesCount={operational_queues.quarantined_batches_count}
        damagedBatchesCount={operational_queues.damaged_batches_count}
      />
    </div>
  );
};
