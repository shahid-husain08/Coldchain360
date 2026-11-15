/**
 * Storage Space Booking Types
 * Strictly aligned with FastAPI schemas in backend/app/schemas/booking.py
 */

import { CapacityUnit } from './warehouse';

export type BookingStatus =
  | 'PENDING'
  | 'CONFIRMED'
  | 'CANCELLED'
  | 'EXPIRED'
  | 'PARTIALLY_RECEIVED'
  | 'COMPLETED';

export interface BookingAllocationItem {
  storage_slot_id: string;
  reserved_quantity: string | number;
}

export interface BookingAllocationResponse {
  id: string;
  organization_id: string;
  booking_id: string;
  storage_slot_id: string;
  reserved_quantity: string | number;
  capacity_unit: CapacityUnit;
  created_at: string;
}

export interface BookingCreate {
  customer_id: string;
  warehouse_id: string;
  commodity: string;
  variety?: string | null;
  requested_quantity: string | number;
  capacity_unit?: CapacityUnit;
  expected_arrival_date: string; // YYYY-MM-DD
  expires_at?: string | null;   // ISO UTC
  notes?: string | null;
  preferred_slot_id?: string | null;
  allocations?: BookingAllocationItem[] | null;
}

export interface BookingResponse {
  id: string;
  organization_id: string;
  booking_number: string;
  customer_id: string;
  warehouse_id?: string | null;
  preferred_slot_id?: string | null;
  created_by_user_id?: string | null;
  booking_date: string;
  expected_arrival_date: string;
  expires_at?: string | null;
  commodity: string;
  variety?: string | null;
  requested_quantity: string | number;
  capacity_unit: CapacityUnit;
  status: BookingStatus;
  notes?: string | null;
  created_at: string;
  updated_at: string;
  allocations: BookingAllocationResponse[];
}

export interface BookingListResponse {
  items: BookingResponse[];
  total: number;
  limit: number;
  offset: number;
}

export interface BookingQueryParams {
  customer_id?: string;
  warehouse_id?: string;
  status?: BookingStatus;
  commodity?: string;
  booking_number?: string;
  arrival_date_from?: string;
  arrival_date_to?: string;
  limit?: number;
  offset?: number;
}

