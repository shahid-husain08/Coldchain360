/**
 * Outward Dispatch Orders, Batch Picking & Gate-Out API Client
 * Strictly aligned with FastAPI endpoints in backend/app/api/v1/endpoints/outward.py
 */

import { apiClient } from './client';
import {
  OutwardOrderCreate,
  OutwardOrderResponse,
  OutwardOrderListResponse,
  OutwardOrderQueryParams,
  OutwardDispatchCreate,
  OutwardDispatchResponse,
  OutwardDispatchListResponse,
  OutwardDispatchQueryParams,
  ConfirmPickRequest,
  DispatchLogisticsUpdate,
  PickSheetResponse,
  DispatchReturnCreate,
  GatePassResponse,
  GatePassListResponse,
  GatePassQueryParams,
  GatePassExitRequest,
  GatePassCancelRequest,
} from '../types/outward';

export const outwardApi = {
  // ==========================================================================
  // Outward Orders
  // ==========================================================================

  createOutwardOrder: async (data: OutwardOrderCreate): Promise<OutwardOrderResponse> => {
    const response = await apiClient.post<OutwardOrderResponse>('/api/v1/outward-orders', data);
    return response.data;
  },

  getOutwardOrders: async (params?: OutwardOrderQueryParams): Promise<OutwardOrderListResponse> => {
    const response = await apiClient.get<OutwardOrderListResponse>('/api/v1/outward-orders', { params });
    return response.data;
  },

  getOutwardOrder: async (id: string): Promise<OutwardOrderResponse> => {
    const response = await apiClient.get<OutwardOrderResponse>(`/api/v1/outward-orders/${id}`);
    return response.data;
  },

  confirmOutwardOrder: async (id: string): Promise<OutwardOrderResponse> => {
    const response = await apiClient.post<OutwardOrderResponse>(`/api/v1/outward-orders/${id}/confirm`);
    return response.data;
  },

  cancelOutwardOrder: async (id: string): Promise<OutwardOrderResponse> => {
    const response = await apiClient.post<OutwardOrderResponse>(`/api/v1/outward-orders/${id}/cancel`);
    return response.data;
  },

  // ==========================================================================
  // Outward Dispatches
  // ==========================================================================

  createOutwardDispatch: async (data: OutwardDispatchCreate): Promise<OutwardDispatchResponse> => {
    const response = await apiClient.post<OutwardDispatchResponse>('/api/v1/dispatches', data);
    return response.data;
  },

  getOutwardDispatches: async (params?: OutwardDispatchQueryParams): Promise<OutwardDispatchListResponse> => {
    const response = await apiClient.get<OutwardDispatchListResponse>('/api/v1/dispatches', { params });
    return response.data;
  },

  getOutwardDispatch: async (id: string): Promise<OutwardDispatchResponse> => {
    const response = await apiClient.get<OutwardDispatchResponse>(`/api/v1/dispatches/${id}`);
    return response.data;
  },

  getDispatchPickSheet: async (id: string): Promise<PickSheetResponse> => {
    const response = await apiClient.get<PickSheetResponse>(`/api/v1/dispatches/${id}/pick-sheet`);
    return response.data;
  },

  confirmDispatchPick: async (id: string, data: ConfirmPickRequest): Promise<OutwardDispatchResponse> => {
    const response = await apiClient.post<OutwardDispatchResponse>(`/api/v1/dispatches/${id}/confirm-pick`, data);
    return response.data;
  },

  updateDispatchLogistics: async (id: string, data: DispatchLogisticsUpdate): Promise<OutwardDispatchResponse> => {
    const response = await apiClient.patch<OutwardDispatchResponse>(`/api/v1/dispatches/${id}/logistics`, data);
    return response.data;
  },

  authorizeDispatch: async (id: string): Promise<OutwardDispatchResponse> => {
    const response = await apiClient.post<OutwardDispatchResponse>(`/api/v1/dispatches/${id}/authorize`);
    return response.data;
  },

  cancelDispatch: async (id: string): Promise<OutwardDispatchResponse> => {
    const response = await apiClient.post<OutwardDispatchResponse>(`/api/v1/dispatches/${id}/cancel`);
    return response.data;
  },

  returnToStock: async (id: string, data: DispatchReturnCreate): Promise<OutwardDispatchResponse> => {
    const response = await apiClient.post<OutwardDispatchResponse>(`/api/v1/dispatches/${id}/return-to-stock`, data);
    return response.data;
  },

  // ==========================================================================
  // Gate Passes
  // ==========================================================================

  getGatePasses: async (params?: GatePassQueryParams): Promise<GatePassListResponse> => {
    const response = await apiClient.get<GatePassListResponse>('/api/v1/gate-passes', { params });
    return response.data;
  },

  getGatePass: async (id: string): Promise<GatePassResponse> => {
    const response = await apiClient.get<GatePassResponse>(`/api/v1/gate-passes/${id}`);
    return response.data;
  },

  recordGatePassExit: async (id: string, data?: GatePassExitRequest): Promise<GatePassResponse> => {
    const response = await apiClient.post<GatePassResponse>(`/api/v1/gate-passes/${id}/record-exit`, data || {});
    return response.data;
  },

  cancelGatePass: async (id: string, data: GatePassCancelRequest): Promise<GatePassResponse> => {
    const response = await apiClient.post<GatePassResponse>(`/api/v1/gate-passes/${id}/cancel`, data);
    return response.data;
  },
};

