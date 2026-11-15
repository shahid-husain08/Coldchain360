import React, { useState, useMemo } from 'react';
import {
  ArrowDownToLine,
  Download,
  Search,
  RefreshCw,
  Truck,
  Scale,
  AlertCircle,
  X,
  Eye,
  Package,
  CheckCircle2,
  Clock,
  ChevronLeft,
  ChevronRight,
} from 'lucide-react';
import { useCustomerInward } from '../../hooks/usePortal';
import { portalApi } from '../../api/portalApi';
import { Badge } from '../../components/common/Badge';
import { formatDecimal, addDecimals } from '../../utils/decimal';
import { InwardHistoryItem } from '../../types/portal';
import { PortalInwardDetailModal } from '../../components/portal/PortalInwardDetailModal';

export const PortalInwardPage: React.FC = () => {
  const [vehicleSearch, setVehicleSearch] = useState('');
  const [commoditySearch, setCommoditySearch] = useState('');
  const [statusFilter, setStatusFilter] = useState<string>('');
  const [fromDate, setFromDate] = useState<string>('');
  const [toDate, setToDate] = useState<string>('');
  const [pageSize, setPageSize] = useState<number>(25);
  const [pageOffset, setPageOffset] = useState<number>(0);
  const [isExporting, setIsExporting] = useState(false);
  const [selectedGrn, setSelectedGrn] = useState<InwardHistoryItem | null>(null);

  // Active query filters
  const activeParams = useMemo(() => {
    return {
      vehicle_number: vehicleSearch.trim() || undefined,
      commodity: commoditySearch.trim() || undefined,
      status: statusFilter || undefined,
      from_date: fromDate || undefined,
      to_date: toDate || undefined,
      limit: pageSize,
      offset: pageOffset,
    };
  }, [vehicleSearch, commoditySearch, statusFilter, fromDate, toDate, pageSize, pageOffset]);

  const {
    data: inwardData,
    isLoading,
    error,
    refetch,
    isFetching,
  } = useCustomerInward(activeParams);

  const handleExport = async () => {
    setIsExporting(true);
    try {
      await portalApi.exportCustomerInwardCsv({
        vehicle_number: vehicleSearch.trim() || undefined,
        commodity: commoditySearch.trim() || undefined,
        status: statusFilter || undefined,
        from_date: fromDate || undefined,
        to_date: toDate || undefined,
      });
    } catch {
      // Error handling managed within exportCustomerInwardCsv/downloadBlob
    } finally {
      setIsExporting(false);
    }
  };

  const handleClearFilters = () => {
    setVehicleSearch('');
    setCommoditySearch('');
    setStatusFilter('');
    setFromDate('');
    setToDate('');
    setPageOffset(0);
  };

  const hasActiveFilters = Boolean(
    vehicleSearch.trim() || commoditySearch.trim() || statusFilter || fromDate || toDate
  );

  const getStatusBadge = (status: string) => {
    switch (status) {
      case 'APPROVED':
        return <Badge variant="success">APPROVED</Badge>;
      case 'DRAFT':
        return <Badge variant="warning">DRAFT INTAKE</Badge>;
      case 'CANCELLED':
        return <Badge variant="danger">CANCELLED</Badge>;
      default:
        return <Badge variant="neutral">{status}</Badge>;
    }
  };

  const totalReceipts = inwardData?.total || 0;
  const items = inwardData?.items || [];

  // Summary Metrics calculated from loaded items
  const summaryMetrics = useMemo(() => {
    let approvedCount = 0;
    let draftCount = 0;
    let totalNetWeightKg = '0.00';
    let totalProduceQty = '0.00';
    let primaryProduceUnit = 'BAGS';

    for (const item of items) {
      if (item.status === 'APPROVED') {
        approvedCount += 1;
      } else if (item.status === 'DRAFT') {
        draftCount += 1;
      }
      totalNetWeightKg = addDecimals(totalNetWeightKg, item.net_weight);
      totalProduceQty = addDecimals(totalProduceQty, item.total_produce_quantity);
      if (item.produce_unit) {
        primaryProduceUnit = item.produce_unit;
      }
    }

    return {
      approvedCount,
      draftCount,
      totalNetWeightKg,
      totalProduceQty,
      primaryProduceUnit,
    };
  }, [items]);

  const currentPage = Math.floor(pageOffset / pageSize) + 1;
  const totalPages = Math.max(1, Math.ceil(totalReceipts / pageSize));

  return (
    <div className="space-y-6">
      {/* Header */}
      <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-4">
        <div>
          <h1 className="text-xl font-bold text-slate-900 tracking-tight">Inward Goods Receipt History</h1>
          <p className="text-xs text-slate-500 mt-0.5">
            Arrival dock receipts, certified weighbridge gross/tare/net scale logs, and produce tally counts
          </p>
        </div>
        <div className="flex items-center gap-2">
          <button
            onClick={() => refetch()}
            disabled={isFetching}
            className="p-2 rounded-xl border border-slate-200/80 bg-white hover:bg-slate-50 text-slate-600 text-xs font-medium transition-colors disabled:opacity-50"
            title="Refresh inward receipts"
            type="button"
          >
            <RefreshCw className={`h-4 w-4 ${isFetching ? 'animate-spin text-emerald-600' : ''}`} />
          </button>
          <button
            onClick={handleExport}
            disabled={isExporting || totalReceipts === 0}
            className="inline-flex items-center gap-1.5 px-3.5 py-2 rounded-xl border border-slate-200/80 bg-white hover:bg-slate-50 text-slate-700 text-xs font-semibold shadow-sm transition-colors disabled:opacity-50"
            type="button"
          >
            <Download className="h-4 w-4" />
            <span>{isExporting ? 'Exporting...' : 'Export Receipts CSV'}</span>
          </button>
        </div>
      </div>

      {/* Dock Intake Invariant Notice */}
      <div className="p-4 rounded-2xl bg-slate-50 border border-slate-200/80 flex items-start gap-3 text-xs text-slate-700">
        <Scale className="h-4 w-4 text-emerald-600 mt-0.5 shrink-0" />
        <div>
          <span className="font-semibold text-slate-900">Dock & Weighbridge Invariant:</span> Draft Goods Receipts (GRN)
          record physical arrival scale weights. Physical inventory batches and ledger entries are activated atomically only
          upon warehouse manager approval.
        </div>
      </div>

      {/* Summary KPI Cards */}
      <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
        <div className="p-4 rounded-2xl bg-white border border-slate-200/80 shadow-sm">
          <div className="flex items-center justify-between">
            <span className="text-xs font-semibold text-slate-500">Total Goods Receipts</span>
            <div className="h-8 w-8 rounded-xl bg-slate-100 text-slate-700 flex items-center justify-center">
              <ArrowDownToLine className="h-4 w-4" />
            </div>
          </div>
          <div className="mt-2 flex items-baseline gap-2">
            <span className="text-2xl font-bold tracking-tight text-slate-900 font-mono">
              {totalReceipts}
            </span>
            <span className="text-xs text-slate-400">recorded receipts</span>
          </div>
        </div>

        <div className="p-4 rounded-2xl bg-white border border-slate-200/80 shadow-sm">
          <div className="flex items-center justify-between">
            <span className="text-xs font-semibold text-slate-500">Certified Net Weight</span>
            <div className="h-8 w-8 rounded-xl bg-emerald-50 text-emerald-700 flex items-center justify-center">
              <Scale className="h-4 w-4" />
            </div>
          </div>
          <div className="mt-2 flex items-baseline gap-2">
            <span className="text-2xl font-bold tracking-tight text-slate-900 font-mono">
              {formatDecimal(summaryMetrics.totalNetWeightKg)}
            </span>
            <span className="text-xs font-semibold text-emerald-700">KG</span>
          </div>
          <div className="text-[10px] text-slate-400 mt-0.5">Page tally certified load</div>
        </div>

        <div className="p-4 rounded-2xl bg-white border border-slate-200/80 shadow-sm">
          <div className="flex items-center justify-between">
            <span className="text-xs font-semibold text-slate-500">Produce Tally Received</span>
            <div className="h-8 w-8 rounded-xl bg-blue-50 text-blue-700 flex items-center justify-center">
              <Package className="h-4 w-4" />
            </div>
          </div>
          <div className="mt-2 flex items-baseline gap-2">
            <span className="text-2xl font-bold tracking-tight text-slate-900 font-mono">
              {formatDecimal(summaryMetrics.totalProduceQty)}
            </span>
            <span className="text-xs font-semibold text-blue-700 uppercase">
              {summaryMetrics.primaryProduceUnit}
            </span>
          </div>
          <div className="text-[10px] text-slate-400 mt-0.5">Physical intake package count</div>
        </div>

        <div className="p-4 rounded-2xl bg-white border border-slate-200/80 shadow-sm">
          <div className="flex items-center justify-between">
            <span className="text-xs font-semibold text-slate-500">Receipts Status</span>
            <div className="h-8 w-8 rounded-xl bg-amber-50 text-amber-700 flex items-center justify-center">
              <CheckCircle2 className="h-4 w-4" />
            </div>
          </div>
          <div className="mt-2 flex items-center gap-3">
            <div className="flex items-center gap-1.5">
              <CheckCircle2 className="h-3.5 w-3.5 text-emerald-600" />
              <span className="font-mono text-sm font-bold text-slate-900">{summaryMetrics.approvedCount}</span>
              <span className="text-[11px] text-slate-400">Approved</span>
            </div>
            <div className="flex items-center gap-1.5">
              <Clock className="h-3.5 w-3.5 text-amber-600" />
              <span className="font-mono text-sm font-bold text-slate-900">{summaryMetrics.draftCount}</span>
              <span className="text-[11px] text-slate-400">Draft</span>
            </div>
          </div>
          <div className="text-[10px] text-slate-400 mt-1">On current page view</div>
        </div>
      </div>

      {error && (
        <div className="p-4 rounded-xl bg-rose-50 border border-rose-200 text-rose-700 text-xs flex items-center justify-between">
          <div className="flex items-center gap-2">
            <AlertCircle className="h-4 w-4 shrink-0" />
            <span>Unable to retrieve inward receipts history. Please check your network or try again.</span>
          </div>
          <button
            onClick={() => refetch()}
            className="px-3 py-1 rounded-lg bg-rose-100 hover:bg-rose-200 text-rose-800 font-semibold text-xs transition-colors"
          >
            Retry
          </button>
        </div>
      )}

      {/* Filter Toolbar */}
      <div className="p-4 rounded-2xl bg-white border border-slate-200/80 shadow-sm space-y-3">
        <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-5 gap-3">
          {/* Vehicle search */}
          <div className="relative">
            <Search className="absolute left-3 top-2.5 h-4 w-4 text-slate-400" />
            <input
              type="text"
              placeholder="Search vehicle number..."
              value={vehicleSearch}
              onChange={(e) => {
                setVehicleSearch(e.target.value);
                setPageOffset(0);
              }}
              className="w-full pl-9 pr-3 py-2 text-xs rounded-xl border border-slate-200 bg-slate-50/50 text-slate-900 placeholder:text-slate-400 focus:outline-none focus:ring-2 focus:ring-emerald-500"
            />
          </div>

          {/* Commodity search */}
          <div className="relative">
            <input
              type="text"
              placeholder="Filter by commodity (e.g. Potato)..."
              value={commoditySearch}
              onChange={(e) => {
                setCommoditySearch(e.target.value);
                setPageOffset(0);
              }}
              className="w-full px-3 py-2 text-xs rounded-xl border border-slate-200 bg-slate-50/50 text-slate-900 placeholder:text-slate-400 focus:outline-none focus:ring-2 focus:ring-emerald-500"
            />
          </div>

          {/* Status filter */}
          <div>
            <select
              title="Filter by receipt status"
              value={statusFilter}
              onChange={(e) => {
                setStatusFilter(e.target.value);
                setPageOffset(0);
              }}
              className="w-full py-2 px-3 text-xs rounded-xl border border-slate-200 bg-white text-slate-700 focus:outline-none focus:ring-2 focus:ring-emerald-500"
            >
              <option value="">All Receipt Statuses</option>
              <option value="APPROVED">APPROVED (Stock Activated)</option>
              <option value="DRAFT">DRAFT (Pending Approval)</option>
              <option value="CANCELLED">CANCELLED</option>
            </select>
          </div>

          {/* From Date */}
          <div className="relative">
            <input
              type="date"
              value={fromDate}
              onChange={(e) => {
                setFromDate(e.target.value);
                setPageOffset(0);
              }}
              title="From date filter"
              className="w-full py-2 px-3 text-xs rounded-xl border border-slate-200 bg-white text-slate-700 focus:outline-none focus:ring-2 focus:ring-emerald-500"
            />
          </div>

          {/* To Date */}
          <div className="relative">
            <input
              type="date"
              value={toDate}
              onChange={(e) => {
                setToDate(e.target.value);
                setPageOffset(0);
              }}
              title="To date filter"
              className="w-full py-2 px-3 text-xs rounded-xl border border-slate-200 bg-white text-slate-700 focus:outline-none focus:ring-2 focus:ring-emerald-500"
            />
          </div>
        </div>

        {/* Clear Filters CTA if active */}
        {hasActiveFilters && (
          <div className="flex items-center justify-between pt-2 border-t border-slate-100 text-xs">
            <span className="text-slate-500">Filtered inward history</span>
            <button
              onClick={handleClearFilters}
              type="button"
              className="inline-flex items-center gap-1 text-emerald-700 hover:text-emerald-800 font-semibold"
            >
              <X className="h-3.5 w-3.5" />
              <span>Clear all filters</span>
            </button>
          </div>
        )}
      </div>

      {/* Inward Receipts Table */}
      <div className="rounded-2xl border border-slate-200/80 bg-white shadow-sm overflow-hidden">
        <div className="px-5 py-3.5 border-b border-slate-200 flex items-center justify-between bg-slate-50/40">
          <div className="flex items-center gap-2">
            <ArrowDownToLine className="h-4 w-4 text-emerald-600" />
            <h2 className="text-xs font-bold uppercase tracking-wider text-slate-700">
              Goods Receipts ({totalReceipts})
            </h2>
          </div>
          <div className="text-[11px] text-slate-400">
            Weighbridge weights recorded separately from produce package counts
          </div>
        </div>

        <div className="overflow-x-auto">
          <table className="w-full text-xs text-left">
            <thead className="bg-slate-50 text-slate-500 uppercase tracking-wider text-[10px] border-b border-slate-200">
              <tr>
                <th className="py-3 px-4">GRN #</th>
                <th className="py-3 px-4">Transport Logistics</th>
                <th className="py-3 px-4">Weighbridge Weights</th>
                <th className="py-3 px-4 text-right">Produce Received</th>
                <th className="py-3 px-4">Linked Booking</th>
                <th className="py-3 px-4">Dock Arrival Date</th>
                <th className="py-3 px-4 text-center">Receipt Status</th>
                <th className="py-3 px-4 text-center">Action</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100">
              {isLoading ? (
                <tr>
                  <td colSpan={8} className="py-12 text-center text-slate-400">
                    <div className="inline-block animate-spin rounded-full h-6 w-6 border-b-2 border-emerald-600"></div>
                    <p className="mt-2 text-xs">Loading dock receipts...</p>
                  </td>
                </tr>
              ) : items.length > 0 ? (
                items.map((grn) => (
                  <tr key={grn.grn_id} className="hover:bg-slate-50/60 transition-colors">
                    <td className="py-3 px-4 font-mono font-semibold text-slate-900">
                      {grn.grn_number}
                    </td>
                    <td className="py-3 px-4">
                      <div className="font-semibold text-slate-900 flex items-center gap-1.5">
                        <Truck className="h-3.5 w-3.5 text-slate-400" />
                        <span>{grn.vehicle_number}</span>
                      </div>
                      {grn.driver_name && (
                        <div className="text-[11px] text-slate-500">Driver: {grn.driver_name}</div>
                      )}
                    </td>
                    <td className="py-3 px-4 font-mono text-slate-700">
                      <div>
                        Net: <span className="font-bold text-slate-900">{formatDecimal(grn.net_weight)} {grn.weight_unit}</span>
                      </div>
                      <div className="text-[10px] text-slate-400">
                        Gross: {formatDecimal(grn.gross_weight)} • Tare: {formatDecimal(grn.tare_weight)}
                      </div>
                    </td>
                    <td className="py-3 px-4 text-right font-mono font-bold text-emerald-800 text-sm">
                      {formatDecimal(grn.total_produce_quantity)} {grn.produce_unit}
                      <div className="text-[10px] text-slate-400 font-normal">
                        {grn.lines_count} produce line(s)
                      </div>
                    </td>
                    <td className="py-3 px-4 text-slate-600">
                      {grn.booking_number ? (
                        <span className="font-mono font-medium text-slate-800">#{grn.booking_number}</span>
                      ) : (
                        <span className="text-slate-400 italic">Walk-in Intake</span>
                      )}
                    </td>
                    <td className="py-3 px-4 text-slate-600">
                      <div>{new Date(grn.received_at).toLocaleDateString()}</div>
                      {grn.approved_at && (
                        <div className="text-[10px] text-emerald-700">
                          Approved: {new Date(grn.approved_at).toLocaleDateString()}
                        </div>
                      )}
                    </td>
                    <td className="py-3 px-4 text-center">
                      {getStatusBadge(grn.status)}
                    </td>
                    <td className="py-3 px-4 text-center">
                      <button
                        onClick={() => setSelectedGrn(grn)}
                        type="button"
                        className="inline-flex items-center gap-1 px-2.5 py-1.5 rounded-lg border border-slate-200 bg-white hover:bg-slate-50 text-slate-700 text-xs font-semibold shadow-xs transition-colors"
                        title="View Goods Receipt Details"
                      >
                        <Eye className="h-3.5 w-3.5 text-slate-500" />
                        <span>Details</span>
                      </button>
                    </td>
                  </tr>
                ))
              ) : (
                <tr>
                  <td colSpan={8} className="py-12 text-center text-slate-400">
                    <ArrowDownToLine className="h-8 w-8 mx-auto text-slate-300 mb-2" />
                    <p className="text-xs font-medium text-slate-600">No goods receipts found.</p>
                    <p className="text-[11px] text-slate-400 mt-0.5">
                      {hasActiveFilters
                        ? 'Try clearing active search or date filters.'
                        : 'No produce arrival receipts recorded for your account yet.'}
                    </p>
                    {hasActiveFilters && (
                      <button
                        onClick={handleClearFilters}
                        type="button"
                        className="mt-3 px-3 py-1.5 rounded-xl border border-slate-200 text-xs font-semibold text-slate-700 hover:bg-slate-50 transition-colors"
                      >
                        Clear Filters
                      </button>
                    )}
                  </td>
                </tr>
              )}
            </tbody>
          </table>
        </div>

        {/* Pagination Bar */}
        {totalReceipts > 0 && (
          <div className="px-5 py-3 border-t border-slate-200/80 bg-slate-50/50 flex flex-col sm:flex-row items-center justify-between gap-3 text-xs">
            <div className="text-slate-500">
              Showing <span className="font-semibold text-slate-800">{pageOffset + 1}</span> to{' '}
              <span className="font-semibold text-slate-800">
                {Math.min(pageOffset + pageSize, totalReceipts)}
              </span>{' '}
              of <span className="font-semibold text-slate-800">{totalReceipts}</span> goods receipts
            </div>

            <div className="flex items-center gap-3">
              <div className="flex items-center gap-1.5">
                <span className="text-slate-400 text-[11px]">Rows per page:</span>
                <select
                  title="Rows per page"
                  value={pageSize}
                  onChange={(e) => {
                    setPageSize(Number(e.target.value));
                    setPageOffset(0);
                  }}
                  className="py-1 px-2 text-xs rounded-lg border border-slate-200 bg-white text-slate-700 focus:outline-none focus:ring-1 focus:ring-emerald-500"
                >
                  <option value={10}>10</option>
                  <option value={25}>25</option>
                  <option value={50}>50</option>
                </select>
              </div>

              <div className="flex items-center gap-1">
                <button
                  onClick={() => setPageOffset(Math.max(0, pageOffset - pageSize))}
                  disabled={pageOffset === 0 || isLoading}
                  type="button"
                  aria-label="Previous Page"
                  className="p-1.5 rounded-lg border border-slate-200 bg-white hover:bg-slate-50 text-slate-600 disabled:opacity-40 disabled:cursor-not-allowed transition-colors"
                >
                  <ChevronLeft className="h-4 w-4" />
                </button>
                <span className="px-2 font-mono text-slate-600">
                  {currentPage} / {totalPages}
                </span>
                <button
                  onClick={() => setPageOffset(pageOffset + pageSize)}
                  disabled={pageOffset + pageSize >= totalReceipts || isLoading}
                  type="button"
                  aria-label="Next Page"
                  className="p-1.5 rounded-lg border border-slate-200 bg-white hover:bg-slate-50 text-slate-600 disabled:opacity-40 disabled:cursor-not-allowed transition-colors"
                >
                  <ChevronRight className="h-4 w-4" />
                </button>
              </div>
            </div>
          </div>
        )}
      </div>

      {/* Interactive Detail Modal */}
      <PortalInwardDetailModal
        grn={selectedGrn}
        isOpen={Boolean(selectedGrn)}
        onClose={() => setSelectedGrn(null)}
      />
    </div>
  );
};
