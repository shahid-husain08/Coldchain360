import { apiClient } from './client';
import {
  InventorySummaryResponse,
  InventorySummaryQueryParams,
  WarehouseInventorySummaryResponse,
  SlotInventoryResponse,
  BatchListResponse,
  BatchResponse,
  BatchQueryParams,
  StockMovementListResponse,
  StockMovementQueryParams,
  StockTransferCreate,
  StockTransferResponse,
  PhysicalStockCountQueryParams,
  PhysicalStockCountListResponse,
  PhysicalStockCountCreate,
  PhysicalStockCountResponse,
  StockAdjustmentCreate,
  StockAdjustmentResponse,
} from '../types/inventory';

export const inventoryApi = {
  /**
   * Retrieve organization-level and warehouse-level inventory aggregations with capacity accounting.
   */
  async getInventorySummary(params?: InventorySummaryQueryParams): Promise<InventorySummaryResponse> {
    const res = await apiClient.get<InventorySummaryResponse>('/inventory/summary', { params });
    return res.data;
  },

  /**
   * Rollup inventory across an entire warehouse: Chamber -> Floor -> Slot -> Batch.
   */
  async getWarehouseInventory(warehouseId: string): Promise<WarehouseInventorySummaryResponse> {
    const res = await apiClient.get<WarehouseInventorySummaryResponse>(`/inventory/warehouses/${warehouseId}`);
    return res.data;
  },

  /**
   * Retrieve fine-grained inventory balance, unclamped capacity accounting, and batches inside a slot.
   */
  async getSlotInventory(slotId: string): Promise<SlotInventoryResponse> {
    const res = await apiClient.get<SlotInventoryResponse>(`/inventory/slots/${slotId}`);
    return res.data;
  },

  /**
   * Search produce batches with multi-attribute filtering (customer, commodity, status, warehouse).
   */
  async getBatches(params?: BatchQueryParams): Promise<BatchListResponse> {
    const res = await apiClient.get<BatchListResponse>('/inventory/batches', { params });
    return res.data;
  },

  /**
   * Retrieve single produce batch metadata and physical slot distribution.
   */
  async getBatchById(batchId: string): Promise<BatchResponse> {
    const res = await apiClient.get<BatchResponse>(`/inventory/batches/${batchId}`);
    return res.data;
  },

  /**
   * Query immutable audit log of all physical inventory movements (INWARD, TRANSFER, ADJUSTMENT, OUTWARD).
   */
  async getStockMovements(params?: StockMovementQueryParams): Promise<StockMovementListResponse> {
    const res = await apiClient.get<StockMovementListResponse>('/inventory/movements', { params });
    return res.data;
  },

  /**
   * Execute an inter-slot physical stock transfer within the same warehouse.
   */
  async transferStock(payload: StockTransferCreate): Promise<StockTransferResponse> {
    const res = await apiClient.post<StockTransferResponse>('/inventory/transfers', payload);
    return res.data;
  },

  /**
   * List physical stock count audits with pagination and filters.
   */
  async getStockCounts(params?: PhysicalStockCountQueryParams): Promise<PhysicalStockCountListResponse> {
    const res = await apiClient.get<PhysicalStockCountListResponse>('/inventory/stock-counts', { params });
    return res.data;
  },

  /**
   * Record a new physical stock count audit line.
   */
  async createStockCount(payload: PhysicalStockCountCreate): Promise<PhysicalStockCountResponse> {
    const res = await apiClient.post<PhysicalStockCountResponse>('/inventory/stock-counts', payload);
    return res.data;
  },

  /**
   * Approve and post physical stock count reconciliation to inventory ledger (Manager/Owner only).
   */
  async postStockCount(countId: string): Promise<PhysicalStockCountResponse> {
    const res = await apiClient.post<PhysicalStockCountResponse>(`/inventory/stock-counts/${countId}/post`);
    return res.data;
  },

  /**
   * Reject a physical stock count audit without altering inventory balances (Manager/Owner only).
   */
  async rejectStockCount(countId: string): Promise<PhysicalStockCountResponse> {
    const res = await apiClient.post<PhysicalStockCountResponse>(`/inventory/stock-counts/${countId}/reject`);
    return res.data;
  },

  /**
   * Execute an authorized direct positive or negative stock adjustment (Manager/Owner only).
   */
  async adjustStock(payload: StockAdjustmentCreate): Promise<StockAdjustmentResponse> {
    const res = await apiClient.post<StockAdjustmentResponse>('/inventory/adjustments', payload);
    return res.data;
  },
};

