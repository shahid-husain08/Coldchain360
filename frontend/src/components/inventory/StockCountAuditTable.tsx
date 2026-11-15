import React, { useState } from 'react';
import {
  ClipboardCheck,
  CheckCircle2,
  XCircle,
  RefreshCw,
  Filter,
  Check,
  ChevronLeft,
  ChevronRight,
} from 'lucide-react';
import { useAuth } from '../../context/AuthContext';
import { useStockCounts } from '../../hooks/useInventory';
import { useWarehouses } from '../../hooks/useWarehouses';
import {
  PhysicalStockCountResponse,
  PhysicalCountStatus,
} from '../../types/inventory';
import { Button } from '../common/Button';
import { LoadingSpinner } from '../common/LoadingSpinner';
import { EmptyState } from '../common/EmptyState';
import { ErrorAlert } from '../common/ErrorAlert';
import { formatDecimal } from '../../utils/decimal';
import { StockCountPostDialog } from './StockCountPostDialog';
import { StockCountRejectDialog } from './StockCountRejectDialog';

export interface StockCountAuditTableProps {
  onInitiateCount?: () => void;
}

export const StockCountAuditTable: React.FC<StockCountAuditTableProps> = ({
  onInitiateCount,
}) => {
  const { user } = useAuth();
  const isManagerOrOwner = user?.role === 'OWNER' || user?.role === 'WAREHOUSE_MANAGER';

  // Filters
  const [warehouseId, setWarehouseId] = useState<string>('');
  const [statusFilter, setStatusFilter] = useState<string>('ALL');
  const [page, setPage] = useState(0);
  const pageSize = 20;

  // Selected count for dialogs
  const [selectedPostCount, setSelectedPostCount] = useState<PhysicalStockCountResponse | null>(null);
  const [selectedRejectCount, setSelectedRejectCount] = useState<PhysicalStockCountResponse | null>(null);

  // Queries
  const { data: warehouses } = useWarehouses(true);
  const {
    data: countResponse,
    isLoading,
    isError,
    error,
    refetch,
    isFetching,
  } = useStockCounts({
    warehouse_id: warehouseId || undefined,
    status: statusFilter !== 'ALL' ? (statusFilter as PhysicalCountStatus) : undefined,
    limit: pageSize,
    offset: page * pageSize,
  });

  const getStatusBadge = (status: PhysicalCountStatus) => {
    switch (status) {
      case 'SUBMITTED':
        return (
          <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-[11px] font-semibold bg-amber-100 text-amber-800">
            Pending Review
          </span>
        );
      case 'POSTED':
        return (
          <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-[11px] font-semibold bg-emerald-100 text-emerald-800">
            <CheckCircle2 className="h-3 w-3" />
            Reconciled
          </span>
        );
      case 'REJECTED':
        return (
          <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-[11px] font-semibold bg-rose-100 text-rose-800">
            <XCircle className="h-3 w-3" />
            Rejected
          </span>
        );
      case 'APPROVED':
        return (
          <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-[11px] font-semibold bg-blue-100 text-blue-800">
            Approved
          </span>
        );
      case 'DRAFT':
      default:
        return (
          <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-[11px] font-semibold bg-slate-100 text-slate-700">
            Draft
          </span>
        );
    }
  };

  const getVarianceBadge = (variance: string | number, unit: string) => {
    const val = parseFloat(String(variance));
    if (isNaN(val) || Math.abs(val) < 0.0001) {
      return (
        <span className="font-mono text-slate-600 text-xs font-medium">
          0.00 {unit}
        </span>
      );
    }
    if (val > 0) {
      return (
        <span className="inline-flex items-center font-mono font-bold text-xs text-blue-700 bg-blue-50 border border-blue-200 px-2 py-0.5 rounded">
          +{formatDecimal(val)} {unit}
        </span>
      );
    }
    return (
      <span className="inline-flex items-center font-mono font-bold text-xs text-rose-700 bg-rose-50 border border-rose-200 px-2 py-0.5 rounded">
        {formatDecimal(val)} {unit}
      </span>
    );
  };

  return (
    <div className="space-y-4">
      {/* Filter and Control Bar */}
      <div className="bg-white border border-slate-200 rounded-xl p-4 flex flex-col md:flex-row md:items-center justify-between gap-3 shadow-xs">
        <div className="flex flex-wrap items-center gap-3">
          {/* Warehouse Filter */}
          <div className="flex items-center gap-1.5 text-xs text-slate-600">
            <Filter className="h-3.5 w-3.5 text-slate-400" />
            <select
              className="text-xs border border-slate-300 rounded-lg px-2.5 py-1.5 bg-white focus:outline-none focus:ring-1 focus:ring-lime-500 text-slate-800"
              value={warehouseId}
              onChange={(e) => {
                setWarehouseId(e.target.value);
                setPage(0);
              }}
            >
              <option value="">All Warehouses</option>
              {warehouses?.map((wh) => (
                <option key={wh.id} value={wh.id}>
                  {wh.name} ({wh.code})
                </option>
              ))}
            </select>
          </div>

          {/* Status Filter */}
          <div className="flex items-center gap-1.5 text-xs text-slate-600">
            <select
              className="text-xs border border-slate-300 rounded-lg px-2.5 py-1.5 bg-white focus:outline-none focus:ring-1 focus:ring-lime-500 text-slate-800"
              value={statusFilter}
              onChange={(e) => {
                setStatusFilter(e.target.value);
                setPage(0);
              }}
            >
              <option value="ALL">All Statuses</option>
              <option value="SUBMITTED">Pending Review (Submitted)</option>
              <option value="POSTED">Reconciled (Posted)</option>
              <option value="REJECTED">Rejected</option>
            </select>
          </div>
        </div>

        <div className="flex items-center gap-2 self-end md:self-auto">
          <Button
            variant="outline"
            size="sm"
            onClick={() => refetch()}
            disabled={isFetching}
            className="text-xs flex items-center gap-1.5 text-slate-600"
          >
            <RefreshCw className={`h-3.5 w-3.5 ${isFetching ? 'animate-spin' : ''}`} />
            Refresh
          </Button>

          {onInitiateCount && (
            <Button
              variant="primary"
              size="sm"
              onClick={onInitiateCount}
              className="text-xs flex items-center gap-1.5"
            >
              <ClipboardCheck className="h-3.5 w-3.5" />
              Record Physical Count
            </Button>
          )}
        </div>
      </div>

      {/* Error View */}
      {isError && (
        <ErrorAlert
          message={
            (error as { response?: { data?: { detail?: string } } })?.response?.data?.detail ||
            (error as Error)?.message ||
            'Failed to load physical stock counts.'
          }
        />
      )}

      {/* Loading View */}
      {isLoading ? (
        <div className="bg-white border border-slate-200 rounded-xl p-12 flex flex-col items-center justify-center text-center">
          <LoadingSpinner size="md" />
          <p className="text-xs text-slate-500 mt-2">Loading cycle count audit records...</p>
        </div>
      ) : countResponse && countResponse.items.length === 0 ? (
        <EmptyState
          icon={<ClipboardCheck className="h-6 w-6 text-slate-400" />}
          title="No Stock Counts Found"
          description={
            statusFilter !== 'ALL' || warehouseId
              ? 'No physical stock counts match the selected filters.'
              : 'No physical stock counts have been recorded yet.'
          }
          actionLabel={onInitiateCount ? 'Record First Physical Count' : undefined}
          onAction={onInitiateCount}
        />
      ) : (
        <div className="bg-white border border-slate-200 rounded-xl shadow-xs overflow-hidden">
          <div className="overflow-x-auto">
            <table className="w-full text-left text-xs">
              <thead className="bg-slate-50 border-b border-slate-200 text-slate-500 font-semibold tracking-wider uppercase">
                <tr>
                  <th className="py-3 px-4">Count Ref & Date</th>
                  <th className="py-3 px-4">Warehouse & Slot</th>
                  <th className="py-3 px-4">Batch & Commodity</th>
                  <th className="py-3 px-4 text-right">Expected</th>
                  <th className="py-3 px-4 text-right">Counted</th>
                  <th className="py-3 px-4 text-right">Variance</th>
                  <th className="py-3 px-4">Status</th>
                  <th className="py-3 px-4">Discrepancy Reason</th>
                  <th className="py-3 px-4 text-center">Actions</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100 text-slate-700">
                {countResponse?.items.map((count) => {
                  return (
                    <tr key={count.id} className="hover:bg-slate-50/80 transition-colors">
                      <td className="py-3 px-4">
                        <span className="font-mono font-semibold text-slate-900 block">
                          {count.count_number}
                        </span>
                        <span className="text-[11px] text-slate-400">
                          {new Date(count.counted_at).toLocaleString()}
                        </span>
                      </td>

                      <td className="py-3 px-4">
                        <span className="font-semibold text-slate-800 block">
                          {count.warehouse_name || 'Warehouse'}
                        </span>
                        <span className="font-mono text-[11px] text-slate-500">
                          Slot: {count.storage_slot_code}
                        </span>
                      </td>

                      <td className="py-3 px-4">
                        <span className="font-mono font-semibold text-slate-900 block">
                          {count.batch_number}
                        </span>
                        <span className="text-[11px] text-slate-500">
                          {count.commodity} {count.variety ? `(${count.variety})` : ''}
                        </span>
                      </td>

                      <td className="py-3 px-4 text-right font-mono">
                        {formatDecimal(count.expected_quantity)} {count.unit}
                      </td>

                      <td className="py-3 px-4 text-right font-mono font-semibold text-slate-900">
                        {formatDecimal(count.counted_quantity)} {count.unit}
                      </td>

                      <td className="py-3 px-4 text-right">
                        {getVarianceBadge(count.variance_quantity, count.unit)}
                      </td>

                      <td className="py-3 px-4">{getStatusBadge(count.status)}</td>

                      <td className="py-3 px-4 max-w-[200px]">
                        {count.discrepancy_reason ? (
                          <span className="text-[11px] text-slate-600 truncate block title={count.discrepancy_reason}">
                            {count.discrepancy_reason}
                          </span>
                        ) : (
                          <span className="text-slate-400 italic text-[11px]">—</span>
                        )}
                      </td>

                      <td className="py-3 px-4 text-center whitespace-nowrap">
                        {count.status === 'SUBMITTED' || count.status === 'DRAFT' ? (
                          isManagerOrOwner ? (
                            <div className="flex items-center justify-center gap-1.5">
                              <Button
                                variant="primary"
                                size="sm"
                                onClick={() => setSelectedPostCount(count)}
                                className="text-[11px] py-1 px-2"
                              >
                                Review & Post
                              </Button>
                              <Button
                                variant="outline"
                                size="sm"
                                onClick={() => setSelectedRejectCount(count)}
                                className="text-[11px] py-1 px-2 text-rose-600 border-rose-200 hover:bg-rose-50"
                              >
                                Reject
                              </Button>
                            </div>
                          ) : (
                            <span className="text-[11px] text-amber-700 bg-amber-50 px-2 py-0.5 rounded border border-amber-200">
                              Awaiting Manager
                            </span>
                          )
                        ) : count.status === 'POSTED' ? (
                          <span className="text-[11px] text-emerald-700 font-medium inline-flex items-center gap-1">
                            <Check className="h-3 w-3" /> Reconciled
                          </span>
                        ) : (
                          <span className="text-[11px] text-slate-400 italic">Closed</span>
                        )}
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>

          {/* Pagination */}
          {countResponse && countResponse.total > pageSize && (
            <div className="p-3.5 bg-slate-50 border-t border-slate-200 flex items-center justify-between text-xs text-slate-600">
              <div>
                Showing{' '}
                <span className="font-semibold text-slate-900">{page * pageSize + 1}</span> to{' '}
                <span className="font-semibold text-slate-900">
                  {Math.min((page + 1) * pageSize, countResponse.total)}
                </span>{' '}
                of <span className="font-semibold text-slate-900">{countResponse.total}</span> audits
              </div>
              <div className="flex items-center gap-2">
                <Button
                  variant="outline"
                  size="sm"
                  onClick={() => setPage((p) => Math.max(0, p - 1))}
                  disabled={page === 0}
                  className="px-2 py-1"
                >
                  <ChevronLeft className="h-3.5 w-3.5" />
                </Button>
                <span>
                  Page {page + 1} of {Math.ceil(countResponse.total / pageSize)}
                </span>
                <Button
                  variant="outline"
                  size="sm"
                  onClick={() => setPage((p) => p + 1)}
                  disabled={(page + 1) * pageSize >= countResponse.total}
                  className="px-2 py-1"
                >
                  <ChevronRight className="h-3.5 w-3.5" />
                </Button>
              </div>
            </div>
          )}
        </div>
      )}

      {/* Post Modal */}
      <StockCountPostDialog
        isOpen={!!selectedPostCount}
        onClose={() => setSelectedPostCount(null)}
        count={selectedPostCount}
        onSuccessPost={() => {
          setSelectedPostCount(null);
          refetch();
        }}
      />

      {/* Reject Modal */}
      <StockCountRejectDialog
        isOpen={!!selectedRejectCount}
        onClose={() => setSelectedRejectCount(null)}
        count={selectedRejectCount}
        onSuccessReject={() => {
          setSelectedRejectCount(null);
          refetch();
        }}
      />
    </div>
  );
};

