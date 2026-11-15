/**
 * Warehouse Topology & Storage Slots Types
 * Strictly aligned with FastAPI schemas in backend/app/schemas/warehouse.py
 */

export type CapacityUnit = 'BAGS' | 'CRATES' | 'KG' | 'QUINTAL' | 'TONNE';

export type SlotStatus =
  | 'AVAILABLE'
  | 'OCCUPIED'
  | 'PARTIAL'
  | 'RESERVED'
  | 'MAINTENANCE'
  | 'INACTIVE';

export interface StorageSlot {
  id: string;
  organization_id: string;
  floor_id: string;
  name: string;
  code: string;
  capacity: string | number;
  capacity_unit: CapacityUnit;
  status: SlotStatus;
  created_at: string;
  updated_at: string;
}

export interface StorageSlotCreate {
  name: string;
  code: string;
  capacity: string | number;
  capacity_unit?: CapacityUnit;
  status?: SlotStatus;
}

export interface StorageSlotUpdate {
  name?: string;
  code?: string;
  capacity?: string | number;
  capacity_unit?: CapacityUnit;
  status?: SlotStatus;
}

export interface Floor {
  id: string;
  organization_id: string;
  chamber_id: string;
  name: string;
  floor_number: number;
  capacity: string | number;
  capacity_unit: CapacityUnit;
  created_at: string;
  updated_at: string;
}

export interface FloorCreate {
  name: string;
  floor_number: number;
  capacity: string | number;
  capacity_unit?: CapacityUnit;
}

export interface FloorUpdate {
  name?: string;
  floor_number?: number;
  capacity?: string | number;
  capacity_unit?: CapacityUnit;
}

export interface Chamber {
  id: string;
  organization_id: string;
  warehouse_id: string;
  name: string;
  code: string;
  capacity: string | number;
  capacity_unit: CapacityUnit;
  status: string;
  created_at: string;
  updated_at: string;
}

export interface ChamberCreate {
  name: string;
  code: string;
  capacity: string | number;
  capacity_unit?: CapacityUnit;
  status?: string;
}

export interface ChamberUpdate {
  name?: string;
  code?: string;
  capacity?: string | number;
  capacity_unit?: CapacityUnit;
  status?: string;
}

export interface Warehouse {
  id: string;
  organization_id: string;
  name: string;
  code: string;
  address?: string | null;
  is_active: boolean;
  created_at: string;
  updated_at: string;
}

export interface WarehouseCreate {
  name: string;
  code: string;
  address?: string | null;
  is_active?: boolean;
}

export interface WarehouseUpdate {
  name?: string;
  code?: string;
  address?: string | null;
  is_active?: boolean;
}

// Hierarchy Tree Schemas
export interface StorageSlotTree {
  id: string;
  name: string;
  code: string;
  capacity: string | number;
  capacity_unit: CapacityUnit;
  status: SlotStatus;
}

export interface FloorTree {
  id: string;
  name: string;
  floor_number: number;
  capacity: string | number;
  capacity_unit: CapacityUnit;
  slots: StorageSlotTree[];
}

export interface ChamberTree {
  id: string;
  name: string;
  code: string;
  capacity: string | number;
  capacity_unit: CapacityUnit;
  status: string;
  floors: FloorTree[];
}

export interface WarehouseTree {
  id: string;
  organization_id: string;
  name: string;
  code: string;
  address?: string | null;
  is_active: boolean;
  chambers: ChamberTree[];
}

