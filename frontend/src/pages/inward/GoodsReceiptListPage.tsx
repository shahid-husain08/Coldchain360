import React, { useState, useMemo } from 'react';
import { useNavigate } from 'react-router-dom';
import { Plus, Search, ChevronLeft, ChevronRight, X, Truck } from 'lucide-react';
import { useAuth } from '../../context/AuthContext';
import { useGoodsReceipts } from '../../hooks/useGoodsReceipts';
import { useCustomers } from '../../hooks/useCustomers';
import { useWarehouses } from '../../hooks/useWarehouses';
import { GoodsReceiptStatus } from '../../types/goodsReceipt';
import { PageHeader } from '../../components/common/PageHeader';
import { Button } from '../../components/common/Button';
import { Input } from '../../components/common/Input';
import { Select } from '../../components/common/Select';
import { LoadingSpinner } from '../../components/common/LoadingSpinner';
import { ErrorAlert } from '../../components/common/ErrorAlert';
import { EmptyState } from '../../components/common/EmptyState';
import { GRNStatusBadge } from '../../components/inward/GRNStatusBadge';
import { GoodsReceiptFormModal } from '../../components/inward/GoodsReceiptFormModal';
import { formatDecimal, addDecimals } from '../../utils/decimal';

export const GoodsReceiptListPage: React.FC = () => {
  const navigate = useNavigate();
  const { role } = useAuth();
  // OWNER, WAREHOUSE_MANAGER, and STAFF can create/edit GRN drafts
  const canCreate = role === 'OWNER' || role === 'WAREHOUSE_MANAGER' || role === 'STAFF';

  // Filters State
  const [searchTerm, setSearchTerm] = useState('');
  const [debouncedSearch, setDebouncedSearch] = useState('');
  const [statusFilter, setStatusFilter] = useState<GoodsReceiptStatus | 'ALL'>('ALL');
  const [customerFilter, setCustomerFilter] = useState('');
  const [warehouseFilter, setWarehouseFilter] = useState('');
  const [dateFrom, setDateFrom] = useState('');
  const [dateTo, setDateTo] = useState('');

  // Pagination State
  const [page, setPage] = useState(1);
  const pageSize = 15;

  // Modal State
  const [isCreateModalOpen, setIsCreateModalOpen] = useState(false);

  // Debounce search
  React.useEffect(() => {
    const handler = setTimeout(() => {
      setDebouncedSearch(searchTerm);
      setPage(1);
    }, 300);
    return () => clearTimeout(handler);
  }, [searchTerm]);

  // Query Goods Receipts with Backend Filters & Pagination
  const queryParams = useMemo(() => {
    return {
      limit: pageSize,
      offset: (page - 1) * pageSize,
      status: statusFilter !== 'ALL' ? statusFilter : undefined,
      customer_id: customerFilter || undefined,
      warehouse_id: warehouseFilter || undefined,
      grn_number: debouncedSearch ? debouncedSearch : undefined,
      vehicle_number: debouncedSearch ? debouncedSearch : undefined,
      date_from: dateFrom || undefined,
      date_to: dateTo || undefined,
    };
  }, [page, pageSize, statusFilter, customerFilter, warehouseFilter, debouncedSearch, dateFrom, dateTo]);

  const { data: grnResponse, isLoading, isError, error, refetch } = useGoodsReceipts(queryParams);

  // Auxiliary data for customer/warehouse name lookup
  const { data: customerListResponse } = useCustomers({ limit: 100 });
  const { data: warehouses } = useWarehouses();

  const customerMap = useMemo(() => {
    const map = new Map<string, string>();
    customerListResponse?.items.forEach((c) => map.set(c.id, c.name));
    return map;
  }, [customerListResponse]);

  const warehouseMap = useMemo(() => {
    const map = new Map<string, string>();
    warehouses?.forEach((w) => map.set(w.id, w.name));
    return map;
  }, [warehouses]);

  const totalPages = grnResponse ? Math.ceil(grnResponse.total / pageSize) : 0;

  const handleResetFilters = () => {
    setSearchTerm('');
    setStatusFilter('ALL');
    setCustomerFilter('');
    setWarehouseFilter('');
    setDateFrom('');
    setDateTo('');
    setPage(1);
  };

  const hasActiveFilters =
    Boolean(searchTerm) ||
    statusFilter !== 'ALL' ||
    Boolean(customerFilter) ||
    Boolean(warehouseFilter) ||
    Boolean(dateFrom) ||
    Boolean(dateTo);

  return (
    <div className="space-y-6">
      {/* Top Header */}
      <PageHeader
        title="Inward Goods Receipts (GRN)"
        subtitle="Manage gate intake, weighbridge records, produce tallies, and putaway stock approval"
        actionSlot={
          canCreate ? (
            <Button onClick={() => setIsCreateModalOpen(true)}>
              <Plus className="h-4 w-4 mr-2" />
              New Goods Receipt
            </Button>
          ) : undefined
        }
      />

      {/* Status Filter Tabs */}
      <div className="flex border-b border-slate-200 space-x-4 overflow-x-auto">
        {(['ALL', 'DRAFT', 'APPROVED', 'REJECTED', 'CANCELLED'] as const).map((tab) => (
          <button
            key={tab}
            onClick={() => {
              setStatusFilter(tab);
              setPage(1);
            }}
            className={`pb-3 text-xs font-semibold uppercase tracking-wider transition-colors border-b-2 whitespace-nowrap px-1 ${
              statusFilter === tab
                ? 'border-indigo-600 text-indigo-600'
                : 'border-transparent text-slate-500 hover:text-slate-700 hover:border-slate-300'
            }`}
          >
            {tab === 'ALL' ? 'All Receipts' : tab}
          </button>
        ))}
      </div>

      {/* Filter Bar */}
      <div className="bg-white p-4 rounded-xl border border-slate-200/80 shadow-sm space-y-3">
        <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-5 gap-3">
          {/* Search Input */}
          <div className="lg:col-span-2">
            <Input
              placeholder="Search by GRN # or Vehicle #"
              value={searchTerm}
              onChange={(e) => setSearchTerm(e.target.value)}
              leftIcon={<Search className="h-4 w-4 text-slate-400" />}
            />
          </div>

          {/* Customer Filter */}
          <Select
            value={customerFilter}
            onChange={(e) => {
              setCustomerFilter(e.target.value);
              setPage(1);
            }}
            options={[
              { value: '', label: 'All Customers' },
              ...(customerListResponse?.items.map((c) => ({
                value: c.id,
                label: c.name,
              })) || []),
            ]}
          />

          {/* Warehouse Facility Filter */}
          <Select
            value={warehouseFilter}
            onChange={(e) => {
              setWarehouseFilter(e.target.value);
              setPage(1);
            }}
            options={[
              { value: '', label: 'All Warehouses' },
              ...(warehouses?.map((w) => ({
                value: w.id,
                label: w.name,
              })) || []),
            ]}
          />

          {/* Date From */}
          <Input
            type="date"
            placeholder="From Date"
            value={dateFrom}
            onChange={(e) => {
              setDateFrom(e.target.value);
              setPage(1);
            }}
          />
        </div>

        {/* Second row filters & active filter indicators */}
        <div className="flex flex-wrap items-center justify-between gap-2 pt-2 border-t border-slate-100 text-xs">
          <div className="flex items-center gap-3">
            <div className="flex items-center gap-1.5">
              <span className="text-slate-500 font-medium">To Date:</span>
              <input
                type="date"
                value={dateTo}
                onChange={(e) => {
                  setDateTo(e.target.value);
                  setPage(1);
                }}
                className="px-2 py-1 text-xs border border-slate-200 rounded-lg focus:outline-none focus:ring-1 focus:ring-indigo-500"
              />
            </div>
            {hasActiveFilters && (
              <button
                onClick={handleResetFilters}
                className="inline-flex items-center text-xs text-rose-600 hover:text-rose-700 font-medium"
              >
                <X className="h-3.5 w-3.5 mr-1" />
                Reset Filters
              </button>
            )}
          </div>

          {grnResponse && (
            <span className="text-slate-500">
              Showing{' '}
              <strong className="text-slate-700">
                {grnResponse.total === 0 ? 0 : grnResponse.offset + 1}
              </strong>{' '}
              to{' '}
              <strong className="text-slate-700">
                {Math.min(grnResponse.offset + grnResponse.items.length, grnResponse.total)}
              </strong>{' '}
              of <strong className="text-slate-700">{grnResponse.total}</strong> receipts
            </span>
          )}
        </div>
      </div>

      {/* Error View */}
      {isError && (
        <ErrorAlert
          title="Failed to Load Goods Receipts"
          message={error instanceof Error ? error.message : 'Unknown network error occurred'}
          onRetry={() => refetch()}
        />
      )}

      {/* Loading View */}
      {isLoading && (
        <div className="py-16 flex justify-center">
          <LoadingSpinner size="lg" message="Loading goods receipts..." />
        </div>
      )}

      {/* Empty State */}
      {!isLoading && !isError && grnResponse?.items.length === 0 && (
        <EmptyState
          title="No goods receipts found"
          description={
            hasActiveFilters
              ? 'No goods receipts match the selected filters. Try clearing filters to see more results.'
              : 'No goods receipt notes have been recorded yet. Click below to intake your first inward delivery.'
          }
          actionLabel={canCreate && !hasActiveFilters ? 'New Goods Receipt' : undefined}
          onAction={canCreate && !hasActiveFilters ? () => setIsCreateModalOpen(true) : undefined}
        />
      )}

      {/* GRN Directory Table */}
      {!isLoading && !isError && grnResponse && grnResponse.items.length > 0 && (
        <div className="bg-white rounded-xl border border-slate-200/80 shadow-sm overflow-hidden">
          <div className="overflow-x-auto">
            <table className="w-full text-left border-collapse text-xs">
              <thead>
                <tr className="border-b border-slate-200 bg-slate-50/75 text-slate-500 font-semibold uppercase tracking-wider">
                  <th className="py-3 px-4">GRN #</th>
                  <th className="py-3 px-4">Received At</th>
                  <th className="py-3 px-4">Vehicle & Driver</th>
                  <th className="py-3 px-4">Customer & Facility</th>
                  <th className="py-3 px-4">Intake Type</th>
                  <th className="py-3 px-4 text-right">Net Weight</th>
                  <th className="py-3 px-4">Produce Tally</th>
                  <th className="py-3 px-4 text-center">Status</th>
                  <th className="py-3 px-4 text-right">Action</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100 text-slate-700">
                {grnResponse.items.map((receipt) => {
                  const customerName =
                    customerMap.get(receipt.customer_id) || `Customer ${receipt.customer_id.slice(0, 8)}`;
                  const warehouseName = receipt.warehouse_id
                    ? warehouseMap.get(receipt.warehouse_id) || 'Warehouse Facility'
                    : 'Facility';

                  const totalContainers = addDecimals(...receipt.lines.map((l) => l.quantity));
                  const distinctUnits = Array.from(new Set(receipt.lines.map((l) => l.unit))).join(', ');
                  const commoditySummary = Array.from(new Set(receipt.lines.map((l) => l.commodity))).join(', ');

                  return (
                    <tr
                      key={receipt.id}
                      className="hover:bg-slate-50/60 transition-colors cursor-pointer"
                      onClick={() => navigate(`/inward/${receipt.id}`)}
                    >
                      {/* GRN Number */}
                      <td className="py-3 px-4">
                        <span className="font-mono font-bold text-indigo-600 block">
                          {receipt.grn_number}
                        </span>
                        {receipt.weighbridge_slip_number && (
                          <span className="text-[10px] text-slate-400 font-mono block">
                            Slip: {receipt.weighbridge_slip_number}
                          </span>
                        )}
                      </td>

                      {/* Received Date & Time */}
                      <td className="py-3 px-4 whitespace-nowrap">
                        <span className="font-medium text-slate-900 block">
                          {new Date(receipt.received_at).toLocaleDateString(undefined, {
                            year: 'numeric',
                            month: 'short',
                            day: 'numeric',
                          })}
                        </span>
                        <span className="text-[11px] text-slate-400 block">
                          {new Date(receipt.received_at).toLocaleTimeString(undefined, {
                            hour: '2-digit',
                            minute: '2-digit',
                          })}
                        </span>
                      </td>

                      {/* Vehicle & Driver */}
                      <td className="py-3 px-4">
                        <div className="flex items-center gap-1.5 font-semibold text-slate-900">
                          <Truck className="h-3.5 w-3.5 text-slate-400 shrink-0" />
                          <span className="font-mono">{receipt.vehicle_number}</span>
                        </div>
                        {receipt.driver_name ? (
                          <span className="text-[11px] text-slate-500 block truncate max-w-[150px]">
                            {receipt.driver_name}
                          </span>
                        ) : (
                          <span className="text-[10px] text-slate-400 italic">No driver noted</span>
                        )}
                      </td>

                      {/* Customer & Facility */}
                      <td className="py-3 px-4">
                        <span className="font-medium text-slate-900 block truncate max-w-[180px]">
                          {customerName}
                        </span>
                        <span className="text-[11px] text-slate-400 block truncate max-w-[180px]">
                          {warehouseName}
                        </span>
                      </td>

                      {/* Intake Type: Booked vs Walk-in */}
                      <td className="py-3 px-4">
                        {receipt.booking_id ? (
                          <span className="inline-flex items-center px-2 py-0.5 rounded-full text-[10px] font-semibold bg-sky-50 text-sky-700 border border-sky-200">
                            Booked
                          </span>
                        ) : (
                          <span className="inline-flex items-center px-2 py-0.5 rounded-full text-[10px] font-semibold bg-amber-50 text-amber-700 border border-amber-200">
                            Walk-in
                          </span>
                        )}
                      </td>

                      {/* Net Weighbridge Weight */}
                      <td className="py-3 px-4 text-right whitespace-nowrap">
                        <span className="font-bold font-mono text-slate-900 block">
                          {formatDecimal(receipt.net_weight)} {receipt.weight_unit}
                        </span>
                        <span className="text-[10px] text-slate-400 block">
                          G: {formatDecimal(receipt.gross_weight)} | T: {formatDecimal(receipt.tare_weight)}
                        </span>
                      </td>

                      {/* Produce Tally */}
                      <td className="py-3 px-4">
                        <span className="font-semibold text-slate-900 block">
                          {formatDecimal(totalContainers)} {distinctUnits}
                        </span>
                        <span className="text-[11px] text-slate-500 block truncate max-w-[160px]">
                          {commoditySummary || `${receipt.lines.length} items`} ({receipt.lines.length} lines)
                        </span>
                      </td>

                      {/* Status */}
                      <td className="py-3 px-4 text-center whitespace-nowrap">
                        <GRNStatusBadge status={receipt.status} />
                      </td>

                      {/* Actions */}
                      <td
                        className="py-3 px-4 text-right whitespace-nowrap"
                        onClick={(e) => e.stopPropagation()}
                      >
                        <Button
                          variant="outline"
                          size="sm"
                          onClick={() => navigate(`/inward/${receipt.id}`)}
                        >
                          View
                        </Button>
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>

          {/* Server-Side Pagination Footer */}
          {totalPages > 1 && (
            <div className="flex items-center justify-between px-4 py-3 border-t border-slate-200 bg-slate-50/50">
              <span className="text-xs text-slate-500">
                Page <strong className="text-slate-800">{page}</strong> of{' '}
                <strong className="text-slate-800">{totalPages}</strong>
              </span>
              <div className="flex items-center space-x-2">
                <Button
                  variant="outline"
                  size="sm"
                  disabled={page <= 1}
                  onClick={() => setPage((p) => Math.max(p - 1, 1))}
                >
                  <ChevronLeft className="h-4 w-4 mr-1" />
                  Previous
                </Button>
                <Button
                  variant="outline"
                  size="sm"
                  disabled={page >= totalPages}
                  onClick={() => setPage((p) => Math.min(p + 1, totalPages))}
                >
                  Next
                  <ChevronRight className="h-4 w-4 ml-1" />
                </Button>
              </div>
            </div>
          )}
        </div>
      )}

      {/* Inward GRN Create Modal */}
      {isCreateModalOpen && (
        <GoodsReceiptFormModal
          isOpen={isCreateModalOpen}
          onClose={() => setIsCreateModalOpen(false)}
          onSuccess={() => {
            setIsCreateModalOpen(false);
            refetch();
          }}
        />
      )}
    </div>
  );
};
