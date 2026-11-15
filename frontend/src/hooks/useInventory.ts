import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query';
import { inventoryApi } from '../api/inventoryApi';
import {
  InventorySummaryQueryParams,
  BatchQueryParams,
  StockMovementQueryParams,
  StockTransferCreate,
  PhysicalStockCountQueryParams,
  PhysicalStockCountCreate,
  StockAdjustmentCreate,
} from '../types/inventory';

export const inventoryKeys = {
  all: ['inventory'] as const,
  summary: (params?: InventorySummaryQueryParams) =>
    [...inventoryKeys.all, 'summary', params] as const,
  warehouse: (id: string) =>
    [...inventoryKeys.all, 'warehouse', id] as const,
  slot: (id: string) =>
    [...inventoryKeys.all, 'slot', id] as const,
  batches: (params?: BatchQueryParams) =>
    [...inventoryKeys.all, 'batches', params] as const,
  batch: (id: string) =>
    [...inventoryKeys.all, 'batch', id] as const,
  movements: (params?: StockMovementQueryParams) =>
    [...inventoryKeys.all, 'movements', params] as const,
  counts: (params?: PhysicalStockCountQueryParams) =>
    [...inventoryKeys.all, 'counts', params] as const,
};

/**
 * Hook to retrieve organization-level and warehouse-level inventory summary.
 */
export const useInventorySummary = (params?: InventorySummaryQueryParams) => {
  return useQuery({
    queryKey: inventoryKeys.summary(params),
    queryFn: () => inventoryApi.getInventorySummary(params),
    staleTime: 30 * 1000,
  });
};

/**
 * Hook to rollup inventory across an entire warehouse: Chamber -> Floor -> Slot -> Batches.
 */
export const useWarehouseInventory = (warehouseId: string) => {
  return useQuery({
    queryKey: inventoryKeys.warehouse(warehouseId),
    queryFn: () => inventoryApi.getWarehouseInventory(warehouseId),
    enabled: !!warehouseId,
    staleTime: 30 * 1000,
  });
};

/**
 * Hook to retrieve slot-level inventory balance, unclamped capacity, and batches.
 */
export const useSlotInventory = (slotId: string) => {
  return useQuery({
    queryKey: inventoryKeys.slot(slotId),
    queryFn: () => inventoryApi.getSlotInventory(slotId),
    enabled: !!slotId,
    staleTime: 15 * 1000,
  });
};

/**
 * Hook to search and list produce batches with pagination and multi-attribute filters.
 */
export const useBatches = (params?: BatchQueryParams) => {
  return useQuery({
    queryKey: inventoryKeys.batches(params),
    queryFn: () => inventoryApi.getBatches(params),
    staleTime: 20 * 1000,
  });
};

/**
 * Hook to fetch detailed metadata and slot placement of a single produce batch.
 */
export const useBatch = (batchId: string) => {
  return useQuery({
    queryKey: inventoryKeys.batch(batchId),
    queryFn: () => inventoryApi.getBatchById(batchId),
    enabled: !!batchId,
    staleTime: 30 * 1000,
  });
};

/**
 * Hook to query immutable physical stock movements ledger with filters.
 */
export const useStockMovements = (params?: StockMovementQueryParams) => {
  return useQuery({
    queryKey: inventoryKeys.movements(params),
    queryFn: () => inventoryApi.getStockMovements(params),
    staleTime: 15 * 1000,
  });
};

/**
 * Hook to execute an inter-slot stock transfer within a warehouse.
 * On success, automatically invalidates all inventory queries to refresh balances and ledger.
 */
export const useStockTransfer = () => {
  const queryClient = useQueryClient();

  return useMutation({
    mutationFn: (payload: StockTransferCreate) => inventoryApi.transferStock(payload),
    onSuccess: () => {
      // Invalidate all inventory queries (summary, warehouse tree, slot details, batches, movements, counts)
      queryClient.invalidateQueries({ queryKey: inventoryKeys.all });
    },
  });
};

/**
 * Hook to list physical stock count audits with pagination and status filters.
 */
export const useStockCounts = (params?: PhysicalStockCountQueryParams) => {
  return useQuery({
    queryKey: inventoryKeys.counts(params),
    queryFn: () => inventoryApi.getStockCounts(params),
    staleTime: 15 * 1000,
  });
};

/**
 * Hook to record a new physical stock count audit line.
 */
export const useCreateStockCount = () => {
  const queryClient = useQueryClient();

  return useMutation({
    mutationFn: (payload: PhysicalStockCountCreate) => inventoryApi.createStockCount(payload),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: inventoryKeys.all });
    },
  });
};

/**
 * Hook to approve and post a physical stock count reconciliation into the inventory ledger (Manager/Owner only).
 */
export const usePostStockCount = () => {
  const queryClient = useQueryClient();

  return useMutation({
    mutationFn: (countId: string) => inventoryApi.postStockCount(countId),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: inventoryKeys.all });
    },
  });
};

/**
 * Hook to reject a physical stock count audit without altering inventory balances (Manager/Owner only).
 */
export const useRejectStockCount = () => {
  const queryClient = useQueryClient();

  return useMutation({
    mutationFn: (countId: string) => inventoryApi.rejectStockCount(countId),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: inventoryKeys.all });
    },
  });
};

/**
 * Hook to execute an authorized direct stock adjustment (Manager/Owner only).
 */
export const useStockAdjustment = () => {
  const queryClient = useQueryClient();

  return useMutation({
    mutationFn: (payload: StockAdjustmentCreate) => inventoryApi.adjustStock(payload),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: inventoryKeys.all });
    },
  });
};



