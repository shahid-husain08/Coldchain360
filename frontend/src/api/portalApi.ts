/**
 * Customer Self-Service Portal API Client
 * Strictly aligned with FastAPI endpoints in ColdChain360 backend
 */

import { apiClient } from './client';
import {
  CustomerDashboardResponse,
  CustomerStockItem,
  BatchAgeingItem,
  BookingReportItem,
  InwardHistoryItem,
  OutwardHistoryItem,
  ReportEnvelope,
  InvoiceListResponse,
  InvoiceResponse,
  InvoiceLineResponse,
  InternalCreditAdjustmentRead,
  InternalCreditAdjustmentList,
  PaymentReceiptList,
  PaymentReceiptRead,
  PaymentAllocationRead,
  CustomerStatementResponse,
  CustomerReceivablesResponse,
  CustomerBillingProfileRead,
  CustomerContractList,
} from '../types/portal';
import {
  OutwardOrderCreate,
  OutwardOrderResponse,
  OutwardOrderListResponse,
  OutwardOrderQueryParams,
} from '../types/outward';

/**
 * Helper to download CSV stream from API with correct Content-Disposition filename
 */
async function downloadBlob(url: string, params: Record<string, any>, fallbackFilename: string): Promise<void> {
  const response = await apiClient.get(url, {
    params,
    responseType: 'blob',
    headers: {
      Accept: 'text/csv',
    },
  });

  let filename = fallbackFilename;
  const disposition = response.headers['content-disposition'];
  if (disposition) {
    const filenameMatch = disposition.match(/filename=["']?([^"';]+)["']?/i);
    if (filenameMatch && filenameMatch[1]) {
      filename = filenameMatch[1].trim();
    }
  }

  const blobUrl = window.URL.createObjectURL(new Blob([response.data], { type: 'text/csv;charset=utf-8;' }));
  const link = document.createElement('a');
  link.href = blobUrl;
  link.setAttribute('download', filename);
  document.body.appendChild(link);
  link.click();
  document.body.removeChild(link);
  window.URL.revokeObjectURL(blobUrl);
}

