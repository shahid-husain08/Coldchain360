/**
 * Outward Dispatch Orders, Batch Picking & Gate-Out Types
 * Strictly aligned with FastAPI schemas in backend/app/schemas/outward.py
 */

import { CapacityUnit } from './warehouse';

export type OutwardOrderStatus =
  | 'DRAFT'
  | 'CONFIRMED'
  | 'PARTIALLY_DISPATCHED'
  | 'COMPLETED'
  | 'CANCELLED';

export type DispatchStatus =
  | 'DRAFT'
  | 'PICKING'
  | 'PICKED'
  | 'DISPATCHED'
  | 'PARTIALLY_RETURNED'
  | 'RETURNED_TO_STOCK'
  | 'CANCELLED';

export type GatePassStatus = 'ISSUED' | 'DEPARTED' | 'CANCELLED_AT_GATE';

export type ReturnCondition = 'GOOD' | 'QUARANTINE' | 'DAMAGED';

// ============================================================================
// Outward Order Schemas
// ============================================================================

export interface OutwardOrderLineCreate {
  commodity: string;
  variety: string;
  grade?: string | null;
  batch_id?: string | null;
  requested_quantity: string | number;
  unit?: CapacityUnit;
}

export interface OutwardOrderLineResponse {
  id: string;
  organization_id: string;
  order_id: string;
  commodity: string;
  variety: string;
  grade?: string | null;
  batch_id?: string | null;
  requested_quantity: string | number;
  allocated_quantity: string | number;
  dispatched_quantity: string | number;
  unit: CapacityUnit;
  created_at: string;
  updated_at: string;
}

export interface OutwardOrderCreate {
  customer_id: string;
  warehouse_id: string;
  order_date?: string | null; // YYYY-MM-DD
  requested_dispatch_date?: string | null; // YYYY-MM-DD
  notes?: string | null;
  lines: OutwardOrderLineCreate[];
}

export interface OutwardOrderUpdate {
  requested_dispatch_date?: string | null;
  notes?: string | null;
  lines?: OutwardOrderLineCreate[];
}

export interface OutwardOrderResponse {
  id: string;
  organization_id: string;
  order_number: string;
  customer_id: string;
  warehouse_id: string;
  order_date: string;
  status: OutwardOrderStatus;
  requested_dispatch_date?: string | null;
  notes?: string | null;
  created_by_user_id: string;
  confirmed_by_user_id?: string | null;
  confirmed_at?: string | null;
  created_at: string;
  updated_at: string;
  lines: OutwardOrderLineResponse[];
}

export interface OutwardOrderListResponse {
  items: OutwardOrderResponse[];
  total: number;
  limit: number;
  offset: number;
}

export interface OutwardOrderQueryParams {
  status?: OutwardOrderStatus;
  customer_id?: string;
  warehouse_id?: string;
  order_number?: string;
  limit?: number;
  offset?: number;
}

// ============================================================================
// Outward Dispatch Schemas
// ============================================================================

export interface OutwardDispatchItemCreate {
  order_line_id: string;
  batch_id: string;
  storage_slot_id: string;
  allocated_quantity: string | number;
}

export interface OutwardDispatchItemResponse {
  id: string;
  organization_id: string;
  dispatch_id: string;
  order_line_id: string;
  batch_id: string;
  batch_number?: string | null;
  commodity?: string | null;
  variety?: string | null;
  storage_slot_id: string;
  storage_slot_code?: string | null;
  allocated_quantity: string | number;
  picked_quantity: string | number;
  dispatched_quantity: string | number;
  returned_quantity: string | number;
  remaining_returnable?: string | number | null;
  unit: CapacityUnit;
  created_at: string;
  updated_at: string;
}

export interface OutwardDispatchCreate {
  order_id: string;
  unit?: CapacityUnit;
  vehicle_number?: string | null;
  driver_name?: string | null;
  driver_phone?: string | null;
  transporter_name?: string | null;
  remarks?: string | null;
  auto_allocate_fifo?: boolean;
  manual_items?: OutwardDispatchItemCreate[] | null;
}

export interface ConfirmPickItem {
  item_id: string;
  picked_quantity: string | number;
}

export interface ConfirmPickRequest {
  items: ConfirmPickItem[];
}

export interface DispatchLogisticsUpdate {
  vehicle_number: string;
  driver_name: string;
  driver_phone?: string | null;
  transporter_name?: string | null;
  weighbridge_slip_number?: string | null;
  gross_weight?: string | number | null;
  tare_weight?: string | number | null;
  weight_unit?: string;
  remarks?: string | null;
}

