import React, { useState, useEffect } from 'react';
import {
  Warehouse as WarehouseIcon,
  ChevronDown,
  ChevronRight,
  Layers,
  Boxes,
  AlertTriangle,
  Filter,
} from 'lucide-react';
import { useWarehouses } from '../../hooks/useWarehouses';
import { useWarehouseInventory } from '../../hooks/useInventory';
import {
  SlotInventoryResponse,
  SlotStatus,
} from '../../types/inventory';
import { SlotBatchBreakdownDialog } from './SlotBatchBreakdownDialog';
import { LoadingSpinner } from '../common/LoadingSpinner';
import { ErrorAlert } from '../common/ErrorAlert';
import { EmptyState } from '../common/EmptyState';
import { Select } from '../common/Select';
import { formatDecimal } from '../../utils/decimal';

export interface WarehouseSlotExplorerProps {
  onInitiateTransfer?: (params: { warehouseId?: string; slotId?: string; batchId?: string }) => void;
}

export const WarehouseSlotExplorer: React.FC<WarehouseSlotExplorerProps> = ({ onInitiateTransfer }) => {
  const { data: warehouses, isLoading: loadingWarehouses, error: whError } = useWarehouses(true);

  const [selectedWarehouseId, setSelectedWarehouseId] = useState<string>('');
  const [selectedSlotData, setSelectedSlotData] = useState<{
    slot: SlotInventoryResponse;
    chamberName: string;
    floorName: string;
    warehouseName: string;
  } | null>(null);

  const [statusFilter, setStatusFilter] = useState<string>('ALL');
  const [expandedChambers, setExpandedChambers] = useState<Record<string, boolean>>({});

  // Auto-select first warehouse
  useEffect(() => {
    if (warehouses && warehouses.length > 0 && !selectedWarehouseId) {
      setSelectedWarehouseId(warehouses[0].id);
    }
  }, [warehouses, selectedWarehouseId]);

  const {
    data: warehouseTree,
    isLoading: loadingTree,
    error: treeError,
  } = useWarehouseInventory(selectedWarehouseId);

  // Initialize chamber expanded states when tree loads
  useEffect(() => {
    if (warehouseTree && warehouseTree.chambers) {
      const initial: Record<string, boolean> = {};
      warehouseTree.chambers.forEach((ch) => {
        initial[ch.chamber_id] = true; // Expand all by default for immediate visibility
      });
      setExpandedChambers(initial);
    }
  }, [warehouseTree]);

  const toggleChamber = (chamberId: string) => {
    setExpandedChambers((prev) => ({
      ...prev,
      [chamberId]: !prev[chamberId],
    }));
  };

  const getSlotStatusBadge = (status: SlotStatus) => {
    switch (status) {
      case 'AVAILABLE':
        return <span className="px-1.5 py-0.5 rounded text-[10px] font-semibold bg-emerald-100 text-emerald-800">Available</span>;
      case 'PARTIAL':
        return <span className="px-1.5 py-0.5 rounded text-[10px] font-semibold bg-sky-100 text-sky-800">Partial</span>;
      case 'OCCUPIED':
        return <span className="px-1.5 py-0.5 rounded text-[10px] font-semibold bg-amber-100 text-amber-800">Occupied</span>;
      case 'RESERVED':
        return <span className="px-1.5 py-0.5 rounded text-[10px] font-semibold bg-indigo-100 text-indigo-800">Reserved</span>;
      case 'MAINTENANCE':
        return <span className="px-1.5 py-0.5 rounded text-[10px] font-semibold bg-rose-100 text-rose-800">Maint.</span>;
      case 'INACTIVE':
        return <span className="px-1.5 py-0.5 rounded text-[10px] font-semibold bg-slate-200 text-slate-700">Inactive</span>;
      default:
        return <span className="px-1.5 py-0.5 rounded text-[10px] font-semibold bg-slate-100 text-slate-600">{status}</span>;
    }
  };

  if (loadingWarehouses) {
    return (
      <div className="py-16 flex justify-center">
        <LoadingSpinner size="lg" message="Loading warehouse facilities..." />
      </div>
    );
  }

  if (whError || !warehouses || warehouses.length === 0) {
    return (
      <EmptyState
        title="No Warehouses Found"
        description="Configure at least one active warehouse facility to inspect storage slot occupancy."
      />
    );
  }

  const warehouseOptions = warehouses.map((wh) => ({
    value: wh.id,
    label: `${wh.name} (${wh.code})`,
  }));

  return (
    <div className="space-y-6">
      {/* Top Filter & Facility Bar */}
      <div className="bg-white p-4 rounded-2xl border border-slate-200/80 shadow-sm flex flex-wrap items-center justify-between gap-4">
        <div className="flex items-center gap-3 flex-1 min-w-[260px] max-w-md">
          <WarehouseIcon className="h-5 w-5 text-emerald-600 shrink-0" />
          <div className="flex-1">
            <label className="block text-[11px] font-semibold uppercase tracking-wider text-slate-500 mb-1">
              Select Facility
            </label>
            <Select
              options={warehouseOptions}
              value={selectedWarehouseId}
              onChange={(e) => setSelectedWarehouseId(e.target.value)}
            />
          </div>
        </div>

        {/* Slot Operational Status Filter */}
        <div className="flex items-center gap-2">
          <Filter className="h-4 w-4 text-slate-400 shrink-0" />
          <span className="text-xs font-medium text-slate-600">Filter Slots:</span>
          <select
            value={statusFilter}
            onChange={(e) => setStatusFilter(e.target.value)}
            className="text-xs font-medium bg-slate-50 border border-slate-200 rounded-lg px-2.5 py-1.5 text-slate-700 focus:outline-none focus:ring-1 focus:ring-emerald-500"
          >
            <option value="ALL">All Statuses</option>
            <option value="AVAILABLE">Available</option>
            <option value="PARTIAL">Partially Occupied</option>
            <option value="OCCUPIED">Fully Occupied</option>
            <option value="RESERVED">Reserved</option>
            <option value="MAINTENANCE">Maintenance</option>
          </select>
        </div>
      </div>

      {/* Facility Header Metrics */}
      {warehouseTree && (
        <div className="bg-slate-900 text-white p-5 rounded-2xl shadow-sm border border-slate-800">
          <div className="flex flex-wrap items-center justify-between gap-4 mb-4 pb-4 border-b border-slate-800">
            <div>
              <span className="text-xs font-semibold text-emerald-400 uppercase tracking-wider">
                Facility Overview
              </span>
              <h3 className="text-lg font-bold text-white tracking-tight">
                {warehouseTree.warehouse_name} ({warehouseTree.warehouse_code})
              </h3>
            </div>
            <div className="flex items-center gap-2">
              <span className="px-2.5 py-1 rounded-full text-xs font-medium bg-slate-800 text-slate-300 border border-slate-700">
                {warehouseTree.chambers.length} Cold Chambers
              </span>
            </div>
          </div>

          <div className="grid grid-cols-2 sm:grid-cols-4 gap-4">
            <div>
              <span className="text-[10px] font-bold uppercase tracking-wider text-slate-400 block mb-0.5">
                Total Capacity
              </span>
              <span className="text-lg font-bold font-mono text-white">
                {formatDecimal(warehouseTree.total_capacity)} {warehouseTree.unit}
              </span>
            </div>
            <div>
              <span className="text-[10px] font-bold uppercase tracking-wider text-slate-400 block mb-0.5">
                Physical Inventory
              </span>
              <span className="text-lg font-bold font-mono text-emerald-400">
                {formatDecimal(warehouseTree.total_physical_inventory)} {warehouseTree.unit}
              </span>
            </div>
            <div>
              <span className="text-[10px] font-bold uppercase tracking-wider text-slate-400 block mb-0.5">
                Active Reservations
              </span>
              <span className="text-lg font-bold font-mono text-amber-400">
                {formatDecimal(warehouseTree.total_active_reservations)} {warehouseTree.unit}
              </span>
            </div>
            <div>
              <span className="text-[10px] font-bold uppercase tracking-wider text-slate-400 block mb-0.5">
                Available Capacity
              </span>
              <span
                className={`text-lg font-bold font-mono ${
                  Number(warehouseTree.total_available_capacity) < 0
                    ? 'text-rose-400'
                    : 'text-sky-400'
                }`}
              >
                {formatDecimal(warehouseTree.total_available_capacity)} {warehouseTree.unit}
              </span>
            </div>
          </div>
        </div>
      )}

      {/* Main Hierarchy Tree: Chambers -> Floors -> Slots */}
      {loadingTree ? (
        <div className="py-20 flex justify-center">
          <LoadingSpinner size="lg" message="Loading facility slot hierarchy & live balances..." />
        </div>
      ) : treeError ? (
        <ErrorAlert
          title="Failed to Load Facility Tree"
          message={treeError instanceof Error ? treeError.message : 'Error retrieving slot inventory.'}
        />
      ) : !warehouseTree || warehouseTree.chambers.length === 0 ? (
        <EmptyState
          title="No Chambers Configured"
          description="This warehouse does not have any cold chambers or storage slots assigned yet."
        />
      ) : (
        <div className="space-y-4">
          {warehouseTree.chambers.map((chamber) => {
            const isExpanded = expandedChambers[chamber.chamber_id] ?? true;

            return (
              <div
                key={chamber.chamber_id}
                className="bg-white rounded-2xl border border-slate-200/80 shadow-sm overflow-hidden"
              >
                {/* Chamber Accordion Header */}
                <button
                  type="button"
                  onClick={() => toggleChamber(chamber.chamber_id)}
                  className="w-full p-4 bg-slate-50/80 hover:bg-slate-100/70 transition-colors flex items-center justify-between text-left border-b border-slate-200"
                >
                  <div className="flex items-center gap-3">
                    {isExpanded ? (
                      <ChevronDown className="h-4 w-4 text-slate-500" />
                    ) : (
                      <ChevronRight className="h-4 w-4 text-slate-500" />
                    )}
                    <div>
                      <div className="flex items-center gap-2">
                        <span className="font-bold text-slate-900 text-sm">
                          {chamber.chamber_name}
                        </span>
                        <span className="text-xs text-slate-500">
                          ({chamber.floors.length} {chamber.floors.length === 1 ? 'Floor' : 'Floors'})
                        </span>
                      </div>
                    </div>
                  </div>

                  <div className="flex items-center gap-4 text-xs">
                    <span className="text-slate-500 hidden sm:inline">
                      Capacity:{' '}
                      <strong className="text-slate-800 font-mono">
                        {formatDecimal(chamber.capacity)}
                      </strong>{' '}
                      {chamber.unit}
                    </span>
                    <span className="text-slate-500 hidden sm:inline">
                      Physical:{' '}
                      <strong className="text-emerald-700 font-mono">
                        {formatDecimal(chamber.physical_inventory)}
                      </strong>
                    </span>
                    <span className="text-slate-500 hidden md:inline">
                      Reserved:{' '}
                      <strong className="text-amber-700 font-mono">
                        {formatDecimal(chamber.active_reservations)}
                      </strong>
                    </span>
                    <span className="font-semibold text-slate-800">
                      Avail:{' '}
                      <strong
                        className={`font-mono ${
                          Number(chamber.available_capacity) < 0
                            ? 'text-rose-600'
                            : 'text-slate-900'
                        }`}
                      >
                        {formatDecimal(chamber.available_capacity)}
                      </strong>
                    </span>
                  </div>
                </button>

                {/* Chamber Content: Floors & Slot Grids */}
                {isExpanded && (
                  <div className="p-4 sm:p-6 space-y-6">
                    {chamber.floors.length === 0 ? (
                      <p className="text-xs text-slate-400 italic">No floors registered in this chamber.</p>
                    ) : (
                      chamber.floors.map((floor) => {
                        const filteredSlots = floor.slots.filter((sl) => {
                          if (statusFilter === 'ALL') return true;
                          return sl.status === statusFilter;
                        });

                        return (
                          <div key={floor.floor_id} className="space-y-3">
                            <div className="flex items-center justify-between border-b border-slate-100 pb-2">
                              <div className="flex items-center gap-2">
                                <Layers className="h-4 w-4 text-indigo-600" />
                                <span className="font-semibold text-xs text-slate-800">
                                  {floor.floor_name} (Level #{floor.floor_number})
                                </span>
                                <span className="text-[11px] text-slate-400">
                                  — {floor.slots.length} Slots
                                </span>
                              </div>
                              <div className="text-[11px] text-slate-500 font-mono">
                                Floor Capacity: {formatDecimal(floor.capacity)} {floor.unit}
                              </div>
                            </div>

                            {/* Slot Cards Grid */}
                            {filteredSlots.length === 0 ? (
                              <p className="text-xs text-slate-400 italic py-2">
                                No storage slots match filter criteria on this floor.
                              </p>
                            ) : (
                              <div className="grid grid-cols-2 sm:grid-cols-3 md:grid-cols-4 lg:grid-cols-6 gap-3">
                                {filteredSlots.map((slot) => {
                                  const capNum = Number(slot.capacity) || 1;
                                  const physNum = Number(slot.physical_inventory) || 0;
                                  const resNum = Number(slot.active_reservations) || 0;
                                  const usedPercent = Math.min(
                                    100,
                                    Math.round(((physNum + resNum) / capNum) * 100)
                                  );

                                  const isOver = slot.is_over_capacity || Number(slot.available_capacity) < 0;

                                  return (
                                    <div
                                      key={slot.slot_id}
                                      onClick={() =>
                                        setSelectedSlotData({
                                          slot,
                                          chamberName: chamber.chamber_name,
                                          floorName: floor.floor_name,
                                          warehouseName: warehouseTree.warehouse_name,
                                        })
                                      }
                                      className={`p-3 rounded-xl border transition-all cursor-pointer select-none flex flex-col justify-between hover:shadow-md ${
                                        isOver
                                          ? 'bg-rose-50/50 border-rose-300 hover:border-rose-400'
                                          : slot.status === 'OCCUPIED'
                                          ? 'bg-amber-50/30 border-amber-200 hover:border-amber-300'
                                          : slot.status === 'AVAILABLE'
                                          ? 'bg-white border-slate-200/80 hover:border-emerald-300'
                                          : 'bg-white border-slate-200/80 hover:border-slate-300'
                                      }`}
                                    >
                                      <div>
                                        <div className="flex items-center justify-between mb-1">
                                          <span className="font-mono font-bold text-xs text-slate-900">
                                            {slot.slot_code}
                                          </span>
                                          {getSlotStatusBadge(slot.status)}
                                        </div>

                                        {/* Capacity Progress Bar */}
                                        <div className="w-full bg-slate-100 rounded-full h-1.5 my-2 overflow-hidden flex">
                                          <div
                                            className="bg-emerald-500 h-1.5 transition-all"
                                            style={{
                                              width: `${Math.min(100, (physNum / capNum) * 100)}%`,
                                            }}
                                            title={`Physical: ${physNum} ${slot.unit}`}
                                          />
                                          <div
                                            className="bg-amber-400 h-1.5 transition-all"
                                            style={{
                                              width: `${Math.min(
                                                100 - (physNum / capNum) * 100,
                                                (resNum / capNum) * 100
                                              )}%`,
                                            }}
                                            title={`Reserved: ${resNum} ${slot.unit}`}
                                          />
                                        </div>

                                        <div className="flex items-center justify-between text-[10px] text-slate-500 font-mono">
                                          <span>
                                            {formatDecimal(slot.physical_inventory)} / {formatDecimal(slot.capacity)}
                                          </span>
                                          <span className="font-semibold">{usedPercent}%</span>
                                        </div>
                                      </div>

                                      <div className="mt-2 pt-2 border-t border-slate-100 flex items-center justify-between text-[10px]">
                                        <span className="text-slate-500 flex items-center gap-1">
                                          <Boxes className="h-3 w-3 text-emerald-600" />
                                          <span>{slot.batches.length} {slot.batches.length === 1 ? 'Lot' : 'Lots'}</span>
                                        </span>
                                        {isOver && (
                                          <span className="text-rose-600 font-bold flex items-center gap-0.5" title="Over-capacity">
                                            <AlertTriangle className="h-3 w-3" />
                                            Over
                                          </span>
                                        )}
                                      </div>
                                    </div>
                                  );
                                })}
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

      {/* Slot Batch Detail Breakdown Dialog */}
      <SlotBatchBreakdownDialog
        isOpen={Boolean(selectedSlotData)}
        onClose={() => setSelectedSlotData(null)}
        slot={selectedSlotData?.slot || null}
        chamberName={selectedSlotData?.chamberName}
        floorName={selectedSlotData?.floorName}
        warehouseName={selectedSlotData?.warehouseName}
        warehouseId={selectedWarehouseId}
        onInitiateTransfer={
          onInitiateTransfer
            ? (batchId, slotId, whId) =>
                onInitiateTransfer({
                  warehouseId: whId || selectedWarehouseId,
                  slotId,
                  batchId,
                })
            : undefined
        }
      />
    </div>
  );
};
