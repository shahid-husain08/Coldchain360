import { apiClient } from './client';
import {
  DashboardSummaryResponse,
  WarehouseOverviewResponse,
  CustomerDashboardResponse,
} from '../types/dashboard';

export const dashboardApi = {
  /**
   * Get high-level facility metrics, capacity accounting, today's throughput, and operational queues.
   * Restricted to OWNER, WAREHOUSE_MANAGER, and STAFF roles.
   */
  async getSummary(): Promise<DashboardSummaryResponse> {
    const res = await apiClient.get<DashboardSummaryResponse>('/dashboard/summary');
    return res.data;
  },

  /**
   * Retrieve comparative warehouse rollups with hierarchy counts, slot-first capacity accounting, and activity.
   * Restricted to OWNER, WAREHOUSE_MANAGER, and STAFF roles.
   */
  async getWarehouseOverview(): Promise<WarehouseOverviewResponse> {
    const res = await apiClient.get<WarehouseOverviewResponse>('/dashboard/warehouse-overview');
    return res.data;
  },

  /**
   * Retrieve customer-sandboxed physical inventory, active batches, booking counts, and activity.
   */
  async getCustomerSummary(customerId?: string): Promise<CustomerDashboardResponse> {
    const res = await apiClient.get<CustomerDashboardResponse>('/dashboard/customer-summary', {
      params: customerId ? { customer_id: customerId } : undefined,
    });
    return res.data;
  },
};

