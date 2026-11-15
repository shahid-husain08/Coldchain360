import React, { useState } from 'react';
import {
  ChevronDown,
  ChevronRight,
  Plus,
  Edit2,
  Trash2,
  ThermometerSnowflake,
  Layers,
  Box,
} from 'lucide-react';
import {
  WarehouseTree,
  ChamberTree,
  FloorTree,
  StorageSlotTree,
  Chamber,
  Floor,
  StorageSlot,
  SlotStatus,
} from '../../types/warehouse';
import { Badge } from '../common/Badge';
import { Button } from '../common/Button';
import { ConfirmDialog } from '../common/ConfirmDialog';
import {
  useDeleteChamber,
  useDeleteFloor,
  useDeleteSlot,
} from '../../hooks/useWarehouses';
import { useToast } from '../common/Toast';

export interface WarehouseTreeViewProps {
  tree: WarehouseTree;
  canEdit: boolean;
  onAddChamber: () => void;
  onEditChamber: (chamber: Chamber) => void;
  onAddFloor: (chamberId: string, unit: string) => void;
  onEditFloor: (floor: Floor) => void;
  onAddSlot: (floorId: string, unit: string) => void;
  onEditSlot: (slot: StorageSlot) => void;
}

export const WarehouseTreeView: React.FC<WarehouseTreeViewProps> = ({
  tree,
  canEdit,
  onAddChamber,
  onEditChamber,
  onAddFloor,
  onEditFloor,
  onAddSlot,
  onEditSlot,
}) => {
  const [expandedChambers, setExpandedChambers] = useState<Record<string, boolean>>({});
  const [expandedFloors, setExpandedFloors] = useState<Record<string, boolean>>({});

  // Deletion state
  const [deleteTarget, setDeleteTarget] = useState<{
    type: 'chamber' | 'floor' | 'slot';
    id: string;
    name: string;
  } | null>(null);

  const deleteChamberMutation = useDeleteChamber();
  const deleteFloorMutation = useDeleteFloor();
  const deleteSlotMutation = useDeleteSlot();
  const { success, error: toastError } = useToast();

  const toggleChamber = (id: string) => {
    setExpandedChambers((prev) => ({ ...prev, [id]: !prev[id] }));
  };

  const toggleFloor = (id: string) => {
    setExpandedFloors((prev) => ({ ...prev, [id]: !prev[id] }));
  };

  const handleDeleteConfirm = async () => {
    if (!deleteTarget) return;
    try {
      if (deleteTarget.type === 'chamber') {
        await deleteChamberMutation.mutateAsync({ id: deleteTarget.id, warehouseId: tree.id });
        success('Chamber Deleted', `${deleteTarget.name} was deleted.`);
      } else if (deleteTarget.type === 'floor') {
        await deleteFloorMutation.mutateAsync({ id: deleteTarget.id, warehouseId: tree.id });
        success('Floor Deleted', `${deleteTarget.name} was deleted.`);
      } else if (deleteTarget.type === 'slot') {
        await deleteSlotMutation.mutateAsync({ id: deleteTarget.id, warehouseId: tree.id });
        success('Slot Deleted', `${deleteTarget.name} was deleted.`);
      }
      setDeleteTarget(null);
    } catch (err: unknown) {
      const msg = err instanceof Error ? err.message : 'Deletion failed';
      toastError('Cannot Delete Resource', msg);
    }
  };

  const getSlotStatusBadge = (status: SlotStatus) => {
    switch (status) {
      case 'AVAILABLE':
        return <Badge variant="success" size="sm" dot>Available</Badge>;
      case 'OCCUPIED':
        return <Badge variant="danger" size="sm" dot>Occupied</Badge>;
      case 'PARTIAL':
        return <Badge variant="warning" size="sm" dot>Partial</Badge>;
      case 'RESERVED':
        return <Badge variant="info" size="sm" dot>Reserved</Badge>;
      case 'MAINTENANCE':
        return <Badge variant="danger" size="sm" dot>Maintenance</Badge>;
      case 'INACTIVE':
      default:
        return <Badge variant="neutral" size="sm">Inactive</Badge>;
    }
  };

  return (
    <div className="space-y-4">
      {/* Warehouse Root Level Summary */}
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3 p-4 bg-white rounded-xl border border-slate-200 shadow-sm">
        <div className="flex items-center gap-3">
          <div className="h-10 w-10 rounded-xl bg-slate-900 text-white flex items-center justify-center shrink-0">
            <ThermometerSnowflake className="h-5 w-5 text-emerald-400" />
          </div>
          <div>
            <div className="flex items-center gap-2">
              <h2 className="text-base font-bold text-slate-900">{tree.name}</h2>
              <Badge variant="neutral" size="sm">{tree.code}</Badge>
              <Badge variant={tree.is_active ? 'success' : 'neutral'} size="sm">
                {tree.is_active ? 'Active' : 'Decommissioned'}
              </Badge>
            </div>
            {tree.address && <p className="text-xs text-slate-500 mt-0.5">{tree.address}</p>}
          </div>
        </div>

        {canEdit && (
          <Button
            variant="primary"
            size="sm"
            leftIcon={<Plus className="h-3.5 w-3.5" />}
            onClick={onAddChamber}
          >
            Add Chamber
          </Button>
        )}
      </div>

      {/* Chambers Hierarchy */}
      {tree.chambers.length === 0 ? (
        <div className="p-8 text-center bg-white rounded-xl border border-dashed border-slate-200">
          <ThermometerSnowflake className="h-8 w-8 text-slate-300 mx-auto mb-2" />
          <h4 className="text-xs font-semibold text-slate-700">No Chambers Configured</h4>
          <p className="text-xs text-slate-400 mt-1 max-w-sm mx-auto">
            This warehouse has no cold storage chambers. Click "Add Chamber" to create the first cold zone.
          </p>
        </div>
      ) : (
        <div className="space-y-3">
          {tree.chambers.map((chamber: ChamberTree) => {
            const isChamberOpen = expandedChambers[chamber.id] ?? true;

            return (
              <div
                key={chamber.id}
                className="bg-white rounded-xl border border-slate-200 shadow-sm overflow-hidden"
              >
                {/* Chamber Header */}
                <div className="flex items-center justify-between p-3.5 bg-slate-50/70 border-b border-slate-100">
                  <div className="flex items-center gap-2.5 min-w-0">
                    <button
                      onClick={() => toggleChamber(chamber.id)}
                      className="p-1 rounded text-slate-400 hover:text-slate-600 hover:bg-slate-200/50"
                    >
                      {isChamberOpen ? (
                        <ChevronDown className="h-4 w-4" />
                      ) : (
                        <ChevronRight className="h-4 w-4" />
                      )}
                    </button>
                    <ThermometerSnowflake className="h-4 w-4 text-emerald-600 shrink-0" />
                    <span className="text-xs font-bold text-slate-800 truncate">
                      {chamber.name}
                    </span>
                    <Badge variant="neutral" size="sm">{chamber.code}</Badge>
                    <Badge variant="accent" size="sm">
                      {Number(chamber.capacity).toLocaleString()} {chamber.capacity_unit}
                    </Badge>
                  </div>

                  <div className="flex items-center gap-1.5 shrink-0">
                    {canEdit && (
                      <>
                        <Button
                          variant="ghost"
                          size="sm"
                          leftIcon={<Plus className="h-3.5 w-3.5" />}
                          onClick={() => onAddFloor(chamber.id, chamber.capacity_unit)}
                          className="text-[11px] h-7 px-2"
                        >
                          Add Floor
                        </Button>
                        <button
                          onClick={() =>
                            onEditChamber({
                              id: chamber.id,
                              organization_id: tree.organization_id,
                              warehouse_id: tree.id,
                              name: chamber.name,
                              code: chamber.code,
                              capacity: chamber.capacity,
                              capacity_unit: chamber.capacity_unit,
                              status: chamber.status,
                              created_at: '',
                              updated_at: '',
                            })
                          }
                          className="p-1 rounded text-slate-400 hover:text-slate-700 hover:bg-slate-200/50"
                          title="Edit Chamber"
                        >
                          <Edit2 className="h-3.5 w-3.5" />
                        </button>
                        <button
                          onClick={() =>
                            setDeleteTarget({
                              type: 'chamber',
                              id: chamber.id,
                              name: chamber.name,
                            })
                          }
                          className="p-1 rounded text-slate-400 hover:text-rose-600 hover:bg-rose-50"
                          title="Delete Chamber"
                        >
                          <Trash2 className="h-3.5 w-3.5" />
                        </button>
                      </>
                    )}
                  </div>
                </div>

                {/* Chamber Content: Floors */}
                {isChamberOpen && (
                  <div className="p-4 space-y-3 bg-white">
                    {chamber.floors.length === 0 ? (
                      <p className="text-xs text-slate-400 italic pl-7">
                        No floors added yet. Click "+ Add Floor" to create tiers.
                      </p>
                    ) : (
                      chamber.floors.map((floor: FloorTree) => {
                        const isFloorOpen = expandedFloors[floor.id] ?? true;

                        return (
                          <div
                            key={floor.id}
                            className="rounded-lg border border-slate-200/80 bg-slate-50/30 overflow-hidden ml-4"
                          >
                            {/* Floor Header */}
                            <div className="flex items-center justify-between p-2.5 bg-slate-100/50 border-b border-slate-100">
                              <div className="flex items-center gap-2">
                                <button
                                  onClick={() => toggleFloor(floor.id)}
                                  className="p-0.5 rounded text-slate-400 hover:text-slate-600"
                                >
                                  {isFloorOpen ? (
                                    <ChevronDown className="h-3.5 w-3.5" />
                                  ) : (
                                    <ChevronRight className="h-3.5 w-3.5" />
                                  )}
                                </button>
                                <Layers className="h-3.5 w-3.5 text-indigo-600 shrink-0" />
                                <span className="text-xs font-semibold text-slate-800">
                                  {floor.name} (Tier {floor.floor_number})
                                </span>
                                <Badge variant="neutral" size="sm">
                                  {Number(floor.capacity).toLocaleString()} {floor.capacity_unit}
                                </Badge>
                              </div>

                              <div className="flex items-center gap-1.5">
                                {canEdit && (
                                  <>
                                    <Button
                                      variant="ghost"
                                      size="sm"
                                      leftIcon={<Plus className="h-3 w-3" />}
                                      onClick={() => onAddSlot(floor.id, floor.capacity_unit)}
                                      className="text-[11px] h-6 px-1.5"
                                    >
                                      Add Slot
                                    </Button>
                                    <button
                                      onClick={() =>
                                        onEditFloor({
                                          id: floor.id,
                                          organization_id: tree.organization_id,
                                          chamber_id: chamber.id,
                                          name: floor.name,
                                          floor_number: floor.floor_number,
                                          capacity: floor.capacity,
                                          capacity_unit: floor.capacity_unit,
                                          created_at: '',
                                          updated_at: '',
                                        })
                                      }
                                      className="p-1 rounded text-slate-400 hover:text-slate-700 hover:bg-slate-200/50"
                                      title="Edit Floor"
                                    >
                                      <Edit2 className="h-3 w-3" />
                                    </button>
                                    <button
                                      onClick={() =>
                                        setDeleteTarget({
                                          type: 'floor',
                                          id: floor.id,
                                          name: floor.name,
                                        })
                                      }
                                      className="p-1 rounded text-slate-400 hover:text-rose-600 hover:bg-rose-50"
                                      title="Delete Floor"
                                    >
                                      <Trash2 className="h-3 w-3" />
                                    </button>
                                  </>
                                )}
                              </div>
                            </div>

                            {/* Floor Content: Storage Slots Grid */}
                            {isFloorOpen && (
                              <div className="p-3">
                                {floor.slots.length === 0 ? (
                                  <p className="text-[11px] text-slate-400 italic pl-5">
                                    No slots configured on this floor.
                                  </p>
                                ) : (
                                  <div className="grid grid-cols-2 sm:grid-cols-3 md:grid-cols-4 lg:grid-cols-6 gap-2">
                                    {floor.slots.map((slot: StorageSlotTree) => (
                                      <div
                                        key={slot.id}
                                        className="p-2.5 rounded-lg border border-slate-200 bg-white shadow-2xs hover:border-slate-300 transition-colors flex flex-col justify-between"
                                      >
                                        <div className="flex items-start justify-between gap-1 mb-1.5">
                                          <div className="flex items-center gap-1 min-w-0">
                                            <Box className="h-3.5 w-3.5 text-slate-400 shrink-0" />
                                            <span className="text-xs font-bold text-slate-800 truncate" title={slot.name}>
                                              {slot.code}
                                            </span>
                                          </div>
                                          {canEdit && (
                                            <div className="flex items-center shrink-0">
                                              <button
                                                onClick={() =>
                                                  onEditSlot({
                                                    id: slot.id,
                                                    organization_id: tree.organization_id,
                                                    floor_id: floor.id,
                                                    name: slot.name,
                                                    code: slot.code,
                                                    capacity: slot.capacity,
                                                    capacity_unit: slot.capacity_unit,
                                                    status: slot.status,
                                                    created_at: '',
                                                    updated_at: '',
                                                  })
                                                }
                                                className="p-0.5 text-slate-400 hover:text-slate-700"
                                                title="Edit Slot"
                                              >
                                                <Edit2 className="h-3 w-3" />
                                              </button>
                                              <button
                                                onClick={() =>
                                                  setDeleteTarget({
                                                    type: 'slot',
                                                    id: slot.id,
                                                    name: slot.code,
                                                  })
                                                }
                                                className="p-0.5 text-slate-400 hover:text-rose-600"
                                                title="Delete Slot"
                                              >
                                                <Trash2 className="h-3 w-3" />
                                              </button>
                                            </div>
                                          )}
                                        </div>

                                        <div className="text-[11px] text-slate-500 mb-2 truncate">
                                          {Number(slot.capacity).toLocaleString()} {slot.capacity_unit}
                                        </div>

                                        <div>{getSlotStatusBadge(slot.status)}</div>
                                      </div>
                                    ))}
                                  </div>
                                )}
                              </div>
                            )}
                          </div>
                        );
                      })
                    )}
                  </div>
                )}
              </div>
            );
          })}
        </div>
      )}

      {/* Delete Confirmation Dialog */}
      <ConfirmDialog
        isOpen={!!deleteTarget}
        onClose={() => setDeleteTarget(null)}
        onConfirm={handleDeleteConfirm}
        title={`Delete ${deleteTarget?.type.toUpperCase()}?`}
        message={`Are you sure you want to delete ${deleteTarget?.name}? This action cannot be undone and will fail if active sub-resources or stock exist.`}
        confirmLabel="Yes, Delete"
        variant="danger"
      />
    </div>
  );
};

