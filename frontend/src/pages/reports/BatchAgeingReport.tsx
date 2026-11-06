import React, { useState, useEffect, useCallback } from 'react';
import { useAuth } from '../../context/AuthContext';
import {
  BatchAgeingItem,
  ReportPageResponse,
  fetchReport,
  downloadReportCsv,
  BatchStatus,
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

export const BatchAgeingReport: React.FC = () => {
  const { isCustomer, token } = useAuth();

  const [data, setData] = useState<ReportPageResponse<BatchAgeingItem> | null>(null);
  const [loading, setLoading] = useState<boolean>(true);
  const [exporting, setExporting] = useState<boolean>(false);
  const [error, setError] = useState<string | null>(null);

  // Filters
  const [commodity, setCommodity] = useState<string>('');
  const [variety, setVariety] = useState<string>('');
  const [ageingBracket, setAgeingBracket] = useState<string>('');
  const [statusFilter, setStatusFilter] = useState<BatchStatus | ''>('');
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
      if (variety.trim()) filters.variety = variety.trim();
      if (ageingBracket) filters.ageing_bracket = ageingBracket;
      if (statusFilter) filters.status = statusFilter;

      const res = await fetchReport<BatchAgeingItem>('batch-ageing', filters, token);
      setData(res);
    } catch (err: any) {
      setError(err.message || 'Failed to fetch batch storage ageing report.');
      setData(null);
    } finally {
      setLoading(false);
    }
  }, [commodity, variety, ageingBracket, statusFilter, limit, offset, token]);

  useEffect(() => {
    loadData();
  }, [loadData]);

  const handleExportCsv = async () => {
    setExporting(true);
    try {
      const filters: Record<string, any> = {};
      if (commodity.trim()) filters.commodity = commodity.trim();
      if (variety.trim()) filters.variety = variety.trim();
      if (ageingBracket) filters.ageing_bracket = ageingBracket;
      if (statusFilter) filters.status = statusFilter;

      await downloadReportCsv(
        'batch-ageing',
        filters,
        'batch_ageing_report.csv',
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
    setVariety('');
    setAgeingBracket('');
    setStatusFilter('');
    setOffset(0);
  };

  const getBracketBadge = (bracket: string) => {
    switch (bracket) {
      case '0-30':
        return 'bg-emerald-50 text-emerald-700 border-emerald-200';
      case '31-60':
        return 'bg-blue-50 text-blue-700 border-blue-200';
      case '61-90':
        return 'bg-amber-50 text-amber-700 border-amber-200';
      case '91-180':
        return 'bg-orange-50 text-orange-700 border-orange-200';
      case '>180':
        return 'bg-rose-50 text-rose-700 border-rose-200 font-bold';
      default:
        return 'bg-slate-100 text-slate-700 border-slate-200';
    }
  };

  return (
    <div className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 py-8">
      <ReportHeader
        title="Batch Storage Ageing"
        category="Inventory"
        description="Produce age categorization and storage longevity tracking across standard cold chain quality brackets (0-30, 31-60, 61-90, 91-180, >180 days)."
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
        onReset={handleResetFilters}
        onApply={loadData}
        showDateFilter={false}
        commodityPlaceholder="Search commodity..."
      >
        <div className="flex items-center space-x-2">
          <input
            type="text"
            value={variety}
            onChange={(e) => {
              setVariety(e.target.value);
              setOffset(0);
            }}
            placeholder="Variety name..."
            className="px-2.5 py-1.5 text-xs bg-slate-50 border border-slate-200 rounded-lg text-slate-800 placeholder-slate-400 focus:outline-none focus:ring-1 focus:ring-slate-900"
          />

          <select
            value={ageingBracket}
            onChange={(e) => {
              setAgeingBracket(e.target.value);
              setOffset(0);
            }}
            className="px-2.5 py-1.5 text-xs bg-slate-50 border border-slate-200 rounded-lg text-slate-800 focus:outline-none focus:ring-1 focus:ring-slate-900"
          >
            <option value="">All Ageing Brackets</option>
            <option value="0-30">0 - 30 Days (Fresh)</option>
            <option value="31-60">31 - 60 Days</option>
            <option value="61-90">61 - 90 Days</option>
            <option value="91-180">91 - 180 Days (Seasoned)</option>
            <option value=">180">&gt; 180 Days (Critical)</option>
          </select>

          <select
            value={statusFilter}
            onChange={(e) => {
              setStatusFilter(e.target.value as BatchStatus);
              setOffset(0);
            }}
            className="px-2.5 py-1.5 text-xs bg-slate-50 border border-slate-200 rounded-lg text-slate-800 focus:outline-none focus:ring-1 focus:ring-slate-900"
          >
            <option value="">All Statuses</option>
            <option value="ACTIVE">ACTIVE</option>
            <option value="QUARANTINE">QUARANTINE</option>
            <option value="DAMAGED">DAMAGED</option>
            <option value="DEPLETED">DEPLETED</option>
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
                  <th className="px-4 py-3">Batch Number</th>
                  <th className="px-4 py-3">Customer</th>
                  <th className="px-4 py-3">Commodity & Variety</th>
                  <th className="px-4 py-3">Facility</th>
                  {!isCustomer && <th className="px-4 py-3">Storage Slots</th>}
                  <th className="px-4 py-3 text-right">Current Balance</th>
                  <th className="px-4 py-3">Received Date</th>
                  <th className="px-4 py-3 text-center">Days Elapsed</th>
                  <th className="px-4 py-3">Ageing Bracket</th>
                  <th className="px-4 py-3">Status</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100 text-slate-700">
                {data.items.map((row) => (
                  <tr key={row.batch_id} className="hover:bg-slate-50/70 transition-colors">
                    <td className="px-4 py-2.5 font-mono font-semibold text-slate-900">
                      {row.batch_number}
                    </td>
                    <td className="px-4 py-2.5">
                      <div className="font-medium text-slate-800">{row.customer_name}</div>
                      <div className="text-[10px] text-slate-400 font-mono">{row.customer_code}</div>
                    </td>
                    <td className="px-4 py-2.5">
                      <span className="font-semibold text-slate-900">{row.commodity}</span>
                      <span className="text-slate-500 ml-1">({row.variety})</span>
                      {row.grade && <span className="text-[10px] text-slate-400 ml-1">[{row.grade}]</span>}
                    </td>
                    <td className="px-4 py-2.5 text-slate-700">{row.warehouse_name}</td>
                    {!isCustomer && (
                      <td className="px-4 py-2.5 font-mono text-slate-600">
                        {row.slot_codes && row.slot_codes.length > 0 ? (
                          <div className="flex flex-wrap gap-1 max-w-xs">
                            {row.slot_codes.map((slot) => (
                              <span key={slot} className="px-1.5 py-0.5 bg-slate-100 border border-slate-200 rounded text-[10px] text-slate-800 font-medium">
                                {slot}
                              </span>
                            ))}
                          </div>
                        ) : (
                          <span className="text-slate-400 font-sans">—</span>
                        )}
                      </td>
                    )}
                    <td className="px-4 py-2.5 text-right font-mono font-bold text-slate-900">
                      {Number(row.current_quantity).toLocaleString('en-IN', {
                        minimumFractionDigits: 2,
                        maximumFractionDigits: 2,
                      })}{' '}
                      <span className="text-[10px] font-normal text-slate-500">{row.unit}</span>
                    </td>
                    <td className="px-4 py-2.5 text-slate-600 font-mono">{row.received_date}</td>
                    <td className="px-4 py-2.5 text-center font-mono">
                      <span className={`px-2 py-0.5 rounded font-bold text-[11px] ${
                        row.days_in_storage > 180
                          ? 'bg-rose-100 text-rose-800'
                          : row.days_in_storage > 90
                          ? 'bg-amber-100 text-amber-800'
                          : 'bg-slate-100 text-slate-800'
                      }`}>
                        {row.days_in_storage} days
                      </span>
                    </td>
                    <td className="px-4 py-2.5">
                      <span className={`inline-block px-2 py-0.5 rounded text-[10px] font-semibold border ${getBracketBadge(row.ageing_bracket)}`}>
                        {row.ageing_bracket} days
                      </span>
                    </td>
                    <td className="px-4 py-2.5">
                      <span className="text-[10px] font-medium text-slate-600">
                        {row.batch_status || 'ACTIVE'}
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
