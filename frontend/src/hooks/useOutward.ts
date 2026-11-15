import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query';
import { outwardApi } from '../api/outwardApi';
import {
  OutwardOrderCreate,
  OutwardOrderQueryParams,
  OutwardOrderResponse,
  OutwardDispatchCreate,
  OutwardDispatchQueryParams,
  OutwardDispatchResponse,
  ConfirmPickRequest,
  DispatchLogisticsUpdate,
  DispatchReturnCreate,
  GatePassQueryParams,
  GatePassResponse,
  GatePassExitRequest,
  GatePassCancelRequest,
} from '../types/outward';
import { warehouseKeys } from './useWarehouses';

export const outwardKeys = {
  // Outward Orders
  allOrders: ['outward-orders'] as const,
  orderLists: () => [...outwardKeys.allOrders, 'list'] as const,
  orderList: (params?: OutwardOrderQueryParams) => [...outwardKeys.orderLists(), params] as const,
  orderDetails: () => [...outwardKeys.allOrders, 'detail'] as const,
  orderDetail: (id: string) => [...outwardKeys.orderDetails(), id] as const,

  // Outward Dispatches
  allDispatches: ['dispatches'] as const,
  dispatchLists: () => [...outwardKeys.allDispatches, 'list'] as const,
  dispatchList: (params?: OutwardDispatchQueryParams) => [...outwardKeys.dispatchLists(), params] as const,
  dispatchDetails: () => [...outwardKeys.allDispatches, 'detail'] as const,
  dispatchDetail: (id: string) => [...outwardKeys.dispatchDetails(), id] as const,
  pickSheet: (id: string) => [...outwardKeys.allDispatches, 'pick-sheet', id] as const,

  // Gate Passes
  allGatePasses: ['gate-passes'] as const,
  gatePassLists: () => [...outwardKeys.allGatePasses, 'list'] as const,
  gatePassList: (params?: GatePassQueryParams) => [...outwardKeys.gatePassLists(), params] as const,
  gatePassDetails: () => [...outwardKeys.allGatePasses, 'detail'] as const,
  gatePassDetail: (id: string) => [...outwardKeys.gatePassDetails(), id] as const,
};

// ============================================================================
// Outward Order Queries & Mutations
// ============================================================================

export const useOutwardOrders = (params?: OutwardOrderQueryParams) => {
  return useQuery({
    queryKey: outwardKeys.orderList(params),
    queryFn: () => outwardApi.getOutwardOrders(params),
  });
};

export const useOutwardOrder = (id: string) => {
  return useQuery({
    queryKey: outwardKeys.orderDetail(id),
    queryFn: () => outwardApi.getOutwardOrder(id),
    enabled: !!id,
  });
};

export const useCreateOutwardOrder = () => {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (data: OutwardOrderCreate) => outwardApi.createOutwardOrder(data),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: outwardKeys.orderLists() });
    },
  });
};

export const useConfirmOutwardOrder = () => {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (id: string) => outwardApi.confirmOutwardOrder(id),
    onSuccess: (data: OutwardOrderResponse) => {
      queryClient.invalidateQueries({ queryKey: outwardKeys.orderLists() });
      queryClient.invalidateQueries({ queryKey: outwardKeys.orderDetail(data.id) });
    },
  });
};

export const useCancelOutwardOrder = () => {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (id: string) => outwardApi.cancelOutwardOrder(id),
    onSuccess: (data: OutwardOrderResponse) => {
      queryClient.invalidateQueries({ queryKey: outwardKeys.orderLists() });
      queryClient.invalidateQueries({ queryKey: outwardKeys.orderDetail(data.id) });
    },
  });
};

// ============================================================================
// Outward Dispatch Queries & Mutations
// ============================================================================

export const useOutwardDispatches = (params?: OutwardDispatchQueryParams) => {
  return useQuery({
    queryKey: outwardKeys.dispatchList(params),
    queryFn: () => outwardApi.getOutwardDispatches(params),
  });
};

export const useOutwardDispatch = (id: string) => {
  return useQuery({
    queryKey: outwardKeys.dispatchDetail(id),
    queryFn: () => outwardApi.getOutwardDispatch(id),
    enabled: !!id,
  });
};

export const useDispatchPickSheet = (id: string, enabled = false) => {
  return useQuery({
    queryKey: outwardKeys.pickSheet(id),
    queryFn: () => outwardApi.getDispatchPickSheet(id),
    enabled: !!id && enabled,
  });
};

export const useCreateOutwardDispatch = () => {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (data: OutwardDispatchCreate) => outwardApi.createOutwardDispatch(data),
    onSuccess: (data: OutwardDispatchResponse) => {
      queryClient.invalidateQueries({ queryKey: outwardKeys.dispatchLists() });
      queryClient.invalidateQueries({ queryKey: outwardKeys.orderDetail(data.order_id) });
      queryClient.invalidateQueries({ queryKey: ['inventory'] });
    },
  });
};

export const useConfirmDispatchPick = () => {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: ({ id, data }: { id: string; data: ConfirmPickRequest }) =>
      outwardApi.confirmDispatchPick(id, data),
    onSuccess: (data: OutwardDispatchResponse) => {
      queryClient.invalidateQueries({ queryKey: outwardKeys.dispatchLists() });
      queryClient.invalidateQueries({ queryKey: outwardKeys.dispatchDetail(data.id) });
      queryClient.invalidateQueries({ queryKey: ['inventory'] });
    },
  });
};

