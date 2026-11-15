import React from 'react';
import { Package, Boxes, Layers, CheckCircle2, ShieldAlert } from 'lucide-react';
import { InventorySummaryResponse } from '../../types/inventory';
import { formatDecimal } from '../../utils/decimal';

interface InventoryOverviewCardsProps {
  summary?: InventorySummaryResponse;
  isLoading?: boolean;
}

export const InventoryOverviewCards: React.FC<InventoryOverviewCardsProps> = ({
  summary,
  isLoading,
}) => {
  if (isLoading) {
    return (
      <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-4 gap-4">
        {[1, 2, 3, 4].map((i) => (
          <div
            key={i}
            className="bg-white p-5 rounded-2xl border border-slate-200 shadow-sm animate-pulse h-32"
          >
            <div className="h-4 bg-slate-200 rounded w-1/3 mb-4"></div>
            <div className="h-8 bg-slate-200 rounded w-1/2"></div>
          </div>
        ))}
      </div>
    );
  }

  if (!summary) {
    return null;
  }

  const primaryUnit = summary.unit || 'BAGS';
  const totalPhysical = formatDecimal(summary.total_physical_quantity);
  const totalCapacity = formatDecimal(summary.total_capacity);
  const totalReservations = formatDecimal(summary.total_active_reservations);
  const totalAvailable = formatDecimal(summary.total_available_capacity);

  const isAvailableNegative = Number(summary.total_available_capacity) < 0;

  return (
    <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-4 gap-4">
      {/* Card 1: Physical Produce Stock */}
      <div className="bg-white p-5 rounded-2xl border border-slate-200/80 shadow-sm flex flex-col justify-between">
        <div className="flex items-center justify-between">
          <span className="text-xs font-semibold text-slate-500 uppercase tracking-wider">
            Total Physical Stock
          </span>
          <div className="p-2 rounded-xl bg-emerald-50 text-emerald-600 border border-emerald-100">
            <Package className="h-4 w-4" />
          </div>
        </div>
        <div className="mt-3">
          <div className="flex items-baseline gap-2">
            <span className="text-2xl font-bold font-mono tracking-tight text-slate-900">
              {totalPhysical}
            </span>
            <span className="text-xs font-semibold text-slate-500">{primaryUnit}</span>
          </div>
          <p className="text-[11px] text-slate-500 mt-1">
            Verified produce currently resting on warehouse racks
          </p>
        </div>
      </div>

      {/* Card 2: Total Batches & Status Breakdown */}
      <div className="bg-white p-5 rounded-2xl border border-slate-200/80 shadow-sm flex flex-col justify-between">
        <div className="flex items-center justify-between">
          <span className="text-xs font-semibold text-slate-500 uppercase tracking-wider">
            Produce Batches
          </span>
          <div className="p-2 rounded-xl bg-indigo-50 text-indigo-600 border border-indigo-100">
            <Boxes className="h-4 w-4" />
          </div>
        </div>
        <div className="mt-3">
          <div className="flex items-baseline gap-2">
            <span className="text-2xl font-bold font-mono tracking-tight text-slate-900">
              {summary.total_batches}
            </span>
            <span className="text-xs font-semibold text-slate-500">Lots</span>
          </div>
          <div className="flex items-center gap-1.5 mt-2 flex-wrap">
            <span className="inline-flex items-center px-1.5 py-0.5 rounded text-[10px] font-medium bg-emerald-50 text-emerald-700 border border-emerald-200">
              {summary.active_batches} Active
            </span>
            {summary.quarantined_batches > 0 && (
              <span className="inline-flex items-center px-1.5 py-0.5 rounded text-[10px] font-medium bg-amber-50 text-amber-700 border border-amber-200">
                {summary.quarantined_batches} Quarantine
              </span>
            )}
            {summary.damaged_batches > 0 && (
              <span className="inline-flex items-center px-1.5 py-0.5 rounded text-[10px] font-medium bg-rose-50 text-rose-700 border border-rose-200">
                {summary.damaged_batches} Damaged
              </span>
            )}
            {summary.depleted_batches > 0 && (
              <span className="inline-flex items-center px-1.5 py-0.5 rounded text-[10px] font-medium bg-slate-100 text-slate-600 border border-slate-200">
                {summary.depleted_batches} Depleted
              </span>
            )}
          </div>
        </div>
      </div>

      {/* Card 3: Storage Capacity Accounting */}
      <div className="bg-white p-5 rounded-2xl border border-slate-200/80 shadow-sm flex flex-col justify-between">
        <div className="flex items-center justify-between">
          <span className="text-xs font-semibold text-slate-500 uppercase tracking-wider">
            Nominal Capacity
          </span>
          <div className="p-2 rounded-xl bg-sky-50 text-sky-600 border border-sky-100">
            <Layers className="h-4 w-4" />
          </div>
        </div>
        <div className="mt-3">
          <div className="flex items-baseline gap-2">
            <span className="text-2xl font-bold font-mono tracking-tight text-slate-900">
              {totalCapacity}
            </span>
            <span className="text-xs font-semibold text-slate-500">{primaryUnit}</span>
          </div>
          <div className="flex items-center justify-between text-[11px] text-slate-500 mt-2 pt-2 border-t border-slate-100">
            <span>Inward Reservations:</span>
            <span className="font-mono font-medium text-amber-600">
              {totalReservations} {primaryUnit}
            </span>
          </div>
        </div>
      </div>

      {/* Card 4: Available Capacity */}
      <div
        className={`bg-white p-5 rounded-2xl border shadow-sm flex flex-col justify-between ${
          isAvailableNegative
            ? 'border-rose-300 bg-rose-50/20'
            : 'border-slate-200/80'
        }`}
      >
        <div className="flex items-center justify-between">
          <span className="text-xs font-semibold text-slate-500 uppercase tracking-wider">
            Available Capacity
          </span>
          <div
            className={`p-2 rounded-xl border ${
              isAvailableNegative
                ? 'bg-rose-100 text-rose-700 border-rose-200'
                : 'bg-emerald-50 text-emerald-600 border-emerald-100'
            }`}
          >
            {isAvailableNegative ? (
              <ShieldAlert className="h-4 w-4" />
            ) : (
              <CheckCircle2 className="h-4 w-4" />
            )}
          </div>
        </div>
        <div className="mt-3">
          <div className="flex items-baseline gap-2">
            <span
              className={`text-2xl font-bold font-mono tracking-tight ${
                isAvailableNegative ? 'text-rose-600' : 'text-slate-900'
              }`}
            >
              {totalAvailable}
            </span>
            <span className="text-xs font-semibold text-slate-500">{primaryUnit}</span>
          </div>
          <p className="text-[11px] text-slate-500 mt-1">
            {isAvailableNegative
              ? 'Over-capacity condition detected across facility slots'
              : 'Unallocated capacity available for new inward stock'}
          </p>
        </div>
      </div>
    </div>
  );
};
