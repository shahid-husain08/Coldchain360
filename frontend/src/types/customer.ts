/**
 * Customer Master Data & Commercial Profile Types
 * Strictly aligned with FastAPI schemas in backend/app/schemas/customer.py & commercial.py
 */

export type CustomerType = 'FARMER' | 'TRADER' | 'BUSINESS' | 'OTHER';

export interface Customer {
  id: string;
  organization_id: string;
  code: string;
  name: string;
  customer_type: CustomerType;
  phone: string;
  alternate_phone?: string | null;
  email?: string | null;
  address?: string | null;
  village?: string | null;
  taluka?: string | null;
  district?: string | null;
  state?: string | null;
  pincode?: string | null;
  tax_id?: string | null;
  notes?: string | null;
  is_active: boolean;
  created_at: string;
  updated_at: string;
}

export interface CustomerCreate {
  name: string;
  customer_type: CustomerType;
  phone: string;
  alternate_phone?: string | null;
  email?: string | null;
  address?: string | null;
  village?: string | null;
  taluka?: string | null;
  district?: string | null;
  state?: string | null;
  pincode?: string | null;
  tax_id?: string | null;
  notes?: string | null;
  code?: string | null;
}

export interface CustomerUpdate {
  name?: string;
  customer_type?: CustomerType;
  phone?: string;
  alternate_phone?: string | null;
  email?: string | null;
  address?: string | null;
  village?: string | null;
  taluka?: string | null;
  district?: string | null;
  state?: string | null;
  pincode?: string | null;
  tax_id?: string | null;
  notes?: string | null;
  code?: string | null;
  is_active?: boolean;
}

export interface CustomerListResponse {
  items: Customer[];
  total: number;
  limit: number;
  offset: number;
}

export interface CustomerBillingProfile {
  id: string;
  customer_id: string;
  name: string;
  code: string;
  customer_type: string;
  legal_name?: string | null;
  trade_name?: string | null;
  gstin?: string | null;
  pan?: string | null;
  state_code?: string | null;
  billing_address?: string | null;
  billing_contact_name?: string | null;
  billing_contact_phone?: string | null;
  billing_contact_email?: string | null;
  credit_period_days: number;
  updated_at: string;
}

export interface CustomerBillingProfileUpdate {
  legal_name?: string | null;
  trade_name?: string | null;
  gstin?: string | null;
  pan?: string | null;
  state_code?: string | null;
  billing_address?: string | null;
  billing_contact_name?: string | null;
  billing_contact_phone?: string | null;
  billing_contact_email?: string | null;
  credit_period_days?: number | null;
}

