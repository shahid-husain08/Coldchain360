import React from 'react';
import { useNavigate } from 'react-router-dom';
import {
  Activity,
  AlertTriangle,
  ArrowRight,
  ShieldAlert,
  Clock,
  Truck,
  ArrowLeftRight,
} from 'lucide-react';
import { RecentStockMovementItem } from '../../types/dashboard';
import { Badge, BadgeVariant } from '../common/Badge';
import { Button } from '../common/Button';
import { formatQuantity, getUnitLabel } from './dashboardUtils';

interface OperationalAlertsAndActivityProps {
  openTemperatureAlertsCount: number;
  overCapacitySlotsCount: number;
  quarantinedBatchesCount: number;
  pendingStockCountsCount: number;
  vehiclesAtGateCount: number;
  recentMovements: RecentStockMovementItem[];
}

export const OperationalAlertsAndActivity: React.FC<OperationalAlertsAndActivityProps> = ({
  openTemperatureAlertsCount,
  overCapacitySlotsCount,
  quarantinedBatchesCount,
  pendingStockCountsCount,
  vehiclesAtGateCount,
  recentMovements,
}) => {
  const navigate = useNavigate();

  const getMovementBadgeVariant = (type: string): BadgeVariant => {
    switch (type) {
      case 'INWARD':
        return 'success';
      case 'OUTWARD':
        return 'info';
      case 'TRANSFER':
        return 'accent';
      case 'ADJUSTMENT':
        return 'warning';
      default:
        return 'neutral';
    }
  };

  const hasAnyAlert =
    openTemperatureAlertsCount > 0 ||
    overCapacitySlotsCount > 0 ||
    quarantinedBatchesCount > 0 ||
    pendingStockCountsCount > 0 ||
    vehiclesAtGateCount > 0;

  return (
    <div className="space-y-6">
      {/* Real Condition Actionable Alerts */}
      {hasAnyAlert && (
        <div className="space-y-3" data-testid="actionable-alerts-container">
          <div className="flex items-center gap-2">
            <ShieldAlert className="w-5 h-5 text-amber-600" />
            <h2 className="text-base font-semibold text-slate-900">
              Operational Action Required
            </h2>
          </div>

          <div className="space-y-2">
            {openTemperatureAlertsCount > 0 && (
              <div
                data-testid="alert-banner-temperature"
                className="flex items-center justify-between p-3.5 rounded-xl bg-rose-50 border border-rose-200 text-rose-900 text-xs shadow-sm"
              >
                <div className="flex items-center gap-3">
                  <ShieldAlert className="w-5 h-5 text-rose-600 shrink-0" />
                  <div>
                    <span className="font-bold block">
                      {openTemperatureAlertsCount} Unresolved Critical Temperature Excursion{openTemperatureAlertsCount === 1 ? '' : 's'}
                    </span>
                    <span className="text-rose-700">
                      Cold chamber sensors report breach of configured temperature limits.
                    </span>
                  </div>
                </div>
                <Button
                  variant="danger"
                  size="sm"
                  className="text-xs shrink-0"
                  onClick={() => navigate('/temperature')}
                >
                  Inspect Alerts
                </Button>
              </div>
            )}

            {overCapacitySlotsCount > 0 && (
              <div
                data-testid="alert-banner-overcapacity"
                className="flex items-center justify-between p-3.5 rounded-xl bg-orange-50 border border-orange-200 text-orange-900 text-xs shadow-sm"
              >
                <div className="flex items-center gap-3">
                  <AlertTriangle className="w-5 h-5 text-orange-600 shrink-0" />
                  <div>
                    <span className="font-bold block">
                      {overCapacitySlotsCount} Storage Slot{overCapacitySlotsCount === 1 ? '' : 's'} Exceed Nominal Capacity
                    </span>
                    <span className="text-orange-700">
                      Physical inventory exceeds slot design capacity. Relocation transfer recommended.
                    </span>
                  </div>
                </div>
                <Button
                  variant="secondary"
                  size="sm"
                  className="text-xs shrink-0"
                  onClick={() => navigate('/inventory')}
                >
                  Manage Transfers
                </Button>
              </div>
            )}

            {quarantinedBatchesCount > 0 && (
              <div
                data-testid="alert-banner-quarantine"
                className="flex items-center justify-between p-3.5 rounded-xl bg-amber-50 border border-amber-200 text-amber-900 text-xs shadow-sm"
              >
                <div className="flex items-center gap-3">
                  <AlertTriangle className="w-5 h-5 text-amber-600 shrink-0" />
                  <div>
                    <span className="font-bold block">
                      {quarantinedBatchesCount} Produce Batch{quarantinedBatchesCount === 1 ? '' : 'es'} Quarantined
                    </span>
                    <span className="text-amber-700">
                      Batches isolated pending quality evaluation and pest inspection.
                    </span>
                  </div>
                </div>
                <Button
                  variant="secondary"
                  size="sm"
                  className="text-xs shrink-0"
                  onClick={() => navigate('/inventory')}
                >
                  Review Batches
                </Button>
              </div>
            )}

            {pendingStockCountsCount > 0 && (
              <div
                data-testid="alert-banner-cycle-counts"
                className="flex items-center justify-between p-3.5 rounded-xl bg-indigo-50 border border-indigo-200 text-indigo-900 text-xs shadow-sm"
              >
                <div className="flex items-center gap-3">
                  <Clock className="w-5 h-5 text-indigo-600 shrink-0" />
                  <div>
                    <span className="font-bold block">
                      {pendingStockCountsCount} Physical Stock Count{pendingStockCountsCount === 1 ? '' : 's'} Awaiting Manager Review
                    </span>
                    <span className="text-indigo-700">
                      Audit count sheets recorded by floor staff pending manager approval and reconciliation.
                    </span>
                  </div>
                </div>
                <Button
                  variant="secondary"
                  size="sm"
                  className="text-xs shrink-0"
                  onClick={() => navigate('/inventory')}
                >
                  Review Counts
                </Button>
              </div>
            )}

            {vehiclesAtGateCount > 0 && (
              <div
                data-testid="alert-banner-gate"
                className="flex items-center justify-between p-3.5 rounded-xl bg-slate-100 border border-slate-300 text-slate-800 text-xs shadow-sm"
              >
                <div className="flex items-center gap-3">
                  <Truck className="w-5 h-5 text-slate-700 shrink-0" />
                  <div>
                    <span className="font-bold block">
                      {vehiclesAtGateCount} Transport Vehicle{vehiclesAtGateCount === 1 ? '' : 's'} Staged at Gate
                    </span>
                    <span className="text-slate-600">
                      Transport vehicles waiting for dock clearance or security pass issuance.
                    </span>
                  </div>
                </div>
                <Button
                  variant="secondary"
                  size="sm"
                  className="text-xs shrink-0"
                  onClick={() => navigate('/outward')}
                >
                  Gate Clearance
                </Button>
              </div>
            )}
          </div>
        </div>
      )}

      {/* Live Recent Stock Movements Audit Feed */}
      <div className="bg-white rounded-xl border border-slate-200 p-5 shadow-sm space-y-4">
        <div className="flex flex-col sm:flex-row sm:items-center justify-between pb-3 border-b border-slate-100 gap-2">
          <div className="flex items-center gap-2">
            <Activity className="w-5 h-5 text-slate-700" />
            <div>
              <h2 className="text-base font-semibold text-slate-900">
                Live Stock Movement Feed
              </h2>
              <p className="text-xs text-slate-500">
                Real-time chronological audit trail of all warehouse stock transactions
              </p>
            </div>
          </div>
          <Button
            variant="secondary"
            size="sm"
            className="text-xs"
            rightIcon={<ArrowRight className="w-3.5 h-3.5" />}
            onClick={() => navigate('/inventory')}
          >
            Full Movement Ledger
          </Button>
        </div>

        {recentMovements.length === 0 ? (
          <div className="text-center py-8 text-xs text-slate-400 italic">
            No recent stock movements recorded.
          </div>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-left text-xs text-slate-600">
              <thead className="bg-slate-50 text-[11px] uppercase tracking-wider text-slate-500 border-b border-slate-200">
                <tr>
                  <th className="py-2.5 px-3 font-semibold">Timestamp</th>
                  <th className="py-2.5 px-3 font-semibold">Type</th>
                  <th className="py-2.5 px-3 font-semibold">Batch & Commodity</th>
                  <th className="py-2.5 px-3 font-semibold">Quantity</th>
                  <th className="py-2.5 px-3 font-semibold">Location / Route</th>
                  <th className="py-2.5 px-3 font-semibold">Operator</th>
                  <th className="py-2.5 px-3 font-semibold">Reference</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {recentMovements.map((m) => (
                  <tr key={m.id} className="hover:bg-slate-50/80 transition-colors">
                    <td className="py-2.5 px-3 font-mono text-slate-500 whitespace-nowrap">
                      {new Date(m.timestamp).toLocaleTimeString([], {
                        hour: '2-digit',
                        minute: '2-digit',
                        second: '2-digit',
                      })}
                    </td>
                    <td className="py-2.5 px-3 whitespace-nowrap">
                      <Badge variant={getMovementBadgeVariant(m.movement_type)} size="sm">
                        {m.movement_type}
                      </Badge>
                    </td>
                    <td className="py-2.5 px-3">
                      <span className="font-semibold text-slate-900 block font-mono">
                        {m.batch_number}
                      </span>
                      <span className="text-slate-500 text-[11px]">
                        {m.commodity}
                        {m.variety ? ` - ${m.variety}` : ''}
                      </span>
                    </td>
                    <td className="py-2.5 px-3 font-semibold text-slate-900 whitespace-nowrap">
                      {formatQuantity(m.quantity)} {getUnitLabel(m.unit)}
                    </td>
                    <td className="py-2.5 px-3 whitespace-nowrap">
                      {m.movement_type === 'TRANSFER' ? (
                        <div className="flex items-center gap-1.5 font-mono text-slate-700">
                          <span>{m.source_slot_code || '—'}</span>
                          <ArrowLeftRight className="w-3 h-3 text-slate-400" />
                          <span>{m.destination_slot_code || '—'}</span>
                        </div>
                      ) : (
                        <span className="font-mono text-slate-700">
                          {m.destination_slot_code || m.source_slot_code || 'Dock / Staging'}
                        </span>
                      )}
                    </td>
                    <td className="py-2.5 px-3 text-slate-700 whitespace-nowrap">
                      {m.performed_by_name || 'System Operator'}
                    </td>
                    <td className="py-2.5 px-3 font-mono text-[11px] text-slate-500 whitespace-nowrap">
                      {m.reference_type}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>
    </div>
  );
};

