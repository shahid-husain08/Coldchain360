import { getApiBaseUrl } from './api';

// ============================================================================
// Enums & Literals matching Backend Models
// ============================================================================

export type CapacityUnit = 'BAGS' | 'CRATES' | 'KG';
export type BatchStatus = 'ACTIVE' | 'QUARANTINE' | 'DAMAGED' | 'DEPLETED';
export type CustomerType = 'FARMER' | 'TRADER' | 'AGGREGATOR' | 'PROCESSOR';
export type GoodsReceiptStatus = 'DRAFT' | 'APPROVED' | 'CANCELLED';
export type DispatchStatus = 'DRAFT' | 'ALLOCATED' | 'PICKED' | 'DISPATCHED' | 'CANCELLED';
export type GatePassStatus = 'ACTIVE' | 'EXITED' | 'CANCELLED';
export type BookingStatus = 'PENDING' | 'CONFIRMED' | 'PARTIALLY_RECEIVED' | 'COMPLETED' | 'CANCELLED' | 'EXPIRED';
export type SlotStatus = 'AVAILABLE' | 'OCCUPIED' | 'PARTIAL' | 'MAINTENANCE' | 'INACTIVE';
export type StockMovementType = 'INWARD' | 'OUTWARD' | 'TRANSFER' | 'ADJUSTMENT';

// ============================================================================
// Response Models
// ============================================================================

export interface UnitQuantitySummary {
  unit: CapacityUnit;
  total_quantity: string | number;
  item_count: number;
}

export interface ReportPageResponse<T> {
  items: T[];
  total: number;
  limit: number;
  offset: number;
  unit_summaries?: UnitQuantitySummary[];
  extra_summary?: Record<string, any>;
}

// 1. Current Stock
export interface CurrentStockItem {
  batch_id: string;
  batch_number: string;
  customer_id: string;
  customer_name: string;
  customer_code: string;
  warehouse_id: string;
  warehouse_name: string;
  chamber_name?: string | null;
  floor_number?: number | null;
  slot_id?: string | null;
  slot_code?: string | null;
  commodity: string;
  variety: string;
  grade?: string | null;
  current_quantity: string | number;
  unit: CapacityUnit;
  received_date: string;
  days_in_storage: number;
  batch_status: BatchStatus;
}

// 2. Warehouse Capacity
export interface CapacityReportItem {
  warehouse_id: string;
  warehouse_name: string;
  chamber_name: string;
  floor_number: number;
  slot_id: string;
  slot_code: string;
  slot_name: string;
  slot_status: SlotStatus;
  nominal_capacity: string | number;
  capacity_unit: CapacityUnit;
  physical_occupied: string | number;
  active_reservations: string | number;
  available_capacity: string | number;
  occupancy_percentage?: string | number | null;
  is_over_capacity: boolean;
  stored_batches_count: number;
}

// 3. Customer Stock
export interface CustomerStockItem {
  customer_id: string;
  customer_name: string;
  customer_code: string;
  customer_type: CustomerType;
  batch_id: string;
  batch_number: string;
  commodity: string;
  variety: string;
  grade?: string | null;
  warehouse_name: string;
  slot_codes?: string[] | null;
  original_quantity: string | number;
  current_quantity: string | number;
  unit: CapacityUnit;
  received_date: string;
  days_in_storage: number;
  status: BatchStatus;
}

// 4. Inward History
export interface InwardHistoryItem {
  grn_id: string;
  grn_number: string;
  status: GoodsReceiptStatus;
  received_at: string;
  approved_at?: string | null;
  customer_id: string;
  customer_name: string;
  customer_code: string;
  warehouse_id?: string | null;
  warehouse_name?: string | null;
  booking_id?: string | null;
  booking_number?: string | null;
  vehicle_number: string;
  driver_name?: string | null;
  weighbridge_slip_number?: string | null;
  gross_weight: string | number;
  tare_weight: string | number;
  net_weight: string | number;
  weight_unit: string;
  total_produce_quantity: string | number;
  produce_unit: CapacityUnit;
  lines_count: number;
  created_by_user_name?: string | null;
  approved_by_user_name?: string | null;
  notes?: string | null;
}

