/**
 * Customer Self-Service Portal Types
 * Strictly aligned with FastAPI schemas in:
 * - backend/app/schemas/dashboard.py
 * - backend/app/schemas/reports.py
 * - backend/app/schemas/billing.py
 * - backend/app/schemas/commercial.py
 * - backend/app/schemas/outward.py
 */

import { CapacityUnit, CustomerType } from '../services/reportingApi';

// ============================================================================
// Enums
// ============================================================================

export type BatchStatus = 'ACTIVE' | 'QUARANTINE' | 'DAMAGED' | 'DEPLETED';
export type GoodsReceiptStatus = 'DRAFT' | 'APPROVED' | 'CANCELLED';
export type BookingStatus = 'PENDING' | 'CONFIRMED' | 'PARTIALLY_RECEIVED' | 'COMPLETED' | 'CANCELLED' | 'EXPIRED';
export type OutwardOrderStatus = 'DRAFT' | 'CONFIRMED' | 'PARTIALLY_DISPATCHED' | 'COMPLETED' | 'CANCELLED';
export type DispatchStatus = 'DRAFT' | 'ALLOCATED' | 'PICKED' | 'DISPATCHED' | 'CANCELLED';
export type InvoiceType = 'TAX_INVOICE' | 'CREDIT_NOTE';
export type InvoiceStatus = 'ISSUED' | 'PARTIALLY_PAID' | 'PAID' | 'CANCELLED' | 'VOID';
export type PaymentMode =
  | 'CASH'
  | 'BANK_TRANSFER'
  | 'NEFT'
  | 'RTGS'
  | 'IMPS'
  | 'UPI'
  | 'CHEQUE'
  | 'OTHER';
export type PaymentReceiptStatus =
  | 'RECORDED'
  | 'PARTIALLY_ALLOCATED'
  | 'ALLOCATED'
  | 'CANCELLED'
  | 'ACTIVE';
export type InternalAdjustmentStatus =
  | 'PENDING_CA_RECONCILIATION'
  | 'RECONCILED'
  | 'WRITTEN_OFF'
  | 'REJECTED'
  | 'PENDING'
  | 'RESOLVED'
  | 'CANCELLED';

// ============================================================================
// Customer Dashboard
// ============================================================================

export interface UnitQuantityBreakdown {
  unit: CapacityUnit;
  quantity: string | number;
  batch_count?: number;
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
  customer_type: CustomerType;
  as_of: string;
  physical_stock: UnitQuantityBreakdown[];
  active_batches_count: number;
  booking_counts: CustomerBookingCounts;
  recent_activity: CustomerRecentActivityItem[];
}

// ============================================================================
// Customer Stock & Reports
// ============================================================================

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

export interface BatchAgeingItem {
  batch_id: string;
  batch_number: string;
  commodity: string;
  variety: string;
  grade?: string | null;
  warehouse_name: string;
  customer_id: string;
  customer_name: string;
  customer_code: string;
  current_quantity: string | number;
  unit: CapacityUnit;
  received_date: string;
  days_in_storage: number;
  ageing_bracket: string;
  status: BatchStatus;
}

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
  gate_pass_status?: string | null;
  departed_at?: string | null;
  gross_dispatched_quantity: string | number;
  returned_quantity: string | number;
  net_dispatched_quantity: string | number;
  returns_count: number;
}

export interface ReportEnvelope<T> {
  items: T[];
  total: number;
  limit: number;
  offset: number;
}

// ============================================================================
// Invoices & Billing
// ============================================================================

export interface InvoiceSummaryResponse {
  id: string;
  organization_id: string;
  billing_run_id?: string | null;
  customer_id: string;
  original_invoice_id?: string | null;
  invoice_number: string;
  invoice_type: InvoiceType;
  status: InvoiceStatus;
  invoice_date: string;
  due_date: string;
  currency: string;
  subtotal: string | number;
  cgst_amount: string | number;
  sgst_amount: string | number;
  igst_amount: string | number;
  total_tax_amount: string | number;
  total_amount: string | number;
  paid_amount: string | number;
  balance_due: string | number;
  customer_legal_name: string;
  customer_trade_name?: string | null;
  customer_gstin?: string | null;
  customer_state_code: string;
  place_of_supply_state_code: string;
  is_inter_state: boolean;
  issued_at: string;
}

export interface InvoiceLineResponse {
  id: string;
  organization_id: string;
  invoice_id: string;
  charge_line_id?: string | null;
  line_number: number;
  charge_type: string;
  sac_code: string;
  description: string;
  commodity?: string | null;
  batch_number?: string | null;
  quantity: string | number;
  unit: string;
  days_billed: number;
  unit_rate: string | number;
  rate_basis: string;
  subtotal: string | number;
  tax_category: string;
  tax_rate?: string | number | null;
  cgst_rate: string | number;
  cgst_amount: string | number;
  sgst_rate: string | number;
  sgst_amount: string | number;
  igst_rate: string | number;
  igst_amount: string | number;
  tax_amount: string | number;
  total_amount: string | number;
}

