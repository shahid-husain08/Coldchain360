import React, { useState, useEffect, useCallback } from 'react';
import { useAuth } from '../../context/AuthContext';
import {
  BookingReportItem,
  ReportPageResponse,
  fetchReport,
  downloadReportCsv,
  BookingStatus,
} from '../../services/reportingApi';
import { ReportHeader } from '../../components/reports/ReportHeader';
import { ReportFilterBar } from '../../components/reports/ReportFilterBar';
import { ReportUnitSummaries } from '../../components/reports/ReportUnitSummaries';
import { ReportPagination } from '../../components/reports/ReportPagination';
import {
  LoadingSkeleton,
  EmptyState,
  ErrorState,
} from '../../components/reports/ReportStateViews';

export const BookingHistoryReport: React.FC = () => {
  const { isCustomer, token } = useAuth();

  const [data, setData] = useState<ReportPageResponse<BookingReportItem> | null>(null);
  const [loading, setLoading] = useState<boolean>(true);
  const [exporting, setExporting] = useState<boolean>(false);
  const [error, setError] = useState<string | null>(null);

  // Filters
  const [commodity, setCommodity] = useState<string>('');
  const [statusFilter, setStatusFilter] = useState<BookingStatus | ''>('');
  const [onlyActiveReservations, setOnlyActiveReservations] = useState<boolean>(false);
  const [fromDate, setFromDate] = useState<string>('');
  const [toDate, setToDate] = useState<string>('');
  const [limit, setLimit] = useState<number>(25);
  const [offset, setOffset] = useState<number>(0);

  const loadData = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const filters: Record<string, any> = {
        limit,
        offset,
      };
      if (commodity.trim()) filters.commodity = commodity.trim();
      if (statusFilter) filters.status = statusFilter;
      if (onlyActiveReservations) filters.only_active_reservations = true;
      if (fromDate) filters.from_date = fromDate;
      if (toDate) filters.to_date = toDate;

      const res = await fetchReport<BookingReportItem>('booking-history', filters, token);
      setData(res);
    } catch (err: any) {
      setError(err.message || 'Failed to fetch booking history report.');
      setData(null);
    } finally {
      setLoading(false);
    }
  }, [commodity, statusFilter, onlyActiveReservations, fromDate, toDate, limit, offset, token]);

  useEffect(() => {
    loadData();
  }, [loadData]);

  const handleExportCsv = async () => {
    setExporting(true);
    try {
      const filters: Record<string, any> = {};
      if (commodity.trim()) filters.commodity = commodity.trim();
      if (statusFilter) filters.status = statusFilter;
      if (onlyActiveReservations) filters.only_active_reservations = true;
      if (fromDate) filters.from_date = fromDate;
      if (toDate) filters.to_date = toDate;

      await downloadReportCsv(
        'booking-history',
        filters,
        'booking_history_report.csv',
        token
      );
    } catch (err: any) {
      alert(`CSV Export Failed: ${err.message}`);
    } finally {
      setExporting(false);
    }
  };

  const handleResetFilters = () => {
    setCommodity('');
    setStatusFilter('');
    setOnlyActiveReservations(false);
    setFromDate('');
    setToDate('');
    setOffset(0);
  };

  const getStatusBadge = (status: string) => {
    switch (status) {
      case 'CONFIRMED':
        return 'bg-emerald-50 text-emerald-700 border-emerald-200';
      case 'PARTIALLY_RECEIVED':
        return 'bg-blue-50 text-blue-700 border-blue-200';
      case 'PENDING':
        return 'bg-amber-50 text-amber-700 border-amber-200';
      case 'COMPLETED':
        return 'bg-slate-100 text-slate-700 border-slate-200';
      case 'CANCELLED':
        return 'bg-rose-50 text-rose-700 border-rose-200';
      case 'EXPIRED':
        return 'bg-zinc-100 text-zinc-600 border-zinc-300';
      default:
        return 'bg-slate-100 text-slate-700 border-slate-200';
    }
  };

  return (
    <div className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 py-8">
      <ReportHeader
        title="Booking & Inward Reservations"
        category="Bookings & Capacity"
        description="Commercial booking volumes alongside slot-allocation reserves, tracking physical arrivals and remaining space commitments."
        onRefresh={loadData}
        onExportCsv={handleExportCsv}
        loading={loading}
        exporting={exporting}
      />

      <ReportFilterBar
        commodity={commodity}
        onCommodityChange={(val) => {
          setCommodity(val);
          setOffset(0);
        }}
        fromDate={fromDate}
        toDate={toDate}
        onFromDateChange={(val) => {
          setFromDate(val);
          setOffset(0);
        }}
        onToDateChange={(val) => {
          setToDate(val);
          setOffset(0);
        }}
        onReset={handleResetFilters}
        onApply={loadData}
        showDateFilter={true}
        commodityPlaceholder="Search commodity..."
      >
        <div className="flex items-center space-x-3">
          <select
            value={statusFilter}
            onChange={(e) => {
              setStatusFilter(e.target.value as BookingStatus);
              setOffset(0);
            }}
            className="px-2.5 py-1.5 text-xs bg-slate-50 border border-slate-200 rounded-lg text-slate-800 focus:outline-none focus:ring-1 focus:ring-slate-900"
          >
            <option value="">All Statuses</option>
            <option value="CONFIRMED">CONFIRMED</option>
            <option value="PENDING">PENDING</option>
            <option value="PARTIALLY_RECEIVED">PARTIALLY_RECEIVED</option>
            <option value="COMPLETED">COMPLETED</option>
            <option value="CANCELLED">CANCELLED</option>
            <option value="EXPIRED">EXPIRED</option>
          </select>

          <label className="flex items-center space-x-1.5 text-xs text-slate-700 cursor-pointer">
            <input
              type="checkbox"
              checked={onlyActiveReservations}
              onChange={(e) => {
                setOnlyActiveReservations(e.target.checked);
                setOffset(0);
              }}
              className="rounded border-slate-300 text-slate-900 focus:ring-slate-900 h-3.5 w-3.5"
            />
            <span>Active Reservations Only</span>
          </label>
        </div>
      </ReportFilterBar>

      {/* Unit Summaries Rollup */}
      {data?.unit_summaries && (
        <ReportUnitSummaries summaries={data.unit_summaries} />
      )}

      {/* Main Table */}
      <div className="bg-white border border-slate-200 rounded-xl shadow-sm overflow-hidden">
        {loading ? (
          <LoadingSkeleton columnsCount={isCustomer ? 9 : 10} rowsCount={8} />
        ) : error ? (
          <ErrorState error={error} onRetry={loadData} />
        ) : !data || data.items.length === 0 ? (
          <EmptyState onResetFilters={handleResetFilters} />
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-left text-xs">
              <thead className="bg-slate-50 border-b border-slate-200 text-slate-600 font-semibold uppercase tracking-wider">
                <tr>
                  <th className="px-4 py-3">Booking Number</th>
                  <th className="px-4 py-3">Customer</th>
                  <th className="px-4 py-3">Dates</th>
                  <th className="px-4 py-3">Commodity</th>
                  <th className="px-4 py-3 text-right">Requested Qty</th>
                  <th className="px-4 py-3 text-right">Allocated Reserve</th>
                  <th className="px-4 py-3 text-right">Received Qty</th>
                  <th className="px-4 py-3 text-right">Remaining Hold</th>
                  {!isCustomer && <th className="px-4 py-3 text-center">Slots</th>}
                  <th className="px-4 py-3">Status</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100 text-slate-700">
                {data.items.map((row) => (
                  <tr key={row.booking_id} className="hover:bg-slate-50/70 transition-colors">
                    <td className="px-4 py-2.5 font-mono font-semibold text-slate-900">
                      {row.booking_number}
                      {row.warehouse_name && (
                        <div className="text-[10px] text-slate-400 font-sans font-normal">
                          {row.warehouse_name}
                        </div>
                      )}
                    </td>
                    <td className="px-4 py-2.5">
                      <div className="font-medium text-slate-800">{row.customer_name}</div>
                      <div className="text-[10px] text-slate-400 font-mono">{row.customer_code}</div>
                    </td>
                    <td className="px-4 py-2.5 font-mono text-[11px]">
                      <div className="text-slate-800">
                        Arrival: {row.expected_arrival_date}
                      </div>
                      <div className="text-[10px] text-slate-400">
                        Booked: {row.booking_date}
                      </div>
                    </td>
                    <td className="px-4 py-2.5">
                      <span className="font-semibold text-slate-900">{row.commodity}</span>
                      {row.variety && <span className="text-slate-500 ml-1">({row.variety})</span>}
                    </td>
                    <td className="px-4 py-2.5 text-right font-mono text-slate-600">
                      {Number(row.requested_quantity).toLocaleString('en-IN', {
                        minimumFractionDigits: 2,
                        maximumFractionDigits: 2,
                      })}{' '}
                      <span className="text-[10px] text-slate-400">{row.capacity_unit}</span>
                    </td>
                    <td className="px-4 py-2.5 text-right font-mono text-slate-700">
                      {Number(row.allocated_reserved_quantity).toLocaleString('en-IN', {
                        minimumFractionDigits: 2,
                        maximumFractionDigits: 2,
                      })}{' '}
                      <span className="text-[10px] text-slate-400">{row.capacity_unit}</span>
                    </td>
                    <td className="px-4 py-2.5 text-right font-mono font-semibold text-slate-900">
                      {Number(row.received_quantity).toLocaleString('en-IN', {
                        minimumFractionDigits: 2,
                        maximumFractionDigits: 2,
                      })}{' '}
                      <span className="text-[10px] text-slate-400">{row.capacity_unit}</span>
                    </td>
                    <td className="px-4 py-2.5 text-right font-mono font-bold">
                      {Number(row.allocated_remaining_reserved_quantity) > 0 ? (
                        <span className="text-amber-700">
                          {Number(row.allocated_remaining_reserved_quantity).toLocaleString('en-IN', {
                            minimumFractionDigits: 2,
                            maximumFractionDigits: 2,
                          })}{' '}
                          <span className="text-[10px] text-slate-400 font-normal">{row.capacity_unit}</span>
                        </span>
                      ) : (
                        <span className="text-slate-400 font-normal">0.00</span>
                      )}
                    </td>
                    {!isCustomer && (
                      <td className="px-4 py-2.5 text-center font-mono text-slate-700">
                        <span className="px-1.5 py-0.5 rounded bg-slate-100 text-slate-700 font-medium">
                          {row.allocated_slots_count}
                        </span>
                      </td>
                    )}
                    <td className="px-4 py-2.5">
                      <div className="flex flex-col items-start gap-1">
                        <span className={`inline-block px-2 py-0.5 rounded text-[10px] font-semibold border ${getStatusBadge(row.status)}`}>
                          {row.status}
                        </span>
                        {row.is_active_reservation && (
                          <span className="inline-block text-[9px] px-1 py-0.2 rounded bg-amber-50 text-amber-700 border border-amber-200">
                            Active Hold
                          </span>
                        )}
                      </div>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}

        {data && data.total > 0 && (
          <ReportPagination
            total={data.total}
            limit={limit}
            offset={offset}
            onPageChange={(newOffset) => setOffset(newOffset)}
            onLimitChange={(newLimit) => {
              setLimit(newLimit);
              setOffset(0);
            }}
            disabled={loading}
          />
        )}
      </div>
    </div>
  );
};