export const portalApi = {
  // ==========================================================================
  // Dashboard Overview
  // ==========================================================================

  getDashboardSummary: async (): Promise<CustomerDashboardResponse> => {
    const response = await apiClient.get<CustomerDashboardResponse>('/api/v1/dashboard/customer-summary');
    return response.data;
  },

  // ==========================================================================
  // Produce Stock
  // ==========================================================================

  getCustomerStock: async (params?: {
    commodity?: string;
    variety?: string;
    status?: string;
    warehouse_id?: string;
    limit?: number;
    offset?: number;
  }): Promise<ReportEnvelope<CustomerStockItem>> => {
    const response = await apiClient.get<ReportEnvelope<CustomerStockItem>>('/api/v1/reports/customer-stock', {
      params,
    });
    return response.data;
  },

  exportCustomerStockCsv: async (params?: Record<string, any>): Promise<void> => {
    await downloadBlob('/api/v1/reports/customer-stock/export', params || {}, 'customer_stock.csv');
  },

  getBatchAgeing: async (params?: {
    commodity?: string;
    variety?: string;
    status?: string;
    ageing_bracket?: string;
    warehouse_id?: string;
    limit?: number;
    offset?: number;
  }): Promise<ReportEnvelope<BatchAgeingItem>> => {
    const response = await apiClient.get<ReportEnvelope<BatchAgeingItem>>('/api/v1/reports/batch-ageing', {
      params,
    });
    return response.data;
  },

  exportBatchAgeingCsv: async (params?: Record<string, any>): Promise<void> => {
    await downloadBlob('/api/v1/reports/batch-ageing/export', params || {}, 'batch_ageing.csv');
  },

  // ==========================================================================
  // Bookings History
  // ==========================================================================

  getCustomerBookings: async (params?: {
    commodity?: string;
    status?: string;
    warehouse_id?: string;
    only_active_reservations?: boolean;
    limit?: number;
    offset?: number;
  }): Promise<ReportEnvelope<BookingReportItem>> => {
    const response = await apiClient.get<ReportEnvelope<BookingReportItem>>('/api/v1/reports/booking-history', {
      params,
    });
    return response.data;
  },

  exportCustomerBookingsCsv: async (params?: Record<string, any>): Promise<void> => {
    await downloadBlob('/api/v1/reports/booking-history/export', params || {}, 'booking_history.csv');
  },

  // ==========================================================================
  // Inward / Goods Receipts History
  // ==========================================================================

  getCustomerInward: async (params?: {
    warehouse_id?: string;
    status?: string;
    vehicle_number?: string;
    commodity?: string;
    from_date?: string;
    to_date?: string;
    limit?: number;
    offset?: number;
  }): Promise<ReportEnvelope<InwardHistoryItem>> => {
    const response = await apiClient.get<ReportEnvelope<InwardHistoryItem>>('/api/v1/reports/inward-history', {
      params,
    });
    return response.data;
  },

  exportCustomerInwardCsv: async (params?: Record<string, any>): Promise<void> => {
    await downloadBlob('/api/v1/reports/inward-history/export', params || {}, 'inward_history.csv');
  },

  // ==========================================================================
  // Outward Orders & Dispatch History
  // ==========================================================================

  getOutwardOrders: async (params?: OutwardOrderQueryParams): Promise<OutwardOrderListResponse> => {
    const response = await apiClient.get<OutwardOrderListResponse>('/api/v1/outward-orders', { params });
    return response.data;
  },

  getOutwardOrderDetail: async (orderId: string): Promise<OutwardOrderResponse> => {
    const response = await apiClient.get<OutwardOrderResponse>(`/api/v1/outward-orders/${orderId}`);
    return response.data;
  },

  createOutwardOrder: async (data: OutwardOrderCreate): Promise<OutwardOrderResponse> => {
    const response = await apiClient.post<OutwardOrderResponse>('/api/v1/outward-orders', data);
    return response.data;
  },

  getOutwardHistory: async (params?: {
    warehouse_id?: string;
    status?: string;
    order_id?: string;
    vehicle_number?: string;
    from_date?: string;
    to_date?: string;
    limit?: number;
    offset?: number;
  }): Promise<ReportEnvelope<OutwardHistoryItem>> => {
    const response = await apiClient.get<ReportEnvelope<OutwardHistoryItem>>('/api/v1/reports/outward-history', {
      params,
    });
    return response.data;
  },

  exportCustomerOutwardCsv: async (params?: Record<string, any>): Promise<void> => {
    await downloadBlob('/api/v1/reports/outward-history/export', params || {}, 'outward_history.csv');
  },

  // ==========================================================================
  // Invoices & Credit Notes
  // ==========================================================================

  getInvoices: async (params?: {
    invoice_type?: string;
    status?: string;
    fiscal_year?: string;
    from_date?: string;
    to_date?: string;
    skip?: number;
    limit?: number;
  }): Promise<InvoiceListResponse> => {
    const response = await apiClient.get<InvoiceListResponse>('/api/v1/invoices/', { params });
    return response.data;
  },

  getInvoiceDetail: async (invoiceId: string): Promise<InvoiceResponse> => {
    const response = await apiClient.get<InvoiceResponse>(`/api/v1/invoices/${invoiceId}`);
    return response.data;
  },

  getInvoiceLines: async (invoiceId: string): Promise<InvoiceLineResponse[]> => {
    const response = await apiClient.get<InvoiceLineResponse[]>(`/api/v1/invoices/${invoiceId}/lines`);
    return response.data;
  },

  getCreditNotes: async (params?: {
    status?: string;
    skip?: number;
    limit?: number;
  }): Promise<InvoiceListResponse> => {
    const response = await apiClient.get<InvoiceListResponse>('/api/v1/invoices/credit-notes', { params });
    return response.data;
  },

  getInternalAdjustments: async (params?: {
    status?: string;
    from_date?: string;
    to_date?: string;
    skip?: number;
    limit?: number;
  }): Promise<InternalCreditAdjustmentList> => {
    const response = await apiClient.get<InternalCreditAdjustmentList>('/api/v1/invoices/internal-adjustments', {
      params,
    });
    return response.data;
  },

  getInternalAdjustmentDetail: async (adjustmentId: string): Promise<InternalCreditAdjustmentRead> => {
    const response = await apiClient.get<InternalCreditAdjustmentRead>(
      `/api/v1/invoices/internal-adjustments/${adjustmentId}`
    );
    return response.data;
  },

  // ==========================================================================
  // Payments & Receipts
  // ==========================================================================

  getPayments: async (params?: {
    status?: string;
    from_date?: string;
    to_date?: string;
    skip?: number;
    limit?: number;
  }): Promise<PaymentReceiptList> => {
    const response = await apiClient.get<PaymentReceiptList>('/api/v1/payments/receipts', { params });
    return response.data;
  },

  getPaymentDetail: async (receiptId: string): Promise<PaymentReceiptRead> => {
    const response = await apiClient.get<PaymentReceiptRead>(`/api/v1/payments/receipts/${receiptId}`);
    return response.data;
  },

  getPaymentAllocations: async (receiptId: string): Promise<PaymentAllocationRead[]> => {
    const response = await apiClient.get<PaymentAllocationRead[]>(`/api/v1/payments/receipts/${receiptId}/allocations`);
    return response.data;
  },

  // ==========================================================================
  // Financial Statement & Receivables
  // ==========================================================================

  getStatement: async (params: {
    from_date: string;
    to_date: string;
  }): Promise<CustomerStatementResponse> => {
    const response = await apiClient.get<CustomerStatementResponse>('/api/v1/financial-reports/statement', {
      params,
    });
    return response.data;
  },

  exportStatementCsv: async (params: {
    from_date: string;
    to_date: string;
  }): Promise<void> => {
    await downloadBlob('/api/v1/financial-reports/statement/export', params, 'customer_statement.csv');
  },

  getReceivables: async (as_of_date?: string): Promise<CustomerReceivablesResponse> => {
    const response = await apiClient.get<CustomerReceivablesResponse>('/api/v1/financial-reports/receivables', {
      params: as_of_date ? { as_of_date } : undefined,
    });
    return response.data;
  },

  // ==========================================================================
  // Commercial Billing Profile & Contracts
  // ==========================================================================

  getBillingProfile: async (customerId: string): Promise<CustomerBillingProfileRead> => {
    const response = await apiClient.get<CustomerBillingProfileRead>(
      `/api/v1/customers/${customerId}/billing-profile`
    );
    return response.data;
  },

  getContracts: async (params?: {
    status?: string;
    limit?: number;
    offset?: number;
  }): Promise<CustomerContractList> => {
    const response = await apiClient.get<CustomerContractList>('/api/v1/contracts/', { params });
    return response.data;
  },
};

