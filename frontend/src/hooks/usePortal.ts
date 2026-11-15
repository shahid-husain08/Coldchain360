/**
 * TanStack Query hooks for Customer Self-Service Portal
 * Scoped query keys and precise cache invalidation
 */

import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query';
import { portalApi } from '../api/portalApi';
import { OutwardOrderCreate } from '../types/outward';

// ============================================================================
// Query Keys
// ============================================================================

export const portalKeys = {
  all: ['portal'] as const,
  dashboard: () => [...portalKeys.all, 'dashboard'] as const,
  stock: (params?: Record<string, any>) => [...portalKeys.all, 'stock', params] as const,
  batchAgeing: (params?: Record<string, any>) => [...portalKeys.all, 'batch-ageing', params] as const,
  bookings: (params?: Record<string, any>) => [...portalKeys.all, 'bookings', params] as const,
  inward: (params?: Record<string, any>) => [...portalKeys.all, 'inward', params] as const,
  orders: (params?: Record<string, any>) => [...portalKeys.all, 'orders', params] as const,
  orderDetail: (id: string) => [...portalKeys.all, 'orders', 'detail', id] as const,
  outwardHistory: (params?: Record<string, any>) => [...portalKeys.all, 'outward-history', params] as const,
  invoices: (params?: Record<string, any>) => [...portalKeys.all, 'invoices', params] as const,
  invoiceDetail: (id: string) => [...portalKeys.all, 'invoices', 'detail', id] as const,
  invoiceLines: (id: string) => [...portalKeys.all, 'invoices', 'lines', id] as const,
  creditNotes: (params?: Record<string, any>) => [...portalKeys.all, 'credit-notes', params] as const,
  adjustments: (params?: Record<string, any>) => [...portalKeys.all, 'adjustments', params] as const,
  payments: (params?: Record<string, any>) => [...portalKeys.all, 'payments', params] as const,
  paymentDetail: (id: string) => [...portalKeys.all, 'payments', 'detail', id] as const,
  paymentAllocations: (id: string) => [...portalKeys.all, 'payments', 'allocations', id] as const,
  statement: (params: { from_date: string; to_date: string }) => [...portalKeys.all, 'statement', params] as const,
  receivables: (as_of_date?: string) => [...portalKeys.all, 'receivables', as_of_date] as const,
  profile: (customerId: string) => [...portalKeys.all, 'profile', customerId] as const,
  contracts: (params?: Record<string, any>) => [...portalKeys.all, 'contracts', params] as const,
};

// ============================================================================
// Hooks
// ============================================================================

export const useCustomerDashboard = () => {
  return useQuery({
    queryKey: portalKeys.dashboard(),
    queryFn: () => portalApi.getDashboardSummary(),
    staleTime: 30000,
  });
};

export const useCustomerStock = (params?: {
  commodity?: string;
  variety?: string;
  status?: string;
  warehouse_id?: string;
  limit?: number;
  offset?: number;
}) => {
  return useQuery({
    queryKey: portalKeys.stock(params),
    queryFn: () => portalApi.getCustomerStock(params),
    staleTime: 30000,
  });
};

export const useCustomerBatchAgeing = (params?: {
  commodity?: string;
  variety?: string;
  status?: string;
  ageing_bracket?: string;
  warehouse_id?: string;
  limit?: number;
  offset?: number;
}) => {
  return useQuery({
    queryKey: portalKeys.batchAgeing(params),
    queryFn: () => portalApi.getBatchAgeing(params),
    staleTime: 30000,
  });
};

export const useCustomerBookings = (params?: {
  commodity?: string;
  status?: string;
  warehouse_id?: string;
  only_active_reservations?: boolean;
  limit?: number;
  offset?: number;
}) => {
  return useQuery({
    queryKey: portalKeys.bookings(params),
    queryFn: () => portalApi.getCustomerBookings(params),
    staleTime: 30000,
  });
};

export const useCustomerInward = (params?: {
  warehouse_id?: string;
  status?: string;
  vehicle_number?: string;
  commodity?: string;
  from_date?: string;
  to_date?: string;
  limit?: number;
  offset?: number;
}) => {
  return useQuery({
    queryKey: portalKeys.inward(params),
    queryFn: () => portalApi.getCustomerInward(params),
    placeholderData: (previousData) => previousData,
    staleTime: 30000,
  });
};

export const useCustomerOutwardOrders = (params?: Record<string, any>) => {
  return useQuery({
    queryKey: portalKeys.orders(params),
    queryFn: () => portalApi.getOutwardOrders(params),
    placeholderData: (previousData) => previousData,
    staleTime: 30000,
  });
};

export const useCustomerOutwardOrderDetail = (orderId: string | undefined) => {
  return useQuery({
    queryKey: portalKeys.orderDetail(orderId || ''),
    queryFn: () => portalApi.getOutwardOrderDetail(orderId!),
    enabled: !!orderId,
    staleTime: 30000,
  });
};

