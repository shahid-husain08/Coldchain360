import React, { useState, useMemo } from 'react';
import {
  Search,
  ChevronLeft,
  ChevronRight,
  RefreshCw,
  ArrowLeftRight,
} from 'lucide-react';
import { useBatches } from '../../hooks/useInventory';
import { useWarehouses } from '../../hooks/useWarehouses';
import { useCustomers } from '../../hooks/useCustomers';
import { BatchStatus } from '../../types/inventory';
import { Badge } from '../common/Badge';
import { LoadingSpinner } from '../common/LoadingSpinner';
import { EmptyState } from '../common/EmptyState';
import { ErrorAlert } from '../common/ErrorAlert';
import { formatDecimal } from '../../utils/decimal';

export interface BatchInventoryTableProps {
  onInitiateTransfer?: (params: { warehouseId?: string; slotId?: string; batchId?: string }) => void;
}

export const BatchInventoryTable: React.FC<BatchInventoryTableProps> = ({ onInitiateTransfer }) => {
  const [searchTerm, setSearchTerm] = useState('');
  const [selectedWarehouseId, setSelectedWarehouseId] = useState<string>('');
  const [selectedCustomerId, setSelectedCustomerId] = useState<string>('');
  const [selectedStatus, setSelectedStatus] = useState<string>('ALL');
  const [page, setPage] = useState(0);
  const pageSize = 20;

  // Master Data for filters
  const { data: warehouses } = useWarehouses(true);
  const { data: customersResponse } = useCustomers({ limit: 100 });

  // Query batches with backend-supported params
  const {
    data: batchesResponse,
    isLoading,
    isError,
    error,
    refetch,
    isFetching,
  } = useBatches({
    warehouse_id: selectedWarehouseId || undefined,
    customer_id: selectedCustomerId || undefined,
    status: selectedStatus !== 'ALL' ? (selectedStatus as BatchStatus) : undefined,
    limit: pageSize,
    offset: page * pageSize,
  });

  // Client-side text filter on batch number or commodity (matching loaded page)
  const filteredBatches = useMemo(() => {
    if (!batchesResponse?.items) return [];
    if (!searchTerm.trim()) return batchesResponse.items;

    const term = searchTerm.toLowerCase().trim();
    return batchesResponse.items.filter(
      (b) =>
        b.batch_number.toLowerCase().includes(term) ||
        b.commodity.toLowerCase().includes(term) ||
        b.variety.toLowerCase().includes(term) ||
        (b.customer_name && b.customer_name.toLowerCase().includes(term))
    );
  }, [batchesResponse, searchTerm]);

  const getStatusBadge = (status: BatchStatus) => {
    switch (status) {
      case 'ACTIVE':
        return <Badge variant="success">Active</Badge>;
      case 'QUARANTINE':
        return <Badge variant="warning">Quarantine</Badge>;
      case 'DAMAGED':
        return <Badge variant="danger">Damaged</Badge>;
      case 'DEPLETED':
        return <Badge variant="neutral">Depleted</Badge>;
      default:
        return <Badge variant="neutral">{status}</Badge>;
    }
  };

  const total = batchesResponse?.total || 0;
  const totalPages = Math.ceil(total / pageSize);

  return (
    <div className="bg-white rounded-2xl border border-slate-200/80 shadow-sm overflow-hidden space-y-4">
      {/* Filter and Search Bar */}
      <div className="p-4 bg-slate-50/75 border-b border-slate-200 flex flex-wrap items-center justify-between gap-3">
        <div className="flex flex-wrap items-center gap-3 flex-1 min-w-[280px]">
          {/* Search Input */}
          <div className="relative min-w-[220px] max-w-sm flex-1">
            <Search className="absolute left-3 top-1/2 -translate-y-1/2 h-4 w-4 text-slate-400" />
            <input
              type="text"
              placeholder="Search batch # or commodity..."
              value={searchTerm}
              onChange={(e) => setSearchTerm(e.target.value)}
              className="w-full pl-9 pr-3 py-1.5 text-xs bg-white border border-slate-200 rounded-xl text-slate-800 placeholder-slate-400 focus:outline-none focus:ring-1 focus:ring-emerald-500"
            />
          </div>

          {/* Warehouse Filter */}
          <select
            value={selectedWarehouseId}
            onChange={(e) => {
              setSelectedWarehouseId(e.target.value);
              setPage(0);
            }}
            className="text-xs bg-white border border-slate-200 rounded-xl px-2.5 py-1.5 text-slate-700 focus:outline-none focus:ring-1 focus:ring-emerald-500"
          >
            <option value="">All Facilities</option>
            {warehouses?.map((wh) => (
              <option key={wh.id} value={wh.id}>
                {wh.name} ({wh.code})
              </option>
            ))}
          </select>

          {/* Customer Filter */}
          <select
            value={selectedCustomerId}
            onChange={(e) => {
              setSelectedCustomerId(e.target.value);
              setPage(0);
            }}
            className="text-xs bg-white border border-slate-200 rounded-xl px-2.5 py-1.5 text-slate-700 focus:outline-none focus:ring-1 focus:ring-emerald-500 max-w-[180px] truncate"
          >
            <option value="">All Customers</option>
            {customersResponse?.items.map((cust) => (
              <option key={cust.id} value={cust.id}>
                {cust.name} ({cust.code})
              </option>
            ))}
          </select>

          {/* Status Filter */}
          <select
            value={selectedStatus}
            onChange={(e) => {
              setSelectedStatus(e.target.value);
              setPage(0);
            }}
            className="text-xs bg-white border border-slate-200 rounded-xl px-2.5 py-1.5 text-slate-700 focus:outline-none focus:ring-1 focus:ring-emerald-500"
          >
            <option value="ALL">All Statuses</option>
            <option value="ACTIVE">Active</option>
            <option value="QUARANTINE">Quarantine</option>
            <option value="DAMAGED">Damaged</option>
            <option value="DEPLETED">Depleted</option>
          </select>
        </div>

        {/* Refresh Action */}
        <button
          type="button"
          onClick={() => refetch()}
          disabled={isFetching}
          className="p-1.5 rounded-lg border border-slate-200 bg-white text-slate-600 hover:text-slate-900 hover:bg-slate-50 transition-colors"
          title="Refresh batches"
        >
          <RefreshCw className={`h-4 w-4 ${isFetching ? 'animate-spin text-emerald-600' : ''}`} />
        </button>
      </div>

      {/* Batches Table */}
      {isLoading ? (
        <div className="py-20 flex justify-center">
          <LoadingSpinner size="lg" message="Loading produce batches..." />
        </div>
      ) : isError ? (
        <div className="p-4">
          <ErrorAlert
            title="Failed to Load Inventory Batches"
            message={error instanceof Error ? error.message : 'Error fetching batch data.'}
          />
        </div>
      ) : filteredBatches.length === 0 ? (
        <div className="py-12">
          <EmptyState
            title="No Produce Batches Found"
            description={
              searchTerm || selectedWarehouseId || selectedCustomerId || selectedStatus !== 'ALL'
                ? 'No batches match the applied filters. Try adjusting your search criteria.'
                : 'No inventory batches exist in the system yet. Batches are created automatically when Goods Receipts (GRN) are approved.'
            }
          />
        </div>
      ) : (
        <div className="overflow-x-auto">
          <table className="w-full text-left text-xs border-collapse">
            <thead>
              <tr className="bg-slate-50/75 text-slate-500 font-semibold border-b border-slate-200 uppercase tracking-wider text-[11px]">
                <th className="py-3 px-4">Batch Number</th>
                <th className="py-3 px-4">Commodity & Variety</th>
                <th className="py-3 px-4">Customer</th>
                <th className="py-3 px-4 text-right">Physical Quantity</th>
                <th className="py-3 px-4">Status</th>
                <th className="py-3 px-4">Storage Slot(s)</th>
                <th className="py-3 px-4">Received Date</th>
                {onInitiateTransfer && <th className="py-3 px-4 text-right">Action</th>}
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100 text-slate-700">
              {filteredBatches.map((batch) => {
                const isDepleted = batch.status === 'DEPLETED';

                return (
                  <tr key={batch.id} className="hover:bg-slate-50/70 transition-colors">
                    {/* Batch Number */}
                    <td className="py-3 px-4 font-mono font-bold text-slate-900">
                      {batch.batch_number}
                    </td>

                    {/* Commodity & Variety */}
                    <td className="py-3 px-4">
                      <div className="font-semibold text-slate-900">{batch.commodity}</div>
                      <div className="text-[11px] text-slate-500 flex items-center gap-1.5 mt-0.5">
                        <span>{batch.variety}</span>
                        {batch.grade && (
                          <span className="inline-flex items-center px-1.5 py-0.2 rounded text-[10px] bg-slate-100 text-slate-600 font-medium">
                            {batch.grade}
                          </span>
                        )}
                      </div>
                    </td>

                    {/* Customer */}
                    <td className="py-3 px-4 font-medium text-slate-800">
                      {batch.customer_name || '—'}
                    </td>

                    {/* Physical Balance */}
                    <td className="py-3 px-4 text-right">
                      <div
                        className={`font-mono font-bold ${
                          isDepleted ? 'text-slate-400' : 'text-slate-900'
                        }`}
                      >
                        {formatDecimal(batch.current_quantity)} {batch.unit}
                      </div>
                      <div className="text-[10px] text-slate-400 font-mono">
                        Orig: {formatDecimal(batch.original_quantity)}
                      </div>
                    </td>

                    {/* Status */}
                    <td className="py-3 px-4">{getStatusBadge(batch.status)}</td>

                    {/* Storage Locations */}
                    <td className="py-3 px-4">
                      {batch.locations && batch.locations.length > 0 ? (
                        <div className="flex flex-wrap gap-1 max-w-xs">
                          {batch.locations.map((loc) => (
                            <span
                              key={loc.id}
                              className="inline-flex items-center px-2 py-0.5 rounded-md text-[11px] font-mono font-medium bg-slate-100 text-slate-700 border border-slate-200"
                              title={`${loc.storage_slot_code || 'Slot'}: ${formatDecimal(loc.current_quantity)} ${loc.unit}`}
                            >
                              <span className="text-emerald-700 font-bold mr-1">
                                {loc.storage_slot_code || 'Slot'}
                              </span>
                              <span className="text-slate-500">
                                ({formatDecimal(loc.current_quantity)})
                              </span>
                            </span>
                          ))}
                        </div>
                      ) : (
                        <span className="text-slate-400 italic">Unassigned</span>
                      )}
                    </td>

                    {/* Received Date */}
                    <td className="py-3 px-4 font-mono text-slate-500 text-[11px]">
                      {batch.received_date || '—'}
                    </td>

                    {/* Action */}
                    {onInitiateTransfer && (
                      <td className="py-3 px-4 text-right">
                        {!isDepleted && (
                          <button
                            type="button"
                            onClick={() => {
                              const firstLoc =
                                batch.locations && batch.locations.length > 0
                                  ? batch.locations[0]
                                  : undefined;
                              onInitiateTransfer({
                                warehouseId: selectedWarehouseId || undefined,
                                slotId: firstLoc?.storage_slot_id,
                                batchId: batch.id,
                              });
                            }}
                            className="inline-flex items-center gap-1 px-2.5 py-1 rounded-md text-[11px] font-semibold bg-emerald-50 text-emerald-700 hover:bg-emerald-100 border border-emerald-200 transition-colors"
                            title="Initiate stock transfer for this batch"
                          >
                            <ArrowLeftRight className="h-3 w-3" />
                            <span>Transfer</span>
                          </button>
                        )}
                      </td>
                    )}
                  </tr>
                );
              })}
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
            of <strong className="text-slate-900">{total}</strong> batches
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
