import { apiClient } from './client';
import {
  GoodsReceiptCreate,
  GoodsReceiptUpdate,
  GoodsReceiptResponse,
  GoodsReceiptListResponse,
  GoodsReceiptQueryParams,
} from '../types/goodsReceipt';

export const goodsReceiptApi = {
  /**
   * Create a new draft Goods Receipt Note (GRN) with tally putaway lines.
   * Zero physical inventory is created until manager approval.
   */
  async createGoodsReceipt(data: GoodsReceiptCreate): Promise<GoodsReceiptResponse> {
    const res = await apiClient.post<GoodsReceiptResponse>('/goods-receipts', data);
    return res.data;
  },

  /**
   * List and filter Goods Receipts with server-side pagination.
   */
  async getGoodsReceipts(params?: GoodsReceiptQueryParams): Promise<GoodsReceiptListResponse> {
    const res = await apiClient.get<GoodsReceiptListResponse>('/goods-receipts', { params });
    return res.data;
  },

  /**
   * Get complete Goods Receipt details with lines and weighbridge figures.
   */
  async getGoodsReceipt(id: string): Promise<GoodsReceiptResponse> {
    const res = await apiClient.get<GoodsReceiptResponse>(`/goods-receipts/${id}`);
    return res.data;
  },

  /**
   * Update mutable details or lines on a DRAFT Goods Receipt.
   * Note: If lines are provided, they replace the entire line collection on the backend.
   */
  async updateGoodsReceipt(id: string, data: GoodsReceiptUpdate): Promise<GoodsReceiptResponse> {
    const res = await apiClient.patch<GoodsReceiptResponse>(`/goods-receipts/${id}`, data);
    return res.data;
  },

  /**
   * Execute atomic ten-step inward approval sequence.
   * Creates physical inventory batches, slot locations, and INWARD stock movements.
   * Restricted to OWNER and WAREHOUSE_MANAGER.
   */
  async approveGoodsReceipt(id: string): Promise<GoodsReceiptResponse> {
    const res = await apiClient.post<GoodsReceiptResponse>(`/goods-receipts/${id}/approve`);
    return res.data;
  },

  /**
   * Reject a DRAFT Goods Receipt.
   * Restricted to OWNER and WAREHOUSE_MANAGER.
   */
  async rejectGoodsReceipt(id: string): Promise<GoodsReceiptResponse> {
    const res = await apiClient.post<GoodsReceiptResponse>(`/goods-receipts/${id}/reject`);
    return res.data;
  },

  /**
   * Cancel a DRAFT Goods Receipt.
   * Restricted to OWNER and WAREHOUSE_MANAGER.
   */
  async cancelGoodsReceipt(id: string): Promise<GoodsReceiptResponse> {
    const res = await apiClient.post<GoodsReceiptResponse>(`/goods-receipts/${id}/cancel`);
    return res.data;
  },
};