export const useCreateCustomerOutwardOrder = () => {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (data: OutwardOrderCreate) => portalApi.createOutwardOrder(data),
    onSuccess: () => {
      // Invalidate outward orders list and dashboard metrics
      queryClient.invalidateQueries({ queryKey: portalKeys.all });
    },
  });
};

export const useCustomerOutwardHistory = (params?: Record<string, any>) => {
  return useQuery({
    queryKey: portalKeys.outwardHistory(params),
    queryFn: () => portalApi.getOutwardHistory(params),
    placeholderData: (previousData) => previousData,
    staleTime: 30000,
  });
};

export const useCustomerInvoices = (params?: {
  invoice_type?: string;
  status?: string;
  fiscal_year?: string;
  from_date?: string;
  to_date?: string;
  skip?: number;
  limit?: number;
}) => {
  return useQuery({
    queryKey: portalKeys.invoices(params),
    queryFn: () => portalApi.getInvoices(params),
    staleTime: 30000,
    placeholderData: (previousData) => previousData,
  });
};

export const useCustomerInvoiceDetail = (invoiceId: string | undefined) => {
  return useQuery({
    queryKey: portalKeys.invoiceDetail(invoiceId || ''),
    queryFn: () => portalApi.getInvoiceDetail(invoiceId!),
    enabled: !!invoiceId,
    staleTime: 60000,
  });
};

export const useCustomerInvoiceLines = (invoiceId: string | undefined) => {
  return useQuery({
    queryKey: portalKeys.invoiceLines(invoiceId || ''),
    queryFn: () => portalApi.getInvoiceLines(invoiceId!),
    enabled: !!invoiceId,
    staleTime: 60000,
  });
};

export const useCustomerCreditNotes = (params?: {
  status?: string;
  skip?: number;
  limit?: number;
}) => {
  return useQuery({
    queryKey: portalKeys.creditNotes(params),
    queryFn: () => portalApi.getCreditNotes(params),
    staleTime: 30000,
    placeholderData: (previousData) => previousData,
  });
};

export const useCustomerAdjustments = (params?: {
  status?: string;
  from_date?: string;
  to_date?: string;
  skip?: number;
  limit?: number;
}) => {
  return useQuery({
    queryKey: portalKeys.adjustments(params),
    queryFn: () => portalApi.getInternalAdjustments(params),
    staleTime: 30000,
    placeholderData: (previousData) => previousData,
  });
};

export const useCustomerInternalAdjustmentDetail = (adjustmentId: string | undefined) => {
  return useQuery({
    queryKey: [...portalKeys.all, 'adjustments', 'detail', adjustmentId || ''],
    queryFn: () => portalApi.getInternalAdjustmentDetail(adjustmentId!),
    enabled: !!adjustmentId,
    staleTime: 60000,
  });
};

export const useCustomerPayments = (params?: {
  status?: string;
  from_date?: string;
  to_date?: string;
  skip?: number;
  limit?: number;
}) => {
  return useQuery({
    queryKey: portalKeys.payments(params),
    queryFn: () => portalApi.getPayments(params),
    placeholderData: (previousData) => previousData,
    staleTime: 30000,
  });
};

export const useCustomerPaymentDetail = (receiptId: string | undefined) => {
  return useQuery({
    queryKey: portalKeys.paymentDetail(receiptId || ''),
    queryFn: () => portalApi.getPaymentDetail(receiptId!),
    enabled: !!receiptId,
    staleTime: 60000,
  });
};

export const useCustomerPaymentAllocations = (receiptId: string | undefined) => {
  return useQuery({
    queryKey: portalKeys.paymentAllocations(receiptId || ''),
    queryFn: () => portalApi.getPaymentAllocations(receiptId!),
    enabled: !!receiptId,
    staleTime: 60000,
  });
};

export const useCustomerStatement = (params: { from_date: string; to_date: string }) => {
  return useQuery({
    queryKey: portalKeys.statement(params),
    queryFn: () => portalApi.getStatement(params),
    enabled: !!params.from_date && !!params.to_date,
    staleTime: 30000,
  });
};

export const useCustomerReceivables = (as_of_date?: string) => {
  return useQuery({
    queryKey: portalKeys.receivables(as_of_date),
    queryFn: () => portalApi.getReceivables(as_of_date),
    staleTime: 30000,
  });
};

export const useCustomerBillingProfile = (customerId: string | null | undefined) => {
  return useQuery({
    queryKey: portalKeys.profile(customerId || ''),
    queryFn: () => portalApi.getBillingProfile(customerId!),
    enabled: !!customerId,
    staleTime: 60000,
  });
};

export const useCustomerContracts = (params?: {
  status?: string;
  limit?: number;
  offset?: number;
}) => {
  return useQuery({
    queryKey: portalKeys.contracts(params),
    queryFn: () => portalApi.getContracts(params),
    staleTime: 60000,
  });
};

