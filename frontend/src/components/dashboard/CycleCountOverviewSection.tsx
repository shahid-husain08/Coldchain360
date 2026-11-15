import React from 'react';
import { useNavigate } from 'react-router-dom';
import { ClipboardList, CheckCircle2, Clock, ArrowRight } from 'lucide-react';
import { Button } from '../common/Button';

interface CycleCountOverviewSectionProps {
  pendingStockCountsCount: number;
  approvedStockCountsCount: number;
}

export const CycleCountOverviewSection: React.FC<CycleCountOverviewSectionProps> = ({
  pendingStockCountsCount,
  approvedStockCountsCount,
}) => {
  const navigate = useNavigate();

  return (
    <div className="bg-white rounded-xl border border-slate-200 p-5 shadow-sm space-y-4">
      <div className="flex flex-col sm:flex-row sm:items-center justify-between pb-3 border-b border-slate-100 gap-2">
        <div className="flex items-center gap-2">
          <ClipboardList className="w-5 h-5 text-indigo-600" />
          <div>
            <h2 className="text-base font-semibold text-slate-900">
              Cycle Counting & Stock Reconciliation
            </h2>
            <p className="text-xs text-slate-500">
              Physical inventory audit verification and manager approval queues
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
          Manage Stock Counts
        </Button>
      </div>

      <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
        {/* Pending Review Card */}
        <div
          data-testid="cycle-count-pending-review"
          className="p-4 rounded-xl border border-amber-200 bg-amber-50/50 hover:bg-amber-50 transition-colors cursor-pointer"
          onClick={() => navigate('/inventory')}
        >
          <div className="flex items-center justify-between">
            <span className="text-xs font-semibold text-amber-900 uppercase tracking-wider">
              Pending Manager Review
            </span>
            <Clock className="w-4 h-4 text-amber-600" />
          </div>
          <div className="text-2xl font-bold text-amber-950 mt-2">
            {pendingStockCountsCount}
          </div>
          <p className="text-xs text-amber-800/80 mt-1">
            Physical stock counts recorded by warehouse staff in Draft or Submitted status awaiting audit review.
          </p>
        </div>

        {/* Approved Awaiting Final Posting Card */}
        <div
          data-testid="cycle-count-approved-posting"
          className="p-4 rounded-xl border border-indigo-200 bg-indigo-50/50 hover:bg-indigo-50 transition-colors cursor-pointer"
          onClick={() => navigate('/inventory')}
        >
          <div className="flex items-center justify-between">
            <span className="text-xs font-semibold text-indigo-900 uppercase tracking-wider">
              Approved Awaiting Posting
            </span>
            <CheckCircle2 className="w-4 h-4 text-indigo-600" />
          </div>
          <div className="text-2xl font-bold text-indigo-950 mt-2">
            {approvedStockCountsCount}
          </div>
          <p className="text-xs text-indigo-800/80 mt-1">
            Audited counts approved by manager, ready for atomic transaction adjustment into movement ledger.
          </p>
        </div>
      </div>

      <div className="text-[11px] text-slate-500 bg-slate-50 p-2.5 rounded-lg border border-slate-200">
        <span className="font-semibold text-slate-700">Audit Rule:</span> Physical counts reconcile stock discrepancies without unlinking batches. Changes take effect only upon final posting by warehouse managers.
      </div>
    </div>
  );
};

