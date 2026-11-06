import React, { useState, useEffect, useCallback } from 'react';
import { useAuth } from '../../context/AuthContext';
import {
  OutwardHistoryItem,
  ReportPageResponse,
  fetchReport,
  downloadReportCsv,
  DispatchStatus,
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

export const OutwardHistoryReport: React.FC = () => {
  const { isCustomer, token } = useAuth();

  const [data, setData] = useState<ReportPageResponse<OutwardHistoryItem> | null>(null);
  const [loading, setLoading] = useState<boolean>(true);
  const [exporting, setExporting] = useState<boolean>(false);
  const [error, setError] = useState<string | null>(null);

  // Filters
  const [vehicleNumber, setVehicleNumber] = useState<string>('');
  const [statusFilter, setStatusFilter] = useState<DispatchStatus | ''>('');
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

      const res = await fetchReport<OutwardHistoryItem>('outward-history', filters, token);
      setData(res);
    } catch (err: any) {
      setError(err.message || 'Failed to fetch outward dispatches history.');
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
        'outward-history',
        filters,
        'outward_history_report.csv',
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
      case 'DISPATCHED':
        return 'bg-emerald-50 text-emerald-700 border-emerald-200';
      case 'PICKED':
        return 'bg-blue-50 text-blue-700 border-blue-200';
      case 'ALLOCATED':
        return 'bg-indigo-50 text-indigo-700 border-indigo-200';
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
        title="Outward Dispatches & Returns History"
        category="Movement & Logistics"
        description="Comprehensive dispatch logs tracking gross release, inward returns deductions, net dispatches, and gate pass security clearance."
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
              setStatusFilter(e.target.value as DispatchStatus);
              setOffset(0);
            }}
            className="px-2.5 py-1.5 text-xs bg-slate-50 border border-slate-200 rounded-lg text-slate-800 focus:outline-none focus:ring-1 focus:ring-slate-900"
          >
            <option value="">All Statuses</option>
            <option value="DISPATCHED">DISPATCHED</option>
            <option value="PICKED">PICKED</option>
            <option value="ALLOCATED">ALLOCATED</option>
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
          <LoadingSkeleton columnsCount={isCustomer ? 8 : 10} rowsCount={8} />
        ) : error ? (
          <ErrorState error={error} onRetry={loadData} />
        ) : !data || data.items.length === 0 ? (
          <EmptyState onResetFilters={handleResetFilters} />
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-left text-xs">
              <thead className="bg-slate-50 border-b border-slate-200 text-slate-600 font-semibold uppercase tracking-wider">
                <tr>
                  <th className="px-4 py-3">Dispatch Number</th>
                  <th className="px-4 py-3">Order Ref</th>
                  <th className="px-4 py-3">Customer</th>
                  <th className="px-4 py-3">Facility</th>
                  <th className="px-4 py-3">Vehicle & Transporter</th>
                  <th className="px-4 py-3 text-right">Gross Qty</th>
                  <th className="px-4 py-3 text-right">Returns</th>
                  <th className="px-4 py-3 text-right">Net Dispatched</th>
                  <th className="px-4 py-3">Gate Pass</th>
                  {!isCustomer && <th className="px-4 py-3">Dispatched By</th>}
                  <th className="px-4 py-3">Status</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100 text-slate-700">
                {data.items.map((row) => (
                  <tr key={row.dispatch_id} className="hover:bg-slate-50/70 transition-colors">
                    <td className="px-4 py-2.5 font-mono font-semibold text-slate-900">
                      {row.dispatch_number}
                      {row.dispatched_at && (
                        <div className="text-[10px] text-slate-400 font-mono font-normal">
                          {new Date(row.dispatched_at).toLocaleDateString('en-IN', {
                            month: 'short',
                            day: '2-digit',
                            year: 'numeric',
                          })}
                        </div>
                      )}
                    </td>
                    <td className="px-4 py-2.5 font-mono text-slate-700">
                      <div>{row.order_number}</div>
                      <div className="text-[10px] text-slate-400 font-sans">{row.order_date}</div>
                    </td>
                    <td className="px-4 py-2.5">
                      <div className="font-medium text-slate-800">{row.customer_name}</div>
                      <div className="text-[10px] text-slate-400 font-mono">{row.customer_code}</div>
                    </td>
                    <td className="px-4 py-2.5 text-slate-700">{row.warehouse_name}</td>
                    <td className="px-4 py-2.5">
                      <div className="font-mono font-semibold text-slate-800">
                        {row.vehicle_number || <span className="text-slate-400 font-sans font-normal">—</span>}
                      </div>
                      {row.transporter_name && (
                        <div className="text-[10px] text-slate-500">{row.transporter_name}</div>
                      )}
                    </td>
                    <td className="px-4 py-2.5 text-right font-mono text-slate-600">
                      {Number(row.gross_dispatched_quantity).toLocaleString('en-IN', {
                        minimumFractionDigits: 2,
                        maximumFractionDigits: 2,
                      })}{' '}
                      <span className="text-[10px] text-slate-400">{row.unit}</span>
                    </td>
                    <td className="px-4 py-2.5 text-right font-mono text-rose-600">
                      {Number(row.returned_quantity) > 0 ? (
                        <>
                          -{Number(row.returned_quantity).toLocaleString('en-IN', {
                            minimumFractionDigits: 2,
                            maximumFractionDigits: 2,
                          })}{' '}
                          <span className="text-[10px]">{row.unit}</span>
                          <span className="text-[9px] block text-rose-400">({row.returns_count} ret)</span>
                        </>
                      ) : (
                        <span className="text-slate-400">0.00</span>
                      )}
                    </td>
                    <td className="px-4 py-2.5 text-right font-mono font-bold text-slate-900">
                      {Number(row.net_dispatched_quantity).toLocaleString('en-IN', {
                        minimumFractionDigits: 2,
                        maximumFractionDigits: 2,
                      })}{' '}
                      <span className="text-[10px] font-normal text-slate-500">{row.unit}</span>
                    </td>
                    <td className="px-4 py-2.5 font-mono text-slate-700">
                      {row.gate_pass_number ? (
                        <div>
                          <span className="font-medium text-slate-900">{row.gate_pass_number}</span>
                          {row.gate_pass_status && (
                            <span className="ml-1 text-[9px] px-1 py-0.2 rounded bg-slate-100 text-slate-600">
                              {row.gate_pass_status}
                            </span>
                          )}
                        </div>
                      ) : (
                        <span className="text-slate-400 font-sans">—</span>
                      )}
                    </td>
                    {!isCustomer && (
                      <td className="px-4 py-2.5 text-slate-600 text-[11px]">
                        {row.dispatched_by_user_name || <span className="text-slate-400">—</span>}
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
