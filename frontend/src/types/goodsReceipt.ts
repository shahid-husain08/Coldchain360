/**
 * Goods Receipt Note (GRN) & Inward Dock Intake Types
 * Strictly aligned with FastAPI schemas in backend/app/schemas/goods_receipt.py
 */

import { CapacityUnit } from './warehouse';

export type GoodsReceiptStatus = 'DRAFT' | 'APPROVED' | 'REJECTED' | 'CANCELLED';

export interface GoodsReceiptLineCreate {
  commodity: string;
  variety: string;
  grade: string;
  quantity: string | number;
  unit?: CapacityUnit;
  storage_slot_id: string;
  booking_allocation_id?: string | null;
  remarks?: string | null;
}

export interface GoodsReceiptLineResponse {
  id: string;
  organization_id: string;
  goods_receipt_id: string;
  storage_slot_id?: string | null;
  booking_allocation_id?: string | null;
  commodity: string;
  variety: string;
  grade: string;
  quantity: string | number;
  unit: CapacityUnit;
  remarks?: string | null;
  created_at: string;
}

export interface GoodsReceiptCreate {
  customer_id: string;
  warehouse_id: string;
  booking_id?: string | null;
  vehicle_number: string;
  driver_name?: string | null;
  weighbridge_slip_number?: string | null;
  gross_weight: string | number;
  tare_weight: string | number;
  weight_unit?: string; // Default: 'KG'
  notes?: string | null;
  received_at?: string | null; // ISO UTC
  lines: GoodsReceiptLineCreate[];
}

export interface GoodsReceiptUpdate {
  vehicle_number?: string;
  driver_name?: string | null;
  weighbridge_slip_number?: string | null;
  gross_weight?: string | number;
  tare_weight?: string | number;
  notes?: string | null;
  lines?: GoodsReceiptLineCreate[];
}

export interface GoodsReceiptResponse {
  id: string;
  organization_id: string;
  customer_id: string;
  warehouse_id?: string | null;
  booking_id?: string | null;
  created_by_user_id: string;
  approved_by_user_id?: string | null;
  grn_number: string;
  vehicle_number: string;
  driver_name?: string | null;
  weighbridge_slip_number?: string | null;
  gross_weight: string | number;
  tare_weight: string | number;
  net_weight: string | number;
  weight_unit: string;
  status: GoodsReceiptStatus;
  notes?: string | null;
  received_at: string;
  approved_at?: string | null;
  created_at: string;
  updated_at: string;
  lines: GoodsReceiptLineResponse[];
}

export interface GoodsReceiptListResponse {
  items: GoodsReceiptResponse[];
  total: number;
  limit: number;
  offset: number;
}

export interface GoodsReceiptQueryParams {
  customer_id?: string;
  warehouse_id?: string;
  booking_id?: string;
  status?: GoodsReceiptStatus;
  grn_number?: string;
  vehicle_number?: string;
  date_from?: string; // YYYY-MM-DD
  date_to?: string;   // YYYY-MM-DD
  limit?: number;
  offset?: number;
}

