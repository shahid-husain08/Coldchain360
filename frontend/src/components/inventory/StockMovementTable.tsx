import React, { useState } from 'react';
import {
  ArrowDownLeft,
  ArrowUpRight,
  Shuffle,
  SlidersHorizontal,
  ChevronLeft,
  ChevronRight,
  Filter,
  RefreshCw,
  FileText,
} from 'lucide-react';
import { useStockMovements } from '../../hooks/useInventory';
import { StockMovementType } from '../../types/inventory';
import { Badge } from '../common/Badge';
import { LoadingSpinner } from '../common/LoadingSpinner';
import { EmptyState } from '../common/EmptyState';
import { ErrorAlert } from '../common/ErrorAlert';
import { formatDecimal } from '../../utils/decimal';

export const StockMovementTable: React.FC = () => {
  const [movementTypeFilter, setMovementTypeFilter] = useState<string>('ALL');
  const [page, setPage] = useState(0);
  const pageSize = 25;

  const {
    data: movementsResponse,
    isLoading,
    isError,
    error,
    refetch,
    isFetching,
  } = useStockMovements({
    movement_type:
      movementTypeFilter !== 'ALL' ? (movementTypeFilter as StockMovementType) : undefined,
    limit: pageSize,
    offset: page * pageSize,
  });

  const getMovementBadge = (type: StockMovementType) => {
    switch (type) {
      case 'INWARD':
        return (
          <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-[11px] font-semibold bg-emerald-100 text-emerald-800">
            <ArrowDownLeft className="h-3 w-3" />
            Inward Intake
          </span>
        );
      case 'OUTWARD':
        return (
          <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-[11px] font-semibold bg-sky-100 text-sky-800">
            <ArrowUpRight className="h-3 w-3" />
            Outward Dispatch
          </span>
        );
      case 'TRANSFER':
        return (
          <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-[11px] font-semibold bg-indigo-100 text-indigo-800">
            <Shuffle className="h-3 w-3" />
            Slot Transfer
          </span>
        );
      case 'ADJUSTMENT':
        return (
          <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-[11px] font-semibold bg-amber-100 text-amber-800">
            <SlidersHorizontal className="h-3 w-3" />
            Audit Adjustment
          </span>
        );
      default:
        return <Badge variant="neutral">{type}</Badge>;
    }
  };

  const total = movementsResponse?.total || 0;
  const totalPages = Math.ceil(total / pageSize);

  const formatTimestamp = (iso: string) => {
    try {
      const dt = new Date(iso);
      return dt.toLocaleString('en-IN', {
        dateStyle: 'medium',
        timeStyle: 'short',
      });
    } catch {
      return iso;
    }
  };

  return (
    <div className="bg-white rounded-2xl border border-slate-200/80 shadow-sm overflow-hidden space-y-4">
      {/* Filters Header */}
      <div className="p-4 bg-slate-50/75 border-b border-slate-200 flex flex-wrap items-center justify-between gap-3">
        <div className="flex items-center gap-3">
          <Filter className="h-4 w-4 text-slate-500 shrink-0" />
          <span className="text-xs font-semibold text-slate-700">Filter Movements:</span>
          <select
            value={movementTypeFilter}
            onChange={(e) => {
              setMovementTypeFilter(e.target.value);
              setPage(0);
            }}
            className="text-xs font-medium bg-white border border-slate-200 rounded-xl px-3 py-1.5 text-slate-700 focus:outline-none focus:ring-1 focus:ring-emerald-500"
          >
            <option value="ALL">All Movement Types</option>
            <option value="INWARD">Inward Receipts</option>
            <option value="TRANSFER">Inter-Slot Transfers</option>
            <option value="ADJUSTMENT">Reconciliation Adjustments</option>
            <option value="OUTWARD">Outward Dispatches</option>
          </select>
        </div>

        <button
          type="button"
          onClick={() => refetch()}
          disabled={isFetching}
          className="p-1.5 rounded-lg border border-slate-200 bg-white text-slate-600 hover:text-slate-900 hover:bg-slate-50 transition-colors"
          title="Refresh ledger"
        >
          <RefreshCw className={`h-4 w-4 ${isFetching ? 'animate-spin text-emerald-600' : ''}`} />
        </button>
      </div>

      {/* Table */}
      {isLoading ? (
        <div className="py-20 flex justify-center">
          <LoadingSpinner size="lg" message="Loading stock movement ledger..." />
        </div>
      ) : isError ? (
        <div className="p-4">
          <ErrorAlert
            title="Failed to Load Stock Movements"
            message={error instanceof Error ? error.message : 'Error retrieving movements ledger.'}
          />
        </div>
      ) : !movementsResponse || movementsResponse.items.length === 0 ? (
        <div className="py-12">
          <EmptyState
            title="No Movements Recorded"
            description="The immutable inventory movement ledger records every inward, transfer, adjustment, and dispatch."
          />
        </div>
      ) : (
        <div className="overflow-x-auto">
          <table className="w-full text-left text-xs border-collapse">
            <thead>
              <tr className="bg-slate-50/75 text-slate-500 font-semibold border-b border-slate-200 uppercase tracking-wider text-[11px]">
                <th className="py-3 px-4">Timestamp</th>
                <th className="py-3 px-4">Movement Type</th>
                <th className="py-3 px-4">Produce Batch</th>
                <th className="py-3 px-4 text-right">Quantity</th>
                <th className="py-3 px-4">Source &rarr; Destination</th>
                <th className="py-3 px-4">Reference</th>
                <th className="py-3 px-4">Operator</th>
                <th className="py-3 px-4">Remarks</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100 text-slate-700">
              {movementsResponse.items.map((m) => (
                <tr key={m.id} className="hover:bg-slate-50/70 transition-colors">
                  {/* Timestamp */}
                  <td className="py-3 px-4 font-mono text-slate-500 whitespace-nowrap text-[11px]">
                    {formatTimestamp(m.created_at)}
                  </td>

                  {/* Type */}
                  <td className="py-3 px-4">{getMovementBadge(m.movement_type)}</td>

                  {/* Batch */}
                  <td className="py-3 px-4">
                    <div className="font-mono font-bold text-slate-900">
                      {m.batch_number || m.batch_id.slice(0, 8)}
                    </div>
                    {m.commodity && (
                      <div className="text-[11px] text-slate-500">
                        {m.commodity} {m.variety ? `(${m.variety})` : ''}
                      </div>
                    )}
                  </td>

                  {/* Quantity */}
                  <td className="py-3 px-4 text-right">
                    <span
                      className={`font-mono font-bold ${
                        m.movement_type === 'INWARD'
                          ? 'text-emerald-700'
                          : m.movement_type === 'OUTWARD'
                          ? 'text-sky-700'
                          : 'text-slate-900'
                      }`}
                    >
                      {m.movement_type === 'INWARD' ? '+' : m.movement_type === 'OUTWARD' ? '-' : ''}
                      {formatDecimal(m.quantity)}
                    </span>{' '}
                    <span className="text-[10px] text-slate-500 font-semibold">{m.unit}</span>
                  </td>

                  {/* Source & Destination */}
                  <td className="py-3 px-4 font-mono text-xs">
                    {m.movement_type === 'INWARD' && (
                      <div className="flex items-center gap-1.5">
                        <span className="text-slate-400 italic">Dock Intake</span>
                        <span className="text-slate-400">&rarr;</span>
                        <span className="font-bold text-emerald-700">
                          {m.destination_slot_code || 'Rack Slot'}
                        </span>
                      </div>
                    )}
                    {m.movement_type === 'OUTWARD' && (
                      <div className="flex items-center gap-1.5">
                        <span className="font-bold text-sky-700">
                          {m.source_slot_code || 'Rack Slot'}
                        </span>
                        <span className="text-slate-400">&rarr;</span>
                        <span className="text-slate-400 italic">Dispatch Gate</span>
                      </div>
                    )}
                    {m.movement_type === 'TRANSFER' && (
                      <div className="flex items-center gap-1.5">
                        <span className="font-semibold text-slate-700">
                          {m.source_slot_code || 'Source'}
                        </span>
                        <span className="text-indigo-500">&rarr;</span>
                        <span className="font-bold text-indigo-700">
                          {m.destination_slot_code || 'Dest'}
                        </span>
                      </div>
                    )}
                    {m.movement_type === 'ADJUSTMENT' && (
                      <div className="flex items-center gap-1.5">
                        <span className="font-semibold text-amber-700">
                          {m.source_slot_code || m.destination_slot_code || 'Rack Slot'}
                        </span>
                      </div>
                    )}
                  </td>

                  {/* Reference */}
                  <td className="py-3 px-4 font-mono text-[11px] text-slate-600">
                    <span className="inline-flex items-center gap-1 px-1.5 py-0.5 rounded bg-slate-100 text-slate-700">
                      <FileText className="h-3 w-3 text-slate-400" />
                      {m.reference_type}
                    </span>
                  </td>

                  {/* Operator */}
                  <td className="py-3 px-4 text-slate-700 font-medium">
                    {m.performed_by_user_name || (
                      <span className="text-slate-400 italic">System / Auto</span>
                    )}
                  </td>

                  {/* Remarks */}
                  <td className="py-3 px-4 text-slate-600 text-[11px] max-w-xs truncate" title={m.remarks || ''}>
                    {m.remarks || '—'}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}

      {/* Pagination Footer */}
      {total > pageSize && (
        <div className="p-4 bg-slate-50/75 border-t border-slate-200 flex items-center justify-between text-xs text-slate-600">
          <div>
            Showing <strong className="text-slate-900">{page * pageSize + 1}</strong> to{' '}
            <strong className="text-slate-900">
              {Math.min((page + 1) * pageSize, total)}
            </strong>{' '}
            of <strong className="text-slate-900">{total}</strong> movements
          </div>

          <div className="flex items-center gap-2">
            <button
              type="button"
              onClick={() => setPage((p) => Math.max(0, p - 1))}
              disabled={page === 0}
              className="inline-flex items-center gap-1 px-3 py-1.5 rounded-lg border border-slate-200 bg-white text-slate-700 hover:bg-slate-50 disabled:opacity-40 disabled:cursor-not-allowed text-xs font-medium"
            >
              <ChevronLeft className="h-4 w-4" />
              Previous
            </button>
            <span className="text-xs text-slate-500 font-medium px-2">
              Page {page + 1} of {totalPages || 1}
            </span>
            <button
              type="button"
              onClick={() => setPage((p) => Math.min(totalPages - 1, p + 1))}
              disabled={page >= totalPages - 1}
              className="inline-flex items-center gap-1 px-3 py-1.5 rounded-lg border border-slate-200 bg-white text-slate-700 hover:bg-slate-50 disabled:opacity-40 disabled:cursor-not-allowed text-xs font-medium"
            >
              Next
              <ChevronRight className="h-4 w-4" />
            </button>
          </div>
        </div>
      )}
    </div>
  );
};