export const useUpdateDispatchLogistics = () => {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: ({ id, data }: { id: string; data: DispatchLogisticsUpdate }) =>
      outwardApi.updateDispatchLogistics(id, data),
    onSuccess: (data: OutwardDispatchResponse) => {
      queryClient.invalidateQueries({ queryKey: outwardKeys.dispatchLists() });
      queryClient.invalidateQueries({ queryKey: outwardKeys.dispatchDetail(data.id) });
    },
  });
};

export const useAuthorizeDispatch = () => {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (id: string) => outwardApi.authorizeDispatch(id),
    onSuccess: (data: OutwardDispatchResponse) => {
      // 1. Invalidate dispatch queries
      queryClient.invalidateQueries({ queryKey: outwardKeys.dispatchLists() });
      queryClient.invalidateQueries({ queryKey: outwardKeys.dispatchDetail(data.id) });

      // 2. Invalidate order queries
      queryClient.invalidateQueries({ queryKey: outwardKeys.orderLists() });
      queryClient.invalidateQueries({ queryKey: outwardKeys.orderDetail(data.order_id) });

      // 3. Invalidate gate pass lists
      queryClient.invalidateQueries({ queryKey: outwardKeys.gatePassLists() });

      // 4. Invalidate destination warehouse tree
      if (data.warehouse_id) {
        queryClient.invalidateQueries({ queryKey: warehouseKeys.tree(data.warehouse_id) });
      }

      // 5. CRITICAL: Invalidate ALL physical inventory queries across the app
      queryClient.invalidateQueries({ queryKey: ['inventory'] });
      queryClient.invalidateQueries({ queryKey: ['batches'] });
      queryClient.invalidateQueries({ queryKey: ['slots'] });
    },
  });
};

export const useCancelDispatch = () => {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (id: string) => outwardApi.cancelDispatch(id),
    onSuccess: (data: OutwardDispatchResponse) => {
      queryClient.invalidateQueries({ queryKey: outwardKeys.dispatchLists() });
      queryClient.invalidateQueries({ queryKey: outwardKeys.dispatchDetail(data.id) });
      queryClient.invalidateQueries({ queryKey: outwardKeys.orderDetails() });
      queryClient.invalidateQueries({ queryKey: ['inventory'] });
    },
  });
};

export const useReturnToStock = () => {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: ({ id, data }: { id: string; data: DispatchReturnCreate }) =>
      outwardApi.returnToStock(id, data),
    onSuccess: (data: OutwardDispatchResponse) => {
      queryClient.invalidateQueries({ queryKey: outwardKeys.dispatchLists() });
      queryClient.invalidateQueries({ queryKey: outwardKeys.dispatchDetail(data.id) });
      queryClient.invalidateQueries({ queryKey: outwardKeys.orderDetail(data.order_id) });
      queryClient.invalidateQueries({ queryKey: outwardKeys.orderLists() });
      queryClient.invalidateQueries({ queryKey: outwardKeys.gatePassLists() });
      if (data.warehouse_id) {
        queryClient.invalidateQueries({ queryKey: warehouseKeys.tree(data.warehouse_id) });
      }
      queryClient.invalidateQueries({ queryKey: ['inventory'] });
      queryClient.invalidateQueries({ queryKey: ['batches'] });
      queryClient.invalidateQueries({ queryKey: ['slots'] });
    },
  });
};

// ============================================================================
// Gate Pass Queries & Mutations
// ============================================================================

export const useGatePasses = (params?: GatePassQueryParams) => {
  return useQuery({
    queryKey: outwardKeys.gatePassList(params),
    queryFn: () => outwardApi.getGatePasses(params),
  });
};

export const useGatePass = (id: string) => {
  return useQuery({
    queryKey: outwardKeys.gatePassDetail(id),
    queryFn: () => outwardApi.getGatePass(id),
    enabled: !!id,
  });
};

export const useRecordGatePassExit = () => {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: ({ id, data }: { id: string; data?: GatePassExitRequest }) =>
      outwardApi.recordGatePassExit(id, data),
    onSuccess: (data: GatePassResponse) => {
      queryClient.invalidateQueries({ queryKey: outwardKeys.gatePassLists() });
      queryClient.invalidateQueries({ queryKey: outwardKeys.gatePassDetail(data.id) });
      queryClient.invalidateQueries({ queryKey: outwardKeys.dispatchLists() });
      if (data.dispatch_id) {
        queryClient.invalidateQueries({ queryKey: outwardKeys.dispatchDetail(data.dispatch_id) });
      }
    },
  });
};

export const useCancelGatePass = () => {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: ({ id, data }: { id: string; data: GatePassCancelRequest }) =>
      outwardApi.cancelGatePass(id, data),
    onSuccess: (data: GatePassResponse) => {
      queryClient.invalidateQueries({ queryKey: outwardKeys.gatePassLists() });
      queryClient.invalidateQueries({ queryKey: outwardKeys.gatePassDetail(data.id) });
      queryClient.invalidateQueries({ queryKey: outwardKeys.dispatchLists() });
      if (data.dispatch_id) {
        queryClient.invalidateQueries({ queryKey: outwardKeys.dispatchDetail(data.dispatch_id) });
      }
    },
  });
};
