import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query';
import { warehouseApi } from '../api/warehouseApi';
import {
  WarehouseCreate,
  WarehouseUpdate,
  ChamberCreate,
  ChamberUpdate,
  FloorCreate,
  FloorUpdate,
  StorageSlotCreate,
  StorageSlotUpdate,
} from '../types/warehouse';

export const warehouseKeys = {
  all: ['warehouses'] as const,
  lists: () => [...warehouseKeys.all, 'list'] as const,
  list: (isActive?: boolean) => [...warehouseKeys.lists(), { isActive }] as const,
  details: () => [...warehouseKeys.all, 'detail'] as const,
  detail: (id: string) => [...warehouseKeys.details(), id] as const,
  trees: () => [...warehouseKeys.all, 'tree'] as const,
  tree: (id: string) => [...warehouseKeys.trees(), id] as const,
};

export const useWarehouses = (isActive?: boolean) => {
  return useQuery({
    queryKey: warehouseKeys.list(isActive),
    queryFn: () => warehouseApi.getWarehouses(isActive),
  });
};

export const useWarehouse = (id: string) => {
  return useQuery({
    queryKey: warehouseKeys.detail(id),
    queryFn: () => warehouseApi.getWarehouse(id),
    enabled: !!id,
  });
};

export const useWarehouseTree = (id: string) => {
  return useQuery({
    queryKey: warehouseKeys.tree(id),
    queryFn: () => warehouseApi.getWarehouseTree(id),
    enabled: !!id,
  });
};

export const useCreateWarehouse = () => {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (data: WarehouseCreate) => warehouseApi.createWarehouse(data),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: warehouseKeys.lists() });
    },
  });
};

export const useUpdateWarehouse = () => {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: ({ id, data }: { id: string; data: WarehouseUpdate }) =>
      warehouseApi.updateWarehouse(id, data),
    onSuccess: (data) => {
      queryClient.invalidateQueries({ queryKey: warehouseKeys.lists() });
      queryClient.invalidateQueries({ queryKey: warehouseKeys.detail(data.id) });
      queryClient.invalidateQueries({ queryKey: warehouseKeys.tree(data.id) });
    },
  });
};

export const useDeleteWarehouse = () => {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (id: string) => warehouseApi.deleteWarehouse(id),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: warehouseKeys.lists() });
    },
  });
};

// Chamber Mutations
export const useCreateChamber = () => {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: ({ warehouseId, data }: { warehouseId: string; data: ChamberCreate }) =>
      warehouseApi.createChamber(warehouseId, data),
    onSuccess: (_, { warehouseId }) => {
      queryClient.invalidateQueries({ queryKey: warehouseKeys.tree(warehouseId) });
    },
  });
};

export const useUpdateChamber = () => {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: ({ id, data }: { id: string; warehouseId: string; data: ChamberUpdate }) =>
      warehouseApi.updateChamber(id, data),
    onSuccess: (_, { warehouseId }) => {
      queryClient.invalidateQueries({ queryKey: warehouseKeys.tree(warehouseId) });
    },
  });
};

export const useDeleteChamber = () => {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: ({ id }: { id: string; warehouseId: string }) =>
      warehouseApi.deleteChamber(id),
    onSuccess: (_, { warehouseId }) => {
      queryClient.invalidateQueries({ queryKey: warehouseKeys.tree(warehouseId) });
    },
  });
};

// Floor Mutations
export const useCreateFloor = () => {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: ({ chamberId, data }: { chamberId: string; warehouseId: string; data: FloorCreate }) =>
      warehouseApi.createFloor(chamberId, data),
    onSuccess: (_, { warehouseId }) => {
      queryClient.invalidateQueries({ queryKey: warehouseKeys.tree(warehouseId) });
    },
  });
};

export const useUpdateFloor = () => {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: ({ id, data }: { id: string; warehouseId: string; data: FloorUpdate }) =>
      warehouseApi.updateFloor(id, data),
    onSuccess: (_, { warehouseId }) => {
      queryClient.invalidateQueries({ queryKey: warehouseKeys.tree(warehouseId) });
    },
  });
};

export const useDeleteFloor = () => {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: ({ id }: { id: string; warehouseId: string }) =>
      warehouseApi.deleteFloor(id),
    onSuccess: (_, { warehouseId }) => {
      queryClient.invalidateQueries({ queryKey: warehouseKeys.tree(warehouseId) });
    },
  });
};

// Storage Slot Mutations
export const useCreateSlot = () => {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: ({ floorId, data }: { floorId: string; warehouseId: string; data: StorageSlotCreate }) =>
      warehouseApi.createSlot(floorId, data),
    onSuccess: (_, { warehouseId }) => {
      queryClient.invalidateQueries({ queryKey: warehouseKeys.tree(warehouseId) });
    },
  });
};

export const useUpdateSlot = () => {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: ({ id, data }: { id: string; warehouseId: string; data: StorageSlotUpdate }) =>
      warehouseApi.updateSlot(id, data),
    onSuccess: (_, { warehouseId }) => {
      queryClient.invalidateQueries({ queryKey: warehouseKeys.tree(warehouseId) });
    },
  });
};

export const useDeleteSlot = () => {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: ({ id }: { id: string; warehouseId: string }) =>
      warehouseApi.deleteSlot(id),
    onSuccess: (_, { warehouseId }) => {
      queryClient.invalidateQueries({ queryKey: warehouseKeys.tree(warehouseId) });
    },
  });
};

