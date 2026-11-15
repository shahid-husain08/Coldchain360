import React from 'react';
import { useNavigate } from 'react-router-dom';
import { ArrowUpRight, Truck, PackageCheck, ClipboardCheck } from 'lucide-react';
import { ThroughputSummary } from '../../types/dashboard';
import { Button } from '../common/Button';
import { formatQuantity, getUnitLabel } from './dashboardUtils';

interface OutwardOperationsSectionProps {
  throughputToday: ThroughputSummary;
  confirmedOrdersCount: number;
  pickingCount: number;
  vehiclesAtGateCount: number;
}

export const OutwardOperationsSection: React.FC<OutwardOperationsSectionProps> = ({
  throughputToday,
  confirmedOrdersCount,
  pickingCount,
  vehiclesAtGateCount,
}) => {
  const navigate = useNavigate();

  return (
    <div className="bg-white rounded-xl border border-slate-200 p-5 shadow-sm space-y-4">
      {/* Header */}
      <div className="flex flex-col sm:flex-row sm:items-center justify-between pb-3 border-b border-slate-100 gap-2">
        <div className="flex items-center gap-2">
          <ArrowUpRight className="w-5 h-5 text-blue-600" />
          <div>
            <h2 className="text-base font-semibold text-slate-900">
              Outward Fulfillment & Gate Logistics
            </h2>
            <p className="text-xs text-slate-500">Pick list queues, dispatch clearance, and gate passes</p>
          </div>
        </div>
        <Button
          variant="secondary"
          size="sm"
          className="text-xs"
          onClick={() => navigate('/outward')}
        >
          Outward Orders
        </Button>
      </div>

      {/* Outward Throughput Today */}
      <div className="bg-slate-50 rounded-lg p-3.5 border border-slate-200 space-y-2">
        <div className="flex items-center justify-between">
          <span className="text-xs font-semibold text-slate-700 uppercase tracking-wider">
            Today's Dispatch Throughput
          </span>
          <span className="text-xs font-medium text-blue-700 bg-blue-50 px-2 py-0.5 rounded border border-blue-200">
            {throughputToday.net_outward.count} Net Dispatches
          </span>
        </div>

        <div className="grid grid-cols-1 sm:grid-cols-3 gap-2 pt-1">
          <div className="bg-white p-2.5 rounded border border-slate-200">
            <span className="text-[11px] text-slate-500 block">Gross Outward</span>
            <span className="text-base font-bold text-slate-900 block">
              {formatQuantity(throughputToday.gross_outward.total_weight_kg)} kg
            </span>
            <span className="text-[10px] text-slate-400">
              {throughputToday.gross_outward.count} shipments
            </span>
          </div>

          <div className="bg-white p-2.5 rounded border border-slate-200">
            <span className="text-[11px] text-slate-500 block">Dock Returns</span>
            <span className="text-base font-bold text-slate-700 block">
              {formatQuantity(throughputToday.returns.total_weight_kg)} kg
            </span>
            <span className="text-[10px] text-slate-400">
              {throughputToday.returns.count} returned
            </span>
          </div>

          <div className="bg-white p-2.5 rounded border border-blue-200">
            <span className="text-[11px] text-blue-700 font-medium block">Net Dispatched</span>
            <span className="text-base font-bold text-blue-900 block">
              {formatQuantity(throughputToday.net_outward.total_weight_kg)} kg
            </span>
            <span className="text-[10px] text-blue-600">
              {throughputToday.net_outward.count} completed
            </span>
          </div>
        </div>

        {throughputToday.net_outward.quantities.length > 0 && (
          <div className="flex flex-wrap gap-2 pt-2 border-t border-slate-200/70">
            {throughputToday.net_outward.quantities.map((q) => (
              <span
                key={q.unit}
                className="text-xs bg-white px-2 py-1 rounded border border-slate-200 text-slate-700 font-medium"
              >
                {formatQuantity(q.quantity)} {getUnitLabel(q.unit)}
              </span>
            ))}
          </div>
        )}
      </div>

      {/* Outward Bottleneck Queues */}
      <div>
        <h3 className="text-xs font-semibold text-slate-700 uppercase tracking-wider mb-2">
          Outward Fulfillment Queues
        </h3>
        <div className="grid grid-cols-1 sm:grid-cols-3 gap-3">
          <div
            data-testid="queue-confirmed-orders"
            className="p-3 rounded-lg border border-slate-200 bg-white hover:border-slate-300 transition-colors cursor-pointer"
            onClick={() => navigate('/outward')}
          >
            <div className="flex items-center justify-between">
              <span className="text-xs text-slate-600 font-medium">Orders to Dispatch</span>
              <ClipboardCheck className="w-4 h-4 text-slate-500" />
            </div>
            <div className="text-xl font-bold text-slate-900 mt-1">{confirmedOrdersCount}</div>
            <p className="text-[11px] text-slate-400 mt-0.5">Awaiting picking & dispatch</p>
          </div>

          <div
            data-testid="queue-picking"
            className="p-3 rounded-lg border border-slate-200 bg-white hover:border-slate-300 transition-colors cursor-pointer"
            onClick={() => navigate('/outward')}
          >
            <div className="flex items-center justify-between">
              <span className="text-xs text-slate-600 font-medium">In Picking</span>
              <PackageCheck className="w-4 h-4 text-blue-500" />
            </div>
            <div className="text-xl font-bold text-slate-900 mt-1">{pickingCount}</div>
            <p className="text-[11px] text-slate-400 mt-0.5">Active warehouse pick lists</p>
          </div>

          <div
            data-testid="queue-vehicles-gate"
            className={`p-3 rounded-lg border transition-colors cursor-pointer ${
              vehiclesAtGateCount > 0
                ? 'bg-amber-50 border-amber-200 text-amber-900 hover:border-amber-300'
                : 'bg-white border-slate-200 hover:border-slate-300'
            }`}
            onClick={() => navigate('/outward')}
          >
            <div className="flex items-center justify-between">
              <span className="text-xs font-medium">Vehicles at Gate</span>
              <Truck
                className={`w-4 h-4 ${vehiclesAtGateCount > 0 ? 'text-amber-600' : 'text-slate-500'}`}
              />
            </div>
            <div className="text-xl font-bold mt-1">{vehiclesAtGateCount}</div>
            <p className="text-[11px] text-slate-400 mt-0.5">Vehicles staged at security gate</p>
          </div>
        </div>
      </div>
    </div>
  );
};

