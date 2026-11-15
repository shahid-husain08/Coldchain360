import { CapacityUnit } from './warehouse';

export type BatchStatus = 'ACTIVE' | 'QUARANTINE' | 'DAMAGED' | 'DEPLETED';

export type SlotStatus =
  | 'AVAILABLE'
  | 'PARTIAL'
  | 'OCCUPIED'
  | 'RESERVED'
  | 'MAINTENANCE'
  | 'INACTIVE';

export type StockMovementType = 'INWARD' | 'OUTWARD' | 'TRANSFER' | 'ADJUSTMENT';

export interface BatchLocationDetailResponse {
  id: string;
  batch_id?: string | null;
  batch_number?: string | null;
  commodity?: string | null;
  variety?: string | null;
  grade?: string | null;
  storage_slot_id: string;
  storage_slot_code?: string | null;
  floor_id?: string | null;
  floor_name?: string | null;
  chamber_id?: string | null;
  chamber_name?: string | null;
  warehouse_id?: string | null;
  warehouse_name?: string | null;
  current_quantity: string | number;
  unit: CapacityUnit;
}

export interface BatchResponse {
  id: string;
  organization_id: string;
  batch_number: string;
  commodity: string;
  variety: string;
  grade?: string | null;
  original_quantity: string | number;
  current_quantity: string | number;
  unit: CapacityUnit;
  received_date: string;
  status: BatchStatus;
  customer_id: string;
  customer_name?: string | null;
  goods_receipt_id?: string | null;
  goods_receipt_number?: string | null;
  locations: BatchLocationDetailResponse[];
  created_at: string;
  updated_at: string;
}

export interface BatchListResponse {
  items: BatchResponse[];
  total: number;
  limit: number;
  offset: number;
}

export interface BatchQueryParams {
  customer_id?: string;
  commodity?: string;
  status?: BatchStatus;
  warehouse_id?: string;
  limit?: number;
  offset?: number;
}

export interface SlotInventoryResponse {
  slot_id: string;
  slot_code: string;
  slot_name: string;
  status: SlotStatus;
  capacity: string | number;
  unit: CapacityUnit;
  physical_inventory: string | number;
  active_reservations: string | number;
  available_capacity: string | number;
  is_over_capacity: boolean;
  over_capacity_quantity: string | number;
  effective_available_capacity: string | number;
  batches: BatchLocationDetailResponse[];
}

export interface FloorInventoryResponse {
  floor_id: string;
  floor_number: number;
  floor_name: string;
  capacity: string | number;
  physical_inventory: string | number;
  active_reservations: string | number;
  available_capacity: string | number;
  unit: CapacityUnit;
  slots: SlotInventoryResponse[];
}

export interface ChamberInventoryResponse {
  chamber_id: string;
  chamber_name: string;
  capacity: string | number;
  physical_inventory: string | number;
  active_reservations: string | number;
  available_capacity: string | number;
  unit: CapacityUnit;
  floors: FloorInventoryResponse[];
}

export interface WarehouseInventorySummaryResponse {
  warehouse_id: string;
  warehouse_name: string;
  warehouse_code: string;
  total_capacity: string | number;
  total_physical_inventory: string | number;
  total_active_reservations: string | number;
  total_available_capacity: string | number;
  unit: CapacityUnit;
  chambers: ChamberInventoryResponse[];
}

export interface InventorySummaryResponse {
  organization_id: string;
  total_batches: number;
  active_batches: number;
  quarantined_batches: number;
  damaged_batches: number;
  depleted_batches: number;
  total_physical_quantity: string | number;
  total_capacity: string | number;
  total_active_reservations: string | number;
  total_available_capacity: string | number;
  unit: CapacityUnit;
  warehouses: WarehouseInventorySummaryResponse[];
}

export interface InventorySummaryQueryParams {
  warehouse_id?: string;
}

export interface StockMovementResponse {
  id: string;
  movement_type: StockMovementType;
  quantity: string | number;
  unit: CapacityUnit;
  batch_id: string;
  batch_number?: string | null;
  commodity?: string | null;
  variety?: string | null;
  source_slot_id?: string | null;
  source_slot_code?: string | null;
  destination_slot_id?: string | null;
  destination_slot_code?: string | null;
  reference_type: string;
  reference_id?: string | null;
  performed_by_user_id?: string | null;
  performed_by_user_name?: string | null;
  remarks?: string | null;
  created_at: string;
}

export interface StockMovementListResponse {
  items: StockMovementResponse[];
  total: number;
  limit: number;
  offset: number;
}

export interface StockMovementQueryParams {
  batch_id?: string;
  movement_type?: StockMovementType;
  slot_id?: string;
  limit?: number;
  offset?: number;
}

// ----------------------------------------------------------------------------
// Inter-Slot Stock Transfer Types (Phase 5B.2)
// ----------------------------------------------------------------------------

export interface StockTransferCreate {
  batch_id: string;
  source_slot_id: string;
  destination_slot_id: string;
  quantity: string | number;
  remarks: string;
}

export interface StockTransferResponse {
  movement_id: string;
  batch_id: string;
  batch_number: string;
  source_slot_id: string;
  source_slot_code: string;
  destination_slot_id: string;
  destination_slot_code: string;
  quantity: string | number;
  unit: CapacityUnit;
  performed_by_user_id: string;
  remarks?: string | null;
  created_at: string;
}

// ----------------------------------------------------------------------------
// Physical Stock Count & Reconciliation Types (Phase 5B.3)
// ----------------------------------------------------------------------------

export type PhysicalCountStatus = 'DRAFT' | 'SUBMITTED' | 'APPROVED' | 'REJECTED' | 'POSTED';

export interface PhysicalStockCountCreate {
  warehouse_id: string;
  storage_slot_id: string;
  batch_id: string;
  counted_quantity: string | number;
  discrepancy_reason?: string | null;
}

export interface PhysicalStockCountResponse {
  id: string;
  count_number: string;
  warehouse_id: string;
  warehouse_name?: string | null;
  storage_slot_id: string;
  storage_slot_code?: string | null;
  batch_id: string;
  batch_number?: string | null;
  commodity?: string | null;
  variety?: string | null;
  expected_quantity: string | number;
  counted_quantity: string | number;
  variance_quantity: string | number;
  unit: CapacityUnit;
  status: PhysicalCountStatus;
  discrepancy_reason?: string | null;
  counted_by_user_id: string;
  counted_by_user_name?: string | null;
  counted_at: string;
  approved_by_user_id?: string | null;
  approved_by_user_name?: string | null;
  approved_at?: string | null;
  posted_at?: string | null;
  stock_movement_id?: string | null;
  created_at: string;
  updated_at: string;
}

export interface PhysicalStockCountListResponse {
  items: PhysicalStockCountResponse[];
  total: number;
  limit: number;
  offset: number;
}

export interface PhysicalStockCountQueryParams {
  warehouse_id?: string;
  status?: PhysicalCountStatus;
  limit?: number;
  offset?: number;
}

export interface StockAdjustmentCreate {
  batch_id: string;
  storage_slot_id: string;
  adjustment_quantity: string | number;
  reason: string;
}

export interface StockAdjustmentResponse {
  movement_id: string;
  batch_id: string;
  batch_number: string;
  storage_slot_id: string;
  storage_slot_code: string;
  previous_slot_quantity: string | number;
  new_slot_quantity: string | number;
  previous_batch_quantity: string | number;
  new_batch_quantity: string | number;
  adjustment_quantity: string | number;
  unit: CapacityUnit;
  reason: string;
  performed_by_user_id: string;
  created_at: string;
}