export interface InvoiceResponse extends InvoiceSummaryResponse {
  period_start: string;
  period_end: string;
  customer_pan?: string | null;
  customer_billing_address: string;
  org_legal_name: string;
  org_trade_name?: string | null;
  org_gstin: string;
  org_pan?: string | null;
  org_state_code?: string;
  org_billing_address?: string;
  notes?: string | null;
  created_at?: string;
  updated_at?: string;
  lines: InvoiceLineResponse[];
}

export interface InvoiceListResponse {
  items: InvoiceSummaryResponse[];
  total: number;
}

export interface InternalCreditAdjustmentRead {
  id: string;
  organization_id: string;
  customer_id: string;
  billing_run_id?: string;
  adjustment_number?: string;
  amount: string | number;
  currency: string;
  reason?: string | null;
  notes?: string | null;
  status: InternalAdjustmentStatus;
  created_at: string;
  reconciled_at?: string | null;
  resolution_notes?: string | null;
}

export interface InternalCreditAdjustmentList {
  items: InternalCreditAdjustmentRead[];
  total: number;
}

// ============================================================================
// Payments & Receipts
// ============================================================================

export interface PaymentReceiptRead {
  id: string;
  organization_id: string;
  customer_id: string;
  receipt_number: string;
  payment_date: string;
  payment_mode: PaymentMode;
  reference_number?: string | null;
  bank_name?: string | null;
  amount: string | number;
  unallocated_amount: string | number;
  currency: string;
  status: PaymentReceiptStatus;
  notes?: string | null;
  ledger_entry_id?: string | null;
  recorded_by_user_id?: string | null;
  cancelled_by_user_id?: string | null;
  cancelled_at?: string | null;
  cancellation_reason?: string | null;
  created_at: string;
}

export interface PaymentReceiptList {
  items: PaymentReceiptRead[];
  total: number;
}

export interface PaymentAllocationRead {
  id: string;
  organization_id: string;
  payment_receipt_id: string;
  invoice_id: string;
  allocated_amount: string | number;
  allocated_at: string;
  allocated_by_user_id?: string | null;
  notes?: string | null;
  invoice_number?: string | null;
}

// ============================================================================
// Statements & Receivables
// ============================================================================

export interface CustomerStatementItem {
  id: string;
  entry_date: string;
  entry_type: string;
  reference_type: string;
  reference_id?: string | null;
  reference_number?: string | null;
  description: string;
  debit_amount: string | number;
  credit_amount: string | number;
  running_balance: string | number;
  created_at: string;
}

export interface CustomerStatementResponse {
  customer_id: string;
  customer_name: string;
  from_date: string;
  to_date: string;
  opening_balance: string | number;
  total_debits: string | number;
  total_credits: string | number;
  closing_balance: string | number;
  currency: string;
  transactions: CustomerStatementItem[];
}

export interface ReceivableAgingItem {
  invoice_id: string;
  invoice_number: string;
  invoice_date: string;
  due_date: string;
  total_amount: string | number;
  paid_amount: string | number;
  balance_due: string | number;
  days_overdue?: number;
  days_past_due?: number;
  aging_bucket: string;
}

export interface CustomerReceivablesResponse {
  customer_id: string;
  customer_name: string;
  as_of_date: string;
  total_outstanding: string | number;
  total_unallocated_payments: string | number;
  net_receivable: string | number;
  bucket_current: string | number;
  bucket_1_30: string | number;
  bucket_31_60: string | number;
  bucket_61_90: string | number;
  bucket_90_plus: string | number;
  currency: string;
  invoices: ReceivableAgingItem[];
}

// ============================================================================
// Commercial Profile & Contract
// ============================================================================

export interface CustomerBillingProfileRead {
  customer_id: string;
  legal_name?: string | null;
  trade_name?: string | null;
  billing_address?: string | null;
  state_code?: string | null;
  gstin?: string | null;
  pan?: string | null;
  credit_days: number;
  is_tax_exempt: boolean;
}

export interface CustomerContractRead {
  id: string;
  organization_id: string;
  contract_number: string;
  customer_id: string;
  customer_name?: string | null;
  customer_code?: string | null;
  warehouse_id?: string | null;
  warehouse_name?: string | null;
  tariff_plan_id: string;
  tariff_plan_name?: string | null;
  status: string;
  start_date: string;
  end_date?: string | null;
  created_at: string;
}

export interface CustomerContractList {
  items: CustomerContractRead[];
  total: number;
  limit: number;
  offset: number;
}

