import { useQuery } from '@tanstack/react-query';
import { dashboardApi } from '../api/dashboardApi';

export const dashboardKeys = {
  all: ['dashboard'] as const,
  summary: () => [...dashboardKeys.all, 'summary'] as const,
  warehouseOverview: () => [...dashboardKeys.all, 'warehouse-overview'] as const,
  customerSummary: (customerId?: string) => [...dashboardKeys.all, 'customer-summary', customerId] as const,
};

/**
 * Hook to retrieve facility-wide operational summary, slot statuses,
 * unit-segregated capacity, today's throughput, and operational queues.
 */
export const useDashboardSummary = () => {
  return useQuery({
    queryKey: dashboardKeys.summary(),
    queryFn: () => dashboardApi.getSummary(),
    staleTime: 15 * 1000,
    refetchInterval: 30 * 1000,
  });
};

/**
 * Hook to retrieve comparative warehouse-level rollups with hierarchy counts,
 * slot-first capacity accounting, and activity.
 */
export const useWarehouseOverview = () => {
  return useQuery({
    queryKey: dashboardKeys.warehouseOverview(),
    queryFn: () => dashboardApi.getWarehouseOverview(),
    staleTime: 30 * 1000,
    refetchInterval: 60 * 1000,
  });
};

/**
 * Hook to retrieve customer-sandboxed dashboard metrics.
 */
export const useCustomerSummary = (customerId?: string) => {
  return useQuery({
    queryKey: dashboardKeys.customerSummary(customerId),
    queryFn: () => dashboardApi.getCustomerSummary(customerId),
    staleTime: 30 * 1000,
  });
};

