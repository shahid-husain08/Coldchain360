import React from 'react';
import { Layers, Warehouse, AlertTriangle, CheckCircle2, Clock, ShieldAlert } from 'lucide-react';
import { UnitCapacityBreakdown, SlotStatusBreakdown } from '../../types/dashboard';
import { Badge } from '../common/Badge';
import { getUtilizationTier, formatQuantity, formatPercent, getUnitLabel } from './dashboardUtils';

interface FacilityOverviewCardsProps {
  capacity: UnitCapacityBreakdown[];
  slotStatuses: SlotStatusBreakdown;
  overCapacitySlotsCount: number;
}

export const FacilityOverviewCards: React.FC<FacilityOverviewCardsProps> = ({
  capacity,
  slotStatuses,
  overCapacitySlotsCount,
}) => {
  return (
    <div className="space-y-6">
      {/* Unit-Segregated Storage Capacity Cards */}
      <div>
        <div className="flex items-center justify-between mb-3">
          <div className="flex items-center gap-2">
            <Warehouse className="w-5 h-5 text-slate-700" />
            <h2 className="text-base font-semibold text-slate-900">
              Storage Capacity by Measurement Unit
            </h2>
          </div>
          <span className="text-xs text-slate-500">
            Unsegregated unit aggregation is strictly prevented
          </span>
        </div>

        {capacity.length === 0 ? (
          <div className="bg-white rounded-xl border border-slate-200 p-6 text-center text-sm text-slate-500">
            No active storage capacity configured across facility sites.
          </div>
        ) : (
          <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-4">
            {capacity.map((cap) => {
              const occupancy = cap.occupancy_percentage ? Number(cap.occupancy_percentage) : 0;
              const tier = getUtilizationTier(occupancy);
              const available = Number(cap.available_capacity);
              const isOverCapacity = available < 0 || occupancy > 100;

              return (
                <div
                  key={cap.unit}
                  data-testid={`capacity-card-${cap.unit.toLowerCase()}`}
                  className={`bg-white rounded-xl border p-5 shadow-sm transition-all ${
                    isOverCapacity ? 'border-rose-300 ring-1 ring-rose-200' : 'border-slate-200'
                  }`}
                >
                  <div className="flex items-start justify-between">
                    <div>
                      <div className="flex items-center gap-2">
                        <span className="text-sm font-bold text-slate-900">
                          {getUnitLabel(cap.unit)}
                        </span>
                        <span className="text-[11px] font-mono px-2 py-0.5 rounded bg-slate-100 text-slate-600">
                          {cap.unit}
                        </span>
                      </div>
                      <p className="text-xs text-slate-500 mt-0.5">Segregated Nominal Capacity</p>
                    </div>
                    <Badge variant={tier.variant} size="sm">
                      {tier.label} ({formatPercent(occupancy)})
                    </Badge>
                  </div>

                  {/* Utilization Progress Bar */}
                  <div className="mt-4">
                    <div className="flex justify-between text-xs mb-1.5 font-medium">
                      <span className="text-slate-600">Storage Utilization</span>
                      <span className={isOverCapacity ? 'text-rose-600 font-bold' : 'text-slate-900'}>
                        {formatPercent(occupancy)}
                      </span>
                    </div>
                    <div className="w-full bg-slate-100 rounded-full h-2.5 overflow-hidden">
                      <div
                        className={`h-2.5 rounded-full transition-all duration-500 ${tier.barColorClass}`}
                        style={{ width: `${Math.min(occupancy, 100)}%` }}
                      />
                    </div>
                  </div>

                  {/* Metric Grid */}
                  <div className="grid grid-cols-2 gap-3 mt-4 pt-3 border-t border-slate-100 text-xs">
                    <div>
                      <span className="text-slate-500 block">Nominal Capacity</span>
                      <span className="font-semibold text-slate-800 text-sm">
                        {formatQuantity(cap.nominal_capacity)}
                      </span>
                    </div>
                    <div>
                      <span className="text-slate-500 block">Physical Stock</span>
                      <span className="font-semibold text-slate-900 text-sm">
                        {formatQuantity(cap.physical_stock)}
                      </span>
                    </div>
                    <div>
                      <span className="text-slate-500 block">Active Reserved</span>
                      <span className="font-semibold text-slate-700">
                        {formatQuantity(cap.active_reservations)}
                      </span>
                    </div>
                    <div>
                      <span className="text-slate-500 block">Available Space</span>
                      <span
                        className={`font-semibold ${
                          available < 0 ? 'text-rose-600 font-bold' : 'text-emerald-700'
                        }`}
                      >
                        {available < 0 ? `- ${formatQuantity(Math.abs(available))}` : formatQuantity(available)}
                      </span>
                    </div>
                  </div>

                  {/* Explicit Overcapacity Warning */}
                  {isOverCapacity && (
                    <div className="mt-3 flex items-center gap-1.5 text-xs text-rose-700 bg-rose-50 px-2.5 py-1.5 rounded-lg border border-rose-200">
                      <AlertTriangle className="w-4 h-4 shrink-0 text-rose-600" />
                      <span>
                        Overcapacity by {formatQuantity(Math.abs(available))} {getUnitLabel(cap.unit)}
                      </span>
                    </div>
                  )}
                </div>
              );
            })}
          </div>
        )}
      </div>

      {/* Storage Slot Operational Status Breakdown */}
      <div className="bg-white rounded-xl border border-slate-200 p-5 shadow-sm">
        <div className="flex flex-col sm:flex-row sm:items-center justify-between pb-4 mb-4 border-b border-slate-100 gap-2">
          <div className="flex items-center gap-2">
            <Layers className="w-5 h-5 text-indigo-600" />
            <div>
              <h3 className="text-sm font-semibold text-slate-900">Storage Slot Status Breakdown</h3>
              <p className="text-xs text-slate-500">Operational readiness of physical warehouse slots</p>
            </div>
          </div>
          {overCapacitySlotsCount > 0 && (
            <div className="inline-flex items-center gap-1.5 px-3 py-1 rounded-full bg-rose-50 border border-rose-200 text-rose-700 text-xs font-semibold">
              <ShieldAlert className="w-3.5 h-3.5 text-rose-600" />
              <span>{overCapacitySlotsCount} Overcapacity Slots Detected</span>
            </div>
          )}
        </div>

        <div className="grid grid-cols-2 sm:grid-cols-3 md:grid-cols-6 gap-3">
          <div data-testid="status-total-slots" className="p-3 rounded-lg bg-slate-50 border border-slate-200">
            <span className="text-[11px] font-medium text-slate-500 block uppercase tracking-wider">
              Total Slots
            </span>
            <span className="text-lg font-bold text-slate-900 mt-1 block">
              {slotStatuses.total_slots}
            </span>
          </div>

          <div data-testid="status-available-slots" className="p-3 rounded-lg bg-emerald-50 border border-emerald-200">
            <div className="flex items-center justify-between">
              <span className="text-[11px] font-medium text-emerald-800 uppercase tracking-wider">
                Available
              </span>
              <CheckCircle2 className="w-3.5 h-3.5 text-emerald-600" />
            </div>
            <span className="text-lg font-bold text-emerald-900 mt-1 block">
              {slotStatuses.available_slots}
            </span>
          </div>

          <div data-testid="status-partial-slots" className="p-3 rounded-lg bg-blue-50 border border-blue-200">
            <div className="flex items-center justify-between">
              <span className="text-[11px] font-medium text-blue-800 uppercase tracking-wider">
                Partial
              </span>
              <Clock className="w-3.5 h-3.5 text-blue-600" />
            </div>
            <span className="text-lg font-bold text-blue-900 mt-1 block">
              {slotStatuses.partial_slots}
            </span>
          </div>

          <div data-testid="status-occupied-slots" className="p-3 rounded-lg bg-indigo-50 border border-indigo-200">
            <span className="text-[11px] font-medium text-indigo-800 block uppercase tracking-wider">
              Occupied
            </span>
            <span className="text-lg font-bold text-indigo-900 mt-1 block">
              {slotStatuses.occupied_slots}
            </span>
          </div>

          <div data-testid="status-reserved-slots" className="p-3 rounded-lg bg-amber-50 border border-amber-200">
            <span className="text-[11px] font-medium text-amber-800 block uppercase tracking-wider">
              Reserved
            </span>
            <span className="text-lg font-bold text-amber-900 mt-1 block">
              {slotStatuses.reserved_slots}
            </span>
          </div>

          <div data-testid="status-maintenance-slots" className="p-3 rounded-lg bg-slate-100 border border-slate-200">
            <span className="text-[11px] font-medium text-slate-600 block uppercase tracking-wider">
              Maint / Inactive
            </span>
            <span className="text-lg font-bold text-slate-700 mt-1 block">
              {slotStatuses.maintenance_slots + slotStatuses.inactive_slots}
            </span>
          </div>
        </div>
      </div>
    </div>
  );
};
