import { CapacityUnit } from './warehouse';
import { StockMovementType } from './inventory';

export interface UnitQuantityBreakdown {
  unit: CapacityUnit;
  quantity: string | number;
  batch_count?: number | null;
}

export interface UnitCapacityBreakdown {
  unit: CapacityUnit;
  nominal_capacity: string | number;
  physical_stock: string | number;
  active_reservations: string | number;
  available_capacity: string | number;
  occupancy_percentage?: string | number | null;
}

export interface SlotStatusBreakdown {
  total_slots: number;
  available_slots: number;
  partial_slots: number;
  occupied_slots: number;
  reserved_slots: number;
  maintenance_slots: number;
  inactive_slots: number;
}

export interface ThroughputBreakdown {
  count: number;
  quantities: UnitQuantityBreakdown[];
  total_weight_kg: string | number;
}

export interface ThroughputSummary {
  inward: ThroughputBreakdown;
  gross_outward: ThroughputBreakdown;
  returns: ThroughputBreakdown;
  net_outward: ThroughputBreakdown;
}

export interface OperationalQueues {
  pending_bookings_count: number;
  confirmed_bookings_awaiting_receipt_count: number;
  draft_grns_count: number;
  confirmed_orders_awaiting_dispatch_count: number;
  dispatches_picking_count: number;
  vehicles_at_gate_count: number;
  quarantined_batches_count: number;
  damaged_batches_count: number;
  pending_stock_counts_count: number;
  approved_stock_counts_count: number;
  open_temperature_alerts_count: number;
  acknowledged_temperature_alerts_count: number;
}

export interface RecentStockMovementItem {
  id: string;
  timestamp: string;
  movement_type: StockMovementType;
  batch_number: string;
  commodity: string;
  variety?: string | null;
  quantity: string | number;
  unit: CapacityUnit;
  source_slot_code?: string | null;
  destination_slot_code?: string | null;
  reference_type: string;
  reference_id?: string | null;
  performed_by_name?: string | null;
}

export interface DashboardSummaryResponse {
  organization_id: string;
  as_of: string;
  slot_statuses: SlotStatusBreakdown;
  physical_stock: UnitQuantityBreakdown[];
  capacity: UnitCapacityBreakdown[];
  over_capacity_slots_count: number;
  throughput_today: ThroughputSummary;
  operational_queues: OperationalQueues;
  recent_movements: RecentStockMovementItem[];
}

export interface WarehouseOverviewItem {
  warehouse_id: string;
  warehouse_name: string;
  warehouse_code: string;
  is_active: boolean;
  total_chambers: number;
  total_floors: number;
  slot_statuses: SlotStatusBreakdown;
  capacity: UnitCapacityBreakdown[];
  over_capacity_slots_count: number;
  throughput_today: ThroughputSummary;
}

export interface WarehouseOverviewResponse {
  organization_id: string;
  as_of: string;
  warehouses: WarehouseOverviewItem[];
}

export interface CustomerBookingCounts {
  pending: number;
  confirmed: number;
  partially_received: number;
  completed: number;
  cancelled: number;
}

export interface CustomerRecentActivityItem {
  id: string;
  activity_type: string;
  reference_number: string;
  timestamp: string;
  commodity: string;
  quantity: string | number;
  unit: CapacityUnit;
  status: string;
}

export interface CustomerDashboardResponse {
  customer_id: string;
  customer_name: string;
  customer_code: string;
  customer_type: string;
  as_of: string;
  physical_stock: UnitQuantityBreakdown[];
  active_batches_count: number;
  booking_counts: CustomerBookingCounts;
  recent_activity: CustomerRecentActivityItem[];
}