// 5. Outward History
export interface OutwardHistoryItem {
  dispatch_id: string;
  dispatch_number: string;
  order_id: string;
  order_number: string;
  order_date: string;
  customer_id: string;
  customer_name: string;
  customer_code: string;
  warehouse_id: string;
  warehouse_name: string;
  status: DispatchStatus;
  unit: CapacityUnit;
  vehicle_number?: string | null;
  driver_name?: string | null;
  transporter_name?: string | null;
  weighbridge_slip_number?: string | null;
  gross_weight?: string | number | null;
  tare_weight?: string | number | null;
  net_weight?: string | number | null;
  weight_unit: string;
  dispatched_at?: string | null;
  gate_pass_id?: string | null;
  gate_pass_number?: string | null;
  gate_pass_status?: GatePassStatus | null;
  departed_at?: string | null;
  gross_dispatched_quantity: string | number;
  returned_quantity: string | number;
  net_dispatched_quantity: string | number;
  returns_count: number;
  dispatched_by_user_name?: string | null;
}

// 6. Booking History
export interface BookingReportItem {
  booking_id: string;
  booking_number: string;
  booking_date: string;
  expected_arrival_date: string;
  expires_at?: string | null;
  status: BookingStatus;
  customer_id: string;
  customer_name: string;
  customer_code: string;
  warehouse_id?: string | null;
  warehouse_name?: string | null;
  commodity: string;
  variety?: string | null;
  requested_quantity: string | number;
  received_quantity: string | number;
  allocated_reserved_quantity: string | number;
  allocated_received_quantity: string | number;
  allocated_remaining_reserved_quantity: string | number;
  capacity_unit: CapacityUnit;
  allocated_slots_count: number;
  is_active_reservation: boolean;
}

// 7. Stock Movement Ledger
export interface StockLedgerItem {
  movement_id: string;
  created_at: string;
  movement_type: StockMovementType;
  batch_id: string;
  batch_number: string;
  commodity: string;
  variety: string;
  quantity: string | number;
  unit: CapacityUnit;
  source_slot_id?: string | null;
  source_slot_code?: string | null;
  destination_slot_id?: string | null;
  destination_slot_code?: string | null;
  reference_type: string;
  reference_id?: string | null;
  performed_by_user_id?: string | null;
  performed_by_user_name?: string | null;
  remarks?: string | null;
}

// 8. Batch Storage Ageing
export interface BatchAgeingItem {
  batch_id: string;
  batch_number: string;
  customer_id: string;
  customer_name: string;
  customer_code: string;
  warehouse_name: string;
  slot_codes?: string[] | null;
  commodity: string;
  variety: string;
  grade?: string | null;
  original_quantity: string | number;
  current_quantity: string | number;
  unit: CapacityUnit;
  received_date: string;
  days_in_storage: number;
  ageing_bracket: string;
  batch_status?: BatchStatus | null;
}

// ============================================================================
// Query Parameters & Filter Definitions
// ============================================================================

export interface BaseReportFilters {
  limit?: number;
  offset?: number;
  commodity?: string;
  warehouse_id?: string;
  customer_id?: string;
  from_date?: string;
  to_date?: string;
}

export interface CurrentStockFilters extends BaseReportFilters {
  variety?: string;
  status?: BatchStatus;
  min_quantity?: number;
  chamber_id?: string;
  storage_slot_id?: string;
}

export interface CapacityFilters extends BaseReportFilters {
  chamber_id?: string;
  floor_id?: string;
  slot_status?: SlotStatus;
  capacity_unit?: CapacityUnit;
  only_over_capacity?: boolean;
  only_available?: boolean;
}

export interface CustomerStockFilters extends BaseReportFilters {
  variety?: string;
  status?: BatchStatus;
}

export interface InwardHistoryFilters extends BaseReportFilters {
  status?: GoodsReceiptStatus;
  vehicle_number?: string;
}

export interface OutwardHistoryFilters extends BaseReportFilters {
  status?: DispatchStatus;
  order_id?: string;
  vehicle_number?: string;
}

export interface BookingHistoryFilters extends BaseReportFilters {
  status?: BookingStatus;
  only_active_reservations?: boolean;
}

export interface StockLedgerFilters extends BaseReportFilters {
  movement_type?: StockMovementType;
  batch_id?: string;
  batch_number?: string;
  reference_type?: string;
}

export interface BatchAgeingFilters extends BaseReportFilters {
  variety?: string;
  status?: BatchStatus;
  ageing_bracket?: string; // '0-30' | '31-60' | '61-90' | '91-180' | '>180'
  min_quantity?: number;
}

