import React from 'react';
import { useNavigate } from 'react-router-dom';
import { Building2, ArrowUpRight, AlertCircle } from 'lucide-react';
import { WarehouseOverviewItem } from '../../types/dashboard';
import { Badge } from '../common/Badge';
import { Button } from '../common/Button';
import { getUtilizationTier, formatQuantity, formatPercent, getUnitLabel } from './dashboardUtils';

interface WarehouseOccupancySectionProps {
  warehouses: WarehouseOverviewItem[];
}

export const WarehouseOccupancySection: React.FC<WarehouseOccupancySectionProps> = ({ warehouses }) => {
  const navigate = useNavigate();

  return (
    <div className="space-y-4">
      <div className="flex items-center justify-between">
        <div className="flex items-center gap-2">
          <Building2 className="w-5 h-5 text-slate-700" />
          <h2 className="text-base font-semibold text-slate-900">
            Warehouse Comparative Occupancy
          </h2>
        </div>
        <span className="text-xs text-slate-500">
          {warehouses.length} facility {warehouses.length === 1 ? 'site' : 'sites'} monitored
        </span>
      </div>

      {warehouses.length === 0 ? (
        <div className="bg-white rounded-xl border border-slate-200 p-6 text-center text-sm text-slate-500">
          No warehouses found for this organization.
        </div>
      ) : (
        <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
          {warehouses.map((wh) => {
            const hasOverCapacity = wh.over_capacity_slots_count > 0;

            return (
              <div
                key={wh.warehouse_id}
                data-testid={`warehouse-card-${wh.warehouse_code.toLowerCase()}`}
                className={`bg-white rounded-xl border p-5 shadow-sm transition-all hover:border-slate-300 ${
                  hasOverCapacity ? 'border-amber-300' : 'border-slate-200'
                }`}
              >
                {/* Warehouse Header */}
                <div className="flex items-start justify-between pb-3 border-b border-slate-100">
                  <div>
                    <div className="flex items-center gap-2">
                      <h3 className="font-semibold text-slate-900 text-sm">{wh.warehouse_name}</h3>
                      <span className="text-xs font-mono px-2 py-0.5 rounded bg-slate-100 text-slate-600">
                        {wh.warehouse_code}
                      </span>
                    </div>
                    <div className="flex items-center gap-3 text-xs text-slate-500 mt-1.5">
                      <span>{wh.total_chambers} Chambers</span>
                      <span>&bull;</span>
                      <span>{wh.total_floors} Floors</span>
                      <span>&bull;</span>
                      <span>{wh.slot_statuses.total_slots} Slots</span>
                    </div>
                  </div>

                  <div className="flex items-center gap-2">
                    <Badge variant={wh.is_active ? 'success' : 'neutral'} size="sm">
                      {wh.is_active ? 'Active' : 'Inactive'}
                    </Badge>
                    <Button
                      variant="ghost"
                      size="sm"
                      className="text-xs h-7 px-2"
                      rightIcon={<ArrowUpRight className="w-3.5 h-3.5" />}
                      onClick={() => navigate(`/inventory?warehouseId=${wh.warehouse_id}`)}
                    >
                      Inventory
                    </Button>
                  </div>
                </div>

                {/* Overcapacity alert banner */}
                {hasOverCapacity && (
                  <div className="mt-3 flex items-center gap-2 text-xs text-amber-800 bg-amber-50 px-3 py-1.5 rounded-lg border border-amber-200">
                    <AlertCircle className="w-4 h-4 text-amber-600 shrink-0" />
                    <span>{wh.over_capacity_slots_count} slots exceed nominal capacity threshold</span>
                  </div>
                )}

                {/* Capacity by Unit Meters */}
                <div className="mt-4 space-y-3">
                  <h4 className="text-xs font-medium text-slate-700 uppercase tracking-wider">
                    Unit Utilization Meters
                  </h4>
                  {wh.capacity.length === 0 ? (
                    <p className="text-xs text-slate-400 italic">No capacity metrics recorded</p>
                  ) : (
                    wh.capacity.map((cap) => {
                      const occupancy = cap.occupancy_percentage ? Number(cap.occupancy_percentage) : 0;
                      const tier = getUtilizationTier(occupancy);
                      const available = Number(cap.available_capacity);

                      return (
                        <div key={cap.unit} className="p-2.5 rounded-lg bg-slate-50 border border-slate-100 text-xs">
                          <div className="flex justify-between items-center mb-1">
                            <span className="font-semibold text-slate-800">
                              {getUnitLabel(cap.unit)} ({cap.unit})
                            </span>
                            <div className="flex items-center gap-2">
                              <span className="font-mono text-slate-600">
                                {formatQuantity(cap.physical_stock)} / {formatQuantity(cap.nominal_capacity)}
                              </span>
                              <Badge variant={tier.variant} size="sm">
                                {tier.label} ({formatPercent(occupancy)})
                              </Badge>
                            </div>
                          </div>
                          <div className="w-full bg-slate-200 rounded-full h-2 overflow-hidden mt-1.5">
                            <div
                              className={`h-2 rounded-full transition-all duration-300 ${tier.barColorClass}`}
                              style={{ width: `${Math.min(occupancy, 100)}%` }}
                            />
                          </div>
                          <div className="flex justify-between items-center mt-1.5 text-[11px] text-slate-500">
                            <span>Reserved: {formatQuantity(cap.active_reservations)}</span>
                            <span className={available < 0 ? 'text-rose-600 font-semibold' : 'text-emerald-700'}>
                              Available: {available < 0 ? `- ${formatQuantity(Math.abs(available))}` : formatQuantity(available)}
                            </span>
                          </div>
                        </div>
                      );
                    })
                  )}
                </div>

                {/* Slot Status Mini Breakdown */}
                <div className="grid grid-cols-4 gap-2 mt-4 pt-3 border-t border-slate-100 text-center text-xs">
                  <div className="bg-emerald-50/60 p-1.5 rounded">
                    <span className="text-[10px] text-emerald-800 block">Available</span>
                    <span className="font-semibold text-emerald-900">{wh.slot_statuses.available_slots}</span>
                  </div>
                  <div className="bg-blue-50/60 p-1.5 rounded">
                    <span className="text-[10px] text-blue-800 block">Partial</span>
                    <span className="font-semibold text-blue-900">{wh.slot_statuses.partial_slots}</span>
                  </div>
                  <div className="bg-indigo-50/60 p-1.5 rounded">
                    <span className="text-[10px] text-indigo-800 block">Occupied</span>
                    <span className="font-semibold text-indigo-900">{wh.slot_statuses.occupied_slots}</span>
                  </div>
                  <div className="bg-slate-100 p-1.5 rounded">
                    <span className="text-[10px] text-slate-600 block">Other</span>
                    <span className="font-semibold text-slate-700">
                      {wh.slot_statuses.reserved_slots + wh.slot_statuses.maintenance_slots + wh.slot_statuses.inactive_slots}
                    </span>
                  </div>
                </div>
              </div>
            );
          })}
        </div>
      )}
    </div>
  );
};
