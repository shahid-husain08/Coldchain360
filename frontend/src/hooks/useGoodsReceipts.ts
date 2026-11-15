import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query';
import { goodsReceiptApi } from '../api/goodsReceiptApi';
import {
  GoodsReceiptCreate,
  GoodsReceiptUpdate,
  GoodsReceiptQueryParams,
  GoodsReceiptResponse,
} from '../types/goodsReceipt';
import { bookingKeys } from './useBookings';
import { warehouseKeys } from './useWarehouses';

export const goodsReceiptKeys = {
  all: ['goods-receipts'] as const,
  lists: () => [...goodsReceiptKeys.all, 'list'] as const,
  list: (params?: GoodsReceiptQueryParams) => [...goodsReceiptKeys.lists(), params] as const,
  details: () => [...goodsReceiptKeys.all, 'detail'] as const,
  detail: (id: string) => [...goodsReceiptKeys.details(), id] as const,
};

export const useGoodsReceipts = (params?: GoodsReceiptQueryParams) => {
  return useQuery({
    queryKey: goodsReceiptKeys.list(params),
    queryFn: () => goodsReceiptApi.getGoodsReceipts(params),
  });
};

export const useGoodsReceipt = (id: string) => {
  return useQuery({
    queryKey: goodsReceiptKeys.detail(id),
    queryFn: () => goodsReceiptApi.getGoodsReceipt(id),
    enabled: !!id,
  });
};

export const useCreateGoodsReceipt = () => {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (data: GoodsReceiptCreate) => goodsReceiptApi.createGoodsReceipt(data),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: goodsReceiptKeys.lists() });
    },
  });
};

export const useUpdateGoodsReceipt = () => {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: ({ id, data }: { id: string; data: GoodsReceiptUpdate }) =>
      goodsReceiptApi.updateGoodsReceipt(id, data),
    onSuccess: (data: GoodsReceiptResponse) => {
      queryClient.invalidateQueries({ queryKey: goodsReceiptKeys.lists() });
      queryClient.invalidateQueries({ queryKey: goodsReceiptKeys.detail(data.id) });
    },
  });
};

export const useApproveGoodsReceipt = () => {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (id: string) => goodsReceiptApi.approveGoodsReceipt(id),
    onSuccess: (data: GoodsReceiptResponse) => {
      // 1. Invalidate GRN lists & detail
      queryClient.invalidateQueries({ queryKey: goodsReceiptKeys.lists() });
      queryClient.invalidateQueries({ queryKey: goodsReceiptKeys.detail(data.id) });

      // 2. Invalidate linked booking if applicable
      if (data.booking_id) {
        queryClient.invalidateQueries({ queryKey: bookingKeys.lists() });
        queryClient.invalidateQueries({ queryKey: bookingKeys.detail(data.booking_id) });
      }

      // 3. Invalidate destination warehouse tree & capacity rollups
      if (data.warehouse_id) {
        queryClient.invalidateQueries({ queryKey: warehouseKeys.tree(data.warehouse_id) });
      } else {
        queryClient.invalidateQueries({ queryKey: warehouseKeys.trees() });
      }

      // 4. Invalidate all physical inventory queries (batches, slot balances, ledger rollups)
      queryClient.invalidateQueries({ queryKey: ['inventory'] });
    },
  });
};

export const useRejectGoodsReceipt = () => {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (id: string) => goodsReceiptApi.rejectGoodsReceipt(id),
    onSuccess: (data: GoodsReceiptResponse) => {
      queryClient.invalidateQueries({ queryKey: goodsReceiptKeys.lists() });
      queryClient.invalidateQueries({ queryKey: goodsReceiptKeys.detail(data.id) });
    },
  });
};

export const useCancelGoodsReceipt = () => {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (id: string) => goodsReceiptApi.cancelGoodsReceipt(id),
    onSuccess: (data: GoodsReceiptResponse) => {
      queryClient.invalidateQueries({ queryKey: goodsReceiptKeys.lists() });
      queryClient.invalidateQueries({ queryKey: goodsReceiptKeys.detail(data.id) });
    },
  });
};