// ============================================================================
// HTTP Fetch & Streaming CSV Utilities
// ============================================================================

const buildQueryString = (params: Record<string, any>): string => {
  const query = new URLSearchParams();
  for (const [key, value] of Object.entries(params)) {
    if (value !== undefined && value !== null && value !== '') {
      query.append(key, String(value));
    }
  }
  const qs = query.toString();
  return qs ? `?${qs}` : '';
};

export const formatApiErrorDetail = (errJson: any, defaultMessage: string): string => {
  if (!errJson) return defaultMessage;
  const detail = errJson.detail;
  if (typeof detail === 'string') {
    return detail;
  }
  if (Array.isArray(detail)) {
    const messages = detail
      .map((item: any) => {
        if (typeof item === 'string') return item;
        if (item && typeof item === 'object') {
          const loc = Array.isArray(item.loc)
            ? item.loc.filter((part: any) => part !== 'query' && part !== 'body').join('.')
            : '';
          const msg = item.msg || item.message || JSON.stringify(item);
          return loc ? `${loc}: ${msg}` : msg;
        }
        return String(item);
      })
      .filter(Boolean);
    return messages.length > 0 ? messages.join('; ') : defaultMessage;
  }
  if (detail && typeof detail === 'object') {
    if (typeof detail.msg === 'string') return detail.msg;
    if (typeof detail.message === 'string') return detail.message;
  }
  if (typeof errJson.message === 'string') {
    return errJson.message;
  }
  return defaultMessage;
};

export const fetchReport = async <T>(
  endpoint: string,
  filters: Record<string, any> = {},
  token: string | null = null
): Promise<ReportPageResponse<T>> => {
  const baseUrl = getApiBaseUrl();
  const queryString = buildQueryString(filters);
  const url = `${baseUrl}/api/v1/reports/${endpoint}${queryString}`;

  const headers: HeadersInit = {
    Accept: 'application/json',
  };
  if (token) {
    headers['Authorization'] = `Bearer ${token}`;
  }

  const response = await fetch(url, {
    method: 'GET',
    headers,
  });

  if (!response.ok) {
    let errorDetail = `HTTP ${response.status} ${response.statusText}`;
    try {
      const errJson = await response.json();
      errorDetail = formatApiErrorDetail(errJson, errorDetail);
    } catch {
      // not JSON
    }
    const err: any = new Error(errorDetail);
    err.status = response.status;
    throw err;
  }

  return response.json();
};

export const downloadReportCsv = async (
  endpoint: string,
  filters: Record<string, any> = {},
  fallbackFilename: string,
  token: string | null = null
): Promise<void> => {
  const baseUrl = getApiBaseUrl();
  // Strip pagination limit and offset for exports
  const exportParams = { ...filters };
  delete exportParams.limit;
  delete exportParams.offset;

  const queryString = buildQueryString(exportParams);
  const url = `${baseUrl}/api/v1/reports/${endpoint}/export${queryString}`;

  const headers: HeadersInit = {
    Accept: 'text/csv',
  };
  if (token) {
    headers['Authorization'] = `Bearer ${token}`;
  }

  const response = await fetch(url, {
    method: 'GET',
    headers,
  });

  if (!response.ok) {
    let errorDetail = `Export failed with status ${response.status}: ${response.statusText}`;
    try {
      const errJson = await response.json();
      errorDetail = formatApiErrorDetail(errJson, errorDetail);
    } catch {
      // non-JSON
    }
    const err: any = new Error(errorDetail);
    err.status = response.status;
    throw err;
  }

  // Extract server-provided filename from Content-Disposition header if available
  let filename = fallbackFilename;
  const disposition = response.headers.get('content-disposition');
  if (disposition) {
    const filenameMatch = disposition.match(/filename=["']?([^"';]+)["']?/i);
    if (filenameMatch && filenameMatch[1]) {
      filename = filenameMatch[1].trim();
    }
  }

  const blob = await response.blob();
  const blobUrl = window.URL.createObjectURL(blob);
  try {
    const anchor = document.createElement('a');
    anchor.href = blobUrl;
    anchor.download = filename;
    document.body.appendChild(anchor);
    anchor.click();
    document.body.removeChild(anchor);
  } finally {
    // Defer revocation so browser download manager has time to initiate stream ingestion
    setTimeout(() => {
      window.URL.revokeObjectURL(blobUrl);
    }, 1000);
  }
};
