import React, { useState } from 'react';
import { useParams, useNavigate } from 'react-router-dom';
import { ArrowLeft, Edit2 } from 'lucide-react';
import { useAuth } from '../../context/AuthContext';
import { useWarehouse, useWarehouseTree } from '../../hooks/useWarehouses';
import {
  Chamber,
  Floor,
  StorageSlot,
  CapacityUnit,
} from '../../types/warehouse';
import { PageHeader } from '../../components/common/PageHeader';
import { Button } from '../../components/common/Button';
import { Badge } from '../../components/common/Badge';
import { LoadingSpinner } from '../../components/common/LoadingSpinner';
import { ErrorAlert } from '../../components/common/ErrorAlert';
import { WarehouseFormModal } from '../../components/warehouses/WarehouseFormModal';
import { ChamberFormModal } from '../../components/warehouses/ChamberFormModal';
import { FloorFormModal } from '../../components/warehouses/FloorFormModal';
import { SlotFormModal } from '../../components/warehouses/SlotFormModal';
import { WarehouseTreeView } from '../../components/warehouses/WarehouseTreeView';

export const WarehouseDetailPage: React.FC = () => {
  const { warehouseId } = useParams<{ warehouseId: string }>();
  const navigate = useNavigate();
  const { role } = useAuth();
  const canManage = role === 'OWNER' || role === 'WAREHOUSE_MANAGER';

  // Modal states
  const [isWarehouseEditOpen, setIsWarehouseEditOpen] = useState(false);

  // Chamber Modal
  const [isChamberModalOpen, setIsChamberModalOpen] = useState(false);
  const [editingChamber, setEditingChamber] = useState<Chamber | null>(null);

  // Floor Modal
  const [isFloorModalOpen, setIsFloorModalOpen] = useState(false);
  const [editingFloor, setEditingFloor] = useState<Floor | null>(null);
  const [floorChamberId, setFloorChamberId] = useState<string>('');
  const [floorDefaultUnit, setFloorDefaultUnit] = useState<CapacityUnit>('BAGS');

  // Slot Modal
  const [isSlotModalOpen, setIsSlotModalOpen] = useState(false);
  const [editingSlot, setEditingSlot] = useState<StorageSlot | null>(null);
  const [slotFloorId, setSlotFloorId] = useState<string>('');
  const [slotDefaultUnit, setSlotDefaultUnit] = useState<CapacityUnit>('BAGS');

  const {
    data: warehouse,
    isLoading: isWarehouseLoading,
    error: warehouseError,
  } = useWarehouse(warehouseId || '');

  const {
    data: tree,
    isLoading: isTreeLoading,
    error: treeError,
  } = useWarehouseTree(warehouseId || '');

  if (!warehouseId) {
    return <ErrorAlert title="Invalid route" message="Warehouse ID was not specified." />;
  }

  if (isWarehouseLoading || isTreeLoading) {
    return (
      <div className="py-24">
        <LoadingSpinner size="lg" message="Loading warehouse topology & hierarchy..." />
      </div>
    );
  }

  if (warehouseError || !warehouse) {
    return (
      <div className="space-y-4">
        <Button variant="secondary" onClick={() => navigate('/warehouses')}>
          <ArrowLeft className="w-4 h-4 mr-2" /> Back to Warehouses
        </Button>
        <ErrorAlert
          title="Warehouse not found"
          message={warehouseError instanceof Error ? warehouseError.message : 'Facility does not exist.'}
        />
      </div>
    );
  }

  // Chamber handlers
  const handleOpenAddChamber = () => {
    setEditingChamber(null);
    setIsChamberModalOpen(true);
  };

  const handleOpenEditChamber = (chamber: Chamber) => {
    setEditingChamber(chamber);
    setIsChamberModalOpen(true);
  };

  // Floor handlers
  const handleOpenAddFloor = (chamberId: string, unit: string) => {
    setEditingFloor(null);
    setFloorChamberId(chamberId);
    setFloorDefaultUnit(unit as CapacityUnit);
    setIsFloorModalOpen(true);
  };

  const handleOpenEditFloor = (floor: Floor) => {
    setEditingFloor(floor);
    setFloorChamberId(floor.chamber_id);
    setIsFloorModalOpen(true);
  };

  // Slot handlers
  const handleOpenAddSlot = (floorId: string, unit: string) => {
    setEditingSlot(null);
    setSlotFloorId(floorId);
    setSlotDefaultUnit(unit as CapacityUnit);
    setIsSlotModalOpen(true);
  };

  const handleOpenEditSlot = (slot: StorageSlot) => {
    setEditingSlot(slot);
    setSlotFloorId(slot.floor_id);
    setIsSlotModalOpen(true);
  };

  return (
    <div className="space-y-6">
      {/* Breadcrumb & Navigation */}
      <div className="flex items-center space-x-2 text-sm text-gray-500">
        <button
          onClick={() => navigate('/warehouses')}
          className="hover:text-blue-600 flex items-center font-medium"
        >
          <ArrowLeft className="w-4 h-4 mr-1" /> Warehouses
        </button>
        <span>/</span>
        <span className="font-semibold text-gray-900">{warehouse.name}</span>
      </div>

      {/* Header and Master Overview Card */}
      <div className="bg-white rounded-lg border border-gray-200 shadow-sm p-6">
        <div className="flex flex-col md:flex-row md:items-center justify-between gap-4">
          <div>
            <div className="flex items-center space-x-3 mb-1">
              <span className="font-mono text-sm font-bold text-blue-700 bg-blue-50 px-2.5 py-1 rounded border border-blue-200">
                {warehouse.code}
              </span>
              <h1 className="text-2xl font-bold text-gray-900">{warehouse.name}</h1>
              <Badge variant={warehouse.is_active ? 'success' : 'neutral'}>
                {warehouse.is_active ? 'Active' : 'Inactive'}
              </Badge>
            </div>
            <p className="text-sm text-gray-500">
              {warehouse.address || 'No physical street address recorded.'}
            </p>
          </div>

          <div className="flex items-center space-x-3">
            {canManage && (
              <Button
                variant="secondary"
                onClick={() => setIsWarehouseEditOpen(true)}
                leftIcon={<Edit2 className="w-4 h-4" />}
              >
                Edit Facility
              </Button>
            )}
          </div>
        </div>

        {/* Facility Metrics Strip */}
        <div className="mt-6 pt-4 border-t border-gray-100 grid grid-cols-2 sm:grid-cols-4 gap-4">
          <div className="bg-gray-50 rounded p-3 border border-gray-100">
            <span className="text-xs text-gray-500 uppercase tracking-wider font-semibold">Chambers</span>
            <p className="text-lg font-bold text-gray-900 mt-0.5">
              {tree?.chambers ? tree.chambers.length : 0}
            </p>
          </div>
          <div className="bg-gray-50 rounded p-3 border border-gray-100">
            <span className="text-xs text-gray-500 uppercase tracking-wider font-semibold">Floors</span>
            <p className="text-lg font-bold text-gray-900 mt-0.5">
              {tree?.chambers?.reduce((acc, c) => acc + (c.floors?.length || 0), 0) || 0}
            </p>
          </div>
          <div className="bg-gray-50 rounded p-3 border border-gray-100">
            <span className="text-xs text-gray-500 uppercase tracking-wider font-semibold">Storage Slots</span>
            <p className="text-lg font-bold text-gray-900 mt-0.5">
              {tree?.chambers?.reduce(
                (acc, c) =>
                  acc + (c.floors?.reduce((fAcc, f) => fAcc + (f.slots?.length || 0), 0) || 0),
                0
              ) || 0}
            </p>
          </div>
          <div className="bg-gray-50 rounded p-3 border border-gray-100">
            <span className="text-xs text-gray-500 uppercase tracking-wider font-semibold">Registered Since</span>
            <p className="text-lg font-bold text-gray-900 mt-0.5">
              {new Date(warehouse.created_at).toLocaleDateString()}
            </p>
          </div>
        </div>
      </div>

      {/* Topology Hierarchy Section */}
      <div className="space-y-4">
        <PageHeader
          title="Facility Topology"
          subtitle="Interactive 4-level cold storage hierarchy: Chambers, Floors, and Storage Slots"
        />

        {treeError ? (
          <ErrorAlert
            title="Failed to load topology tree"
            message={treeError instanceof Error ? treeError.message : 'Error fetching chamber hierarchy.'}
          />
        ) : tree ? (
          <WarehouseTreeView
            tree={tree}
            canEdit={canManage}
            onAddChamber={handleOpenAddChamber}
            onEditChamber={handleOpenEditChamber}
            onAddFloor={handleOpenAddFloor}
            onEditFloor={handleOpenEditFloor}
            onAddSlot={handleOpenAddSlot}
            onEditSlot={handleOpenEditSlot}
          />
        ) : null}
      </div>

      {/* Modals for Warehouse, Chamber, Floor, and Slot */}
      <WarehouseFormModal
        isOpen={isWarehouseEditOpen}
        onClose={() => setIsWarehouseEditOpen(false)}
        warehouse={warehouse}
      />

      <ChamberFormModal
        isOpen={isChamberModalOpen}
        onClose={() => setIsChamberModalOpen(false)}
        warehouseId={warehouse.id}
        chamber={editingChamber}
      />

      <FloorFormModal
        isOpen={isFloorModalOpen}
        onClose={() => setIsFloorModalOpen(false)}
        chamberId={floorChamberId}
        warehouseId={warehouse.id}
        floor={editingFloor}
        defaultUnit={floorDefaultUnit}
      />

      <SlotFormModal
        isOpen={isSlotModalOpen}
        onClose={() => setIsSlotModalOpen(false)}
        floorId={slotFloorId}
        warehouseId={warehouse.id}
        slot={editingSlot}
        defaultUnit={slotDefaultUnit}
      />
    </div>
  );
};
