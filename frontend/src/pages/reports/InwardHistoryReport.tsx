import React, { useState, useEffect, useCallback } from 'react';
import { useAuth } from '../../context/AuthContext';
import {
  InwardHistoryItem,
  ReportPageResponse,
  fetchReport,
  downloadReportCsv,
  GoodsReceiptStatus,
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

export const InwardHistoryReport: React.FC = () => {
  const { isCustomer, token } = useAuth();

  const [data, setData] = useState<ReportPageResponse<InwardHistoryItem> | null>(null);
  const [loading, setLoading] = useState<boolean>(true);
  const [exporting, setExporting] = useState<boolean>(false);
  const [error, setError] = useState<string | null>(null);

  // Filters
  const [vehicleNumber, setVehicleNumber] = useState<string>('');
  const [statusFilter, setStatusFilter] = useState<GoodsReceiptStatus | ''>('');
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
      if (vehicleNumber.trim()) filters.vehicle_number = vehicleNumber.trim();
      if (statusFilter) filters.status = statusFilter;
      if (fromDate) filters.from_date = fromDate;
      if (toDate) filters.to_date = toDate;

      const res = await fetchReport<InwardHistoryItem>('inward-history', filters, token);
      setData(res);
    } catch (err: any) {
      setError(err.message || 'Failed to fetch inward receipts history.');
      setData(null);
    } finally {
      setLoading(false);
    }
  }, [vehicleNumber, statusFilter, fromDate, toDate, limit, offset, token]);

  useEffect(() => {
    loadData();
  }, [loadData]);

  const handleExportCsv = async () => {
    setExporting(true);
    try {
      const filters: Record<string, any> = {};
      if (vehicleNumber.trim()) filters.vehicle_number = vehicleNumber.trim();
      if (statusFilter) filters.status = statusFilter;
      if (fromDate) filters.from_date = fromDate;
      if (toDate) filters.to_date = toDate;

      await downloadReportCsv(
        'inward-history',
        filters,
        'inward_history_report.csv',
        token
      );
    } catch (err: any) {
      alert(`CSV Export Failed: ${err.message}`);
    } finally {
      setExporting(false);
    }
  };

  const handleResetFilters = () => {
    setVehicleNumber('');
    setStatusFilter('');
    setFromDate('');
    setToDate('');
    setOffset(0);
  };

  const getStatusBadge = (status: string) => {
    switch (status) {
      case 'APPROVED':
        return 'bg-emerald-50 text-emerald-700 border-emerald-200';
      case 'DRAFT':
        return 'bg-amber-50 text-amber-700 border-amber-200';
      case 'CANCELLED':
        return 'bg-rose-50 text-rose-700 border-rose-200';
      default:
        return 'bg-slate-100 text-slate-700 border-slate-200';
    }
  };

  return (
    <div className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 py-8">
      <ReportHeader
        title="Inward Receipts & GRN History"
        category="Movement & Logistics"
        description="Chronological log of goods receipts, weighbridge gross/tare/net scale recordings, and verified inward lines."
        onRefresh={loadData}
        onExportCsv={handleExportCsv}
        loading={loading}
        exporting={exporting}
      />

      <ReportFilterBar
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
      >
        <div className="flex items-center space-x-2">
          <input
            type="text"
            value={vehicleNumber}
            onChange={(e) => {
              setVehicleNumber(e.target.value);
              setOffset(0);
            }}
            placeholder="Vehicle number..."
            className="px-2.5 py-1.5 text-xs bg-slate-50 border border-slate-200 rounded-lg text-slate-800 placeholder-slate-400 focus:outline-none focus:ring-1 focus:ring-slate-900"
          />

          <select
            value={statusFilter}
            onChange={(e) => {
              setStatusFilter(e.target.value as GoodsReceiptStatus);
              setOffset(0);
            }}
            className="px-2.5 py-1.5 text-xs bg-slate-50 border border-slate-200 rounded-lg text-slate-800 focus:outline-none focus:ring-1 focus:ring-slate-900"
          >
            <option value="">All Statuses</option>
            <option value="APPROVED">APPROVED</option>
            <option value="DRAFT">DRAFT</option>
            <option value="CANCELLED">CANCELLED</option>
          </select>
        </div>
      </ReportFilterBar>

      {/* Unit Summaries Rollup */}
      {data?.unit_summaries && (
        <ReportUnitSummaries summaries={data.unit_summaries} />
      )}

      {/* Main Table */}
      <div className="bg-white border border-slate-200 rounded-xl shadow-sm overflow-hidden">
        {loading ? (
          <LoadingSkeleton columnsCount={isCustomer ? 9 : 11} rowsCount={8} />
        ) : error ? (
          <ErrorState error={error} onRetry={loadData} />
        ) : !data || data.items.length === 0 ? (
          <EmptyState onResetFilters={handleResetFilters} />
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-left text-xs">
              <thead className="bg-slate-50 border-b border-slate-200 text-slate-600 font-semibold uppercase tracking-wider">
                <tr>
                  <th className="px-4 py-3">GRN Number</th>
                  <th className="px-4 py-3">Received Date</th>
                  <th className="px-4 py-3">Customer</th>
                  <th className="px-4 py-3">Booking Ref</th>
                  <th className="px-4 py-3">Vehicle & Driver</th>
                  <th className="px-4 py-3 text-right">Weighbridge (G / T / Net)</th>
                  <th className="px-4 py-3 text-right">Produce Received</th>
                  <th className="px-4 py-3 text-center">Lines</th>
                  {!isCustomer && <th className="px-4 py-3">Handled By</th>}
                  <th className="px-4 py-3">Status</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100 text-slate-700">
                {data.items.map((row) => (
                  <tr key={row.grn_id} className="hover:bg-slate-50/70 transition-colors">
                    <td className="px-4 py-2.5 font-mono font-semibold text-slate-900">
                      {row.grn_number}
                      {row.warehouse_name && (
                        <div className="text-[10px] text-slate-400 font-sans font-normal">
                          {row.warehouse_name}
                        </div>
                      )}
                    </td>
                    <td className="px-4 py-2.5 font-mono text-slate-600">
                      {new Date(row.received_at).toLocaleDateString('en-IN', {
                        year: 'numeric',
                        month: 'short',
                        day: '2-digit',
                      })}
                    </td>
                    <td className="px-4 py-2.5">
                      <div className="font-medium text-slate-800">{row.customer_name}</div>
                      <div className="text-[10px] text-slate-400 font-mono">{row.customer_code}</div>
                    </td>
                    <td className="px-4 py-2.5 font-mono text-slate-600">
                      {row.booking_number || <span className="text-slate-400 font-sans">—</span>}
                    </td>
                    <td className="px-4 py-2.5">
                      <div className="font-mono font-semibold text-slate-800">{row.vehicle_number}</div>
                      {row.driver_name && (
                        <div className="text-[10px] text-slate-500">{row.driver_name}</div>
                      )}
                    </td>
                    <td className="px-4 py-2.5 text-right font-mono text-[11px]">
                      <div className="text-slate-400 text-[10px]">
                        G: {Number(row.gross_weight).toLocaleString()} / T: {Number(row.tare_weight).toLocaleString()}
                      </div>
                      <div className="font-bold text-slate-900">
                        {Number(row.net_weight).toLocaleString()}{' '}
                        <span className="text-[10px] text-slate-500 font-normal">{row.weight_unit}</span>
                      </div>
                      {row.weighbridge_slip_number && (
                        <div className="text-[9px] text-slate-400">Slip: {row.weighbridge_slip_number}</div>
                      )}
                    </td>
                    <td className="px-4 py-2.5 text-right font-mono font-bold text-slate-900">
                      {Number(row.total_produce_quantity).toLocaleString('en-IN', {
                        minimumFractionDigits: 2,
                        maximumFractionDigits: 2,
                      })}{' '}
                      <span className="text-[10px] font-normal text-slate-500">{row.produce_unit}</span>
                    </td>
                    <td className="px-4 py-2.5 text-center font-mono">
                      <span className="px-1.5 py-0.5 rounded bg-slate-100 text-slate-700 font-medium">
                        {row.lines_count}
                      </span>
                    </td>
                    {!isCustomer && (
                      <td className="px-4 py-2.5 text-slate-600">
                        {row.approved_by_user_name ? (
                          <div>
                            <span className="text-[10px] text-emerald-600 font-medium block">Approved</span>
                            <span className="text-slate-800 text-[11px]">{row.approved_by_user_name}</span>
                          </div>
                        ) : row.created_by_user_name ? (
                          <span className="text-slate-700 text-[11px]">{row.created_by_user_name}</span>
                        ) : (
                          <span className="text-slate-400">—</span>
                        )}
                      </td>
                    )}
                    <td className="px-4 py-2.5">
                      <span className={`inline-block px-2 py-0.5 rounded text-[10px] font-semibold border ${getStatusBadge(row.status)}`}>
                        {row.status}
                      </span>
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
