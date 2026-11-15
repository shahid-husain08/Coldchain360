import React from 'react';
import { useNavigate } from 'react-router-dom';
import { ArrowDownLeft, FileText, CalendarCheck, Clock } from 'lucide-react';
import { ThroughputBreakdown } from '../../types/dashboard';
import { Button } from '../common/Button';
import { formatQuantity, getUnitLabel } from './dashboardUtils';

interface InwardOperationsSectionProps {
  inwardThroughput: ThroughputBreakdown;
  pendingBookingsCount: number;
  confirmedBookingsCount: number;
  draftGrnsCount: number;
}

export const InwardOperationsSection: React.FC<InwardOperationsSectionProps> = ({
  inwardThroughput,
  pendingBookingsCount,
  confirmedBookingsCount,
  draftGrnsCount,
}) => {
  const navigate = useNavigate();

  return (
    <div className="bg-white rounded-xl border border-slate-200 p-5 shadow-sm space-y-4">
      {/* Header */}
      <div className="flex flex-col sm:flex-row sm:items-center justify-between pb-3 border-b border-slate-100 gap-2">
        <div className="flex items-center gap-2">
          <ArrowDownLeft className="w-5 h-5 text-emerald-600" />
          <div>
            <h2 className="text-base font-semibold text-slate-900">Inward Receiving Operations</h2>
            <p className="text-xs text-slate-500">Intake dock throughput and pending receiving queues</p>
          </div>
        </div>
        <div className="flex items-center gap-2">
          <Button
            variant="secondary"
            size="sm"
            className="text-xs"
            onClick={() => navigate('/bookings')}
          >
            Bookings
          </Button>
          <Button
            variant="secondary"
            size="sm"
            className="text-xs"
            onClick={() => navigate('/inward')}
          >
            GRN Receipts
          </Button>
        </div>
      </div>

      {/* Throughput Today */}
      <div className="bg-slate-50 rounded-lg p-3.5 border border-slate-200">
        <div className="flex items-center justify-between mb-2">
          <span className="text-xs font-semibold text-slate-700 uppercase tracking-wider">
            Today's Intake Throughput
          </span>
          <span className="text-xs font-medium text-emerald-700 bg-emerald-50 px-2 py-0.5 rounded border border-emerald-200">
            {inwardThroughput.count} Completed Receipts
          </span>
        </div>
        <div className="flex items-baseline gap-2">
          <span className="text-2xl font-bold text-slate-900">
            {formatQuantity(inwardThroughput.total_weight_kg)}
          </span>
          <span className="text-xs text-slate-500 font-medium">kg total intake</span>
        </div>

        {inwardThroughput.quantities.length > 0 && (
          <div className="flex flex-wrap gap-2 mt-2 pt-2 border-t border-slate-200/70">
            {inwardThroughput.quantities.map((q) => (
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

      {/* Operational Queues */}
      <div>
        <h3 className="text-xs font-semibold text-slate-700 uppercase tracking-wider mb-2">
          Inward Bottleneck Queues
        </h3>
        <div className="grid grid-cols-1 sm:grid-cols-3 gap-3">
          <div
            data-testid="queue-pending-bookings"
            className="p-3 rounded-lg border border-slate-200 bg-white hover:border-slate-300 transition-colors cursor-pointer"
            onClick={() => navigate('/bookings')}
          >
            <div className="flex items-center justify-between">
              <span className="text-xs text-slate-600 font-medium">Pending Bookings</span>
              <Clock className="w-4 h-4 text-amber-500" />
            </div>
            <div className="text-xl font-bold text-slate-900 mt-1">{pendingBookingsCount}</div>
            <p className="text-[11px] text-slate-400 mt-0.5">Reservations awaiting approval</p>
          </div>

          <div
            data-testid="queue-confirmed-bookings"
            className="p-3 rounded-lg border border-slate-200 bg-white hover:border-slate-300 transition-colors cursor-pointer"
            onClick={() => navigate('/bookings')}
          >
            <div className="flex items-center justify-between">
              <span className="text-xs text-slate-600 font-medium">Expected Intake</span>
              <CalendarCheck className="w-4 h-4 text-indigo-500" />
            </div>
            <div className="text-xl font-bold text-slate-900 mt-1">{confirmedBookingsCount}</div>
            <p className="text-[11px] text-slate-400 mt-0.5">Confirmed bookings arriving</p>
          </div>

          <div
            data-testid="queue-draft-grns"
            className="p-3 rounded-lg border border-slate-200 bg-white hover:border-slate-300 transition-colors cursor-pointer"
            onClick={() => navigate('/inward')}
          >
            <div className="flex items-center justify-between">
              <span className="text-xs text-slate-600 font-medium">Draft GRNs</span>
              <FileText className="w-4 h-4 text-emerald-500" />
            </div>
            <div className="text-xl font-bold text-slate-900 mt-1">{draftGrnsCount}</div>
            <p className="text-[11px] text-slate-400 mt-0.5">Awaiting putaway / approval</p>
          </div>
        </div>
      </div>
    </div>
  );
};