export interface PickSheetTaskResponse {
  item_id: string;
  order_line_id: string;
  chamber_id?: string | null;
  chamber_name?: string | null;
  floor_id?: string | null;
  floor_number?: number | null;
  storage_slot_id: string;
  storage_slot_code: string;
  batch_id: string;
  batch_number: string;
  commodity: string;
  variety: string;
  grade?: string | null;
  allocated_quantity: string | number;
  unit: CapacityUnit;
}

export interface PickSheetResponse {
  dispatch_id: string;
  dispatch_number: string;
  order_number: string;
  warehouse_id: string;
  warehouse_name: string;
  customer_id: string;
  customer_name: string;
  status: DispatchStatus;
  unit: CapacityUnit;
  tasks: PickSheetTaskResponse[];
}

export interface OutwardDispatchResponse {
  id: string;
  organization_id: string;
  dispatch_number: string;
  order_id: string;
  customer_id: string;
  warehouse_id: string;
  status: DispatchStatus;
  unit: CapacityUnit;
  vehicle_number?: string | null;
  driver_name?: string | null;
  driver_phone?: string | null;
  transporter_name?: string | null;
  weighbridge_slip_number?: string | null;
  gross_weight?: string | number | null;
  tare_weight?: string | number | null;
  net_weight?: string | number | null;
  weight_unit: string;
  dispatched_at?: string | null;
  dispatched_by_user_id?: string | null;
  created_by_user_id: string;
  remarks?: string | null;
  created_at: string;
  updated_at: string;
  items: OutwardDispatchItemResponse[];
  gate_pass_id?: string | null;
  gate_pass_number?: string | null;
}

export interface OutwardDispatchListResponse {
  items: OutwardDispatchResponse[];
  total: number;
  limit: number;
  offset: number;
}

export interface OutwardDispatchQueryParams {
  order_id?: string;
  customer_id?: string;
  warehouse_id?: string;
  status?: DispatchStatus;
  dispatch_number?: string;
  vehicle_number?: string;
  limit?: number;
  offset?: number;
}

// ============================================================================
// Return to Stock Schemas
// ============================================================================

export interface ReturnItemRequest {
  dispatch_item_id: string;
  returned_quantity: string | number;
  condition: ReturnCondition;
  destination_slot_id?: string | null;
}

export interface DispatchReturnCreate {
  reason: string;
  items: ReturnItemRequest[];
}

export interface OutwardDispatchReturnResponse {
  id: string;
  organization_id: string;
  return_number: string;
  dispatch_id: string;
  dispatch_item_id: string;
  original_batch_id: string;
  original_batch_number?: string | null;
  receiving_batch_id: string;
  receiving_batch_number?: string | null;
  destination_slot_id: string;
  destination_slot_code?: string | null;
  returned_quantity: string | number;
  unit: CapacityUnit;
  condition: ReturnCondition;
  reason: string;
  returned_by_user_id: string;
  created_at: string;
}

// ============================================================================
// Gate Pass Schemas
// ============================================================================

export interface GatePassItemTally {
  commodity: string;
  variety: string;
  grade?: string | null;
  loaded_quantity: string | number;
  unit: CapacityUnit;
}

export interface GatePassResponse {
  id: string;
  organization_id: string;
  gate_pass_number: string;
  dispatch_id: string;
  dispatch_number?: string | null;
  warehouse_id: string;
  warehouse_name?: string | null;
  vehicle_number: string;
  driver_name: string;
  driver_phone?: string | null;
  total_quantity: string | number;
  unit: CapacityUnit;
  net_weight?: string | number | null;
  status: GatePassStatus;
  issued_at: string;
  issued_by_user_id: string;
  departed_at?: string | null;
  verified_by_user_id?: string | null;
  gate_remarks?: string | null;
  cancellation_reason?: string | null;
  created_at: string;
  updated_at: string;
  tallies: GatePassItemTally[];
}

export interface GatePassListResponse {
  items: GatePassResponse[];
  total: number;
  limit: number;
  offset: number;
}

export interface GatePassQueryParams {
  status?: GatePassStatus;
  warehouse_id?: string;
  vehicle_number?: string;
  limit?: number;
  offset?: number;
}

export interface GatePassExitRequest {
  gate_remarks?: string | null;
}

export interface GatePassCancelRequest {
  cancellation_reason: string;
}

