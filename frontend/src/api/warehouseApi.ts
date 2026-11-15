import { apiClient } from './client';
import {
  Warehouse,
  WarehouseCreate,
  WarehouseUpdate,
  WarehouseTree,
  Chamber,
  ChamberCreate,
  ChamberUpdate,
  Floor,
  FloorCreate,
  FloorUpdate,
  StorageSlot,
  StorageSlotCreate,
  StorageSlotUpdate,
} from '../types/warehouse';

export const warehouseApi = {
  // Warehouses
  async getWarehouses(isActive?: boolean): Promise<Warehouse[]> {
    const params = isActive !== undefined ? { is_active: isActive } : {};
    const res = await apiClient.get<Warehouse[]>('/warehouses', { params });
    return res.data;
  },

  async getWarehouse(id: string): Promise<Warehouse> {
    const res = await apiClient.get<Warehouse>(`/warehouses/${id}`);
    return res.data;
  },

  async createWarehouse(data: WarehouseCreate): Promise<Warehouse> {
    const res = await apiClient.post<Warehouse>('/warehouses', data);
    return res.data;
  },

  async updateWarehouse(id: string, data: WarehouseUpdate): Promise<Warehouse> {
    const res = await apiClient.patch<Warehouse>(`/warehouses/${id}`, data);
    return res.data;
  },

  async deleteWarehouse(id: string): Promise<void> {
    await apiClient.delete(`/warehouses/${id}`);
  },

  async getWarehouseTree(id: string): Promise<WarehouseTree> {
    const res = await apiClient.get<WarehouseTree>(`/warehouses/${id}/tree`);
    return res.data;
  },

  // Chambers
  async createChamber(warehouseId: string, data: ChamberCreate): Promise<Chamber> {
    const res = await apiClient.post<Chamber>(`/warehouses/${warehouseId}/chambers`, data);
    return res.data;
  },

  async getChamber(id: string): Promise<Chamber> {
    const res = await apiClient.get<Chamber>(`/chambers/${id}`);
    return res.data;
  },

  async updateChamber(id: string, data: ChamberUpdate): Promise<Chamber> {
    const res = await apiClient.patch<Chamber>(`/chambers/${id}`, data);
    return res.data;
  },

  async deleteChamber(id: string): Promise<void> {
    await apiClient.delete(`/chambers/${id}`);
  },

  // Floors
  async createFloor(chamberId: string, data: FloorCreate): Promise<Floor> {
    const res = await apiClient.post<Floor>(`/chambers/${chamberId}/floors`, data);
    return res.data;
  },

  async getFloor(id: string): Promise<Floor> {
    const res = await apiClient.get<Floor>(`/floors/${id}`);
    return res.data;
  },

  async updateFloor(id: string, data: FloorUpdate): Promise<Floor> {
    const res = await apiClient.patch<Floor>(`/floors/${id}`, data);
    return res.data;
  },

  async deleteFloor(id: string): Promise<void> {
    await apiClient.delete(`/floors/${id}`);
  },

  // Storage Slots
  async createSlot(floorId: string, data: StorageSlotCreate): Promise<StorageSlot> {
    const res = await apiClient.post<StorageSlot>(`/floors/${floorId}/slots`, data);
    return res.data;
  },

  async getSlot(id: string): Promise<StorageSlot> {
    const res = await apiClient.get<StorageSlot>(`/slots/${id}`);
    return res.data;
  },

  async updateSlot(id: string, data: StorageSlotUpdate): Promise<StorageSlot> {
    const res = await apiClient.patch<StorageSlot>(`/slots/${id}`, data);
    return res.data;
  },

  async deleteSlot(id: string): Promise<void> {
    await apiClient.delete(`/slots/${id}`);
  },
};

