import React, { useState, useEffect, useCallback } from 'react';
import { useAuth } from '../../context/AuthContext';
import {
  StockLedgerItem,
  ReportPageResponse,
  fetchReport,
  downloadReportCsv,
  StockMovementType,
} from '../../services/reportingApi';
import { ReportHeader } from '../../components/reports/ReportHeader';
import { ReportFilterBar } from '../../components/reports/ReportFilterBar';
import { ReportUnitSummaries } from '../../components/reports/ReportUnitSummaries';
import { ReportPagination } from '../../components/reports/ReportPagination';
import {
  LoadingSkeleton,
  EmptyState,
  ErrorState,
  ForbiddenState,
} from '../../components/reports/ReportStateViews';

export const StockLedgerReport: React.FC = () => {
  const { isCustomer, token } = useAuth();

  const [data, setData] = useState<ReportPageResponse<StockLedgerItem> | null>(null);
  const [loading, setLoading] = useState<boolean>(true);
  const [exporting, setExporting] = useState<boolean>(false);
  const [error, setError] = useState<string | null>(null);
  const [forbidden, setForbidden] = useState<boolean>(false);

  // Filters
  const [movementType, setMovementType] = useState<StockMovementType | ''>('');
  const [batchNumber, setBatchNumber] = useState<string>('');
  const [referenceType, setReferenceType] = useState<string>('');
  const [fromDate, setFromDate] = useState<string>('');
  const [toDate, setToDate] = useState<string>('');
  const [limit, setLimit] = useState<number>(25);
  const [offset, setOffset] = useState<number>(0);

  const loadData = useCallback(async () => {
    if (isCustomer) {
      setForbidden(true);
      setLoading(false);
      return;
    }

    setLoading(true);
    setError(null);
    setForbidden(false);
    try {
      const filters: Record<string, any> = {
        limit,
        offset,
      };
      if (movementType) filters.movement_type = movementType;
      if (batchNumber.trim()) filters.batch_number = batchNumber.trim();
      if (referenceType.trim()) filters.reference_type = referenceType.trim();
      if (fromDate) filters.from_date = fromDate;
      if (toDate) filters.to_date = toDate;

      const res = await fetchReport<StockLedgerItem>('stock-ledger', filters, token);
      setData(res);
    } catch (err: any) {
      if (err.status === 403) {
        setForbidden(true);
      } else {
        setError(err.message || 'Failed to fetch stock movement ledger.');
      }
      setData(null);
    } finally {
      setLoading(false);
    }
  }, [isCustomer, movementType, batchNumber, referenceType, fromDate, toDate, limit, offset, token]);

  useEffect(() => {
    loadData();
  }, [loadData]);

  const handleExportCsv = async () => {
    setExporting(true);
    try {
      const filters: Record<string, any> = {};
      if (movementType) filters.movement_type = movementType;
      if (batchNumber.trim()) filters.batch_number = batchNumber.trim();
      if (referenceType.trim()) filters.reference_type = referenceType.trim();
      if (fromDate) filters.from_date = fromDate;
      if (toDate) filters.to_date = toDate;

      await downloadReportCsv(
        'stock-ledger',
        filters,
        'stock_movement_ledger.csv',
        token
      );
    } catch (err: any) {
      alert(`CSV Export Failed: ${err.message}`);
    } finally {
      setExporting(false);
    }
  };

  const handleResetFilters = () => {
    setMovementType('');
    setBatchNumber('');
    setReferenceType('');
    setFromDate('');
    setToDate('');
    setOffset(0);
  };

  if (forbidden || isCustomer) {
    return (
      <div className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 py-8">
        <ReportHeader
          title="Stock Movement Ledger"
          category="Audits & Ledger"
          description="Internal immutable operational audit trail of warehouse inventory movements."
          onRefresh={loadData}
          onExportCsv={handleExportCsv}
          loading={false}
          exporting={false}
        />
        <ForbiddenState message="The stock movement ledger contains internal facility transfer logs and operational actor audit trails. Access is restricted to facility staff and administrators." />
      </div>
    );
  }

  const getMovementBadge = (type: StockMovementType) => {
    switch (type) {
      case 'INWARD':
        return 'bg-emerald-50 text-emerald-700 border-emerald-200';
      case 'OUTWARD':
        return 'bg-blue-50 text-blue-700 border-blue-200';
      case 'TRANSFER':
        return 'bg-amber-50 text-amber-700 border-amber-200';
      case 'ADJUSTMENT':
        return 'bg-purple-50 text-purple-700 border-purple-200';
      default:
        return 'bg-slate-100 text-slate-700 border-slate-200';
    }
  };

  return (
    <div className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 py-8">
      <ReportHeader
        title="Stock Movement Ledger"
        category="Audits & Ledger"
        description="Immutable audit trail of all warehouse physical movements: dock inward receipts, dispatches, slot transfers, and quantity reconciliations."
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
            value={batchNumber}
            onChange={(e) => {
              setBatchNumber(e.target.value);
              setOffset(0);
            }}
            placeholder="Batch number..."
            className="px-2.5 py-1.5 text-xs bg-slate-50 border border-slate-200 rounded-lg text-slate-800 placeholder-slate-400 focus:outline-none focus:ring-1 focus:ring-slate-900"
          />

          <select
            value={movementType}
            onChange={(e) => {
              setMovementType(e.target.value as StockMovementType);
              setOffset(0);
            }}
            className="px-2.5 py-1.5 text-xs bg-slate-50 border border-slate-200 rounded-lg text-slate-800 focus:outline-none focus:ring-1 focus:ring-slate-900"
          >
            <option value="">All Movements</option>
            <option value="INWARD">INWARD</option>
            <option value="OUTWARD">OUTWARD</option>
            <option value="TRANSFER">TRANSFER</option>
            <option value="ADJUSTMENT">ADJUSTMENT</option>
          </select>

          <input
            type="text"
            value={referenceType}
            onChange={(e) => {
              setReferenceType(e.target.value);
              setOffset(0);
            }}
            placeholder="Ref type (GRN/ORDER)..."
            className="px-2.5 py-1.5 text-xs bg-slate-50 border border-slate-200 rounded-lg text-slate-800 placeholder-slate-400 focus:outline-none focus:ring-1 focus:ring-slate-900"
          />
        </div>
      </ReportFilterBar>

      {/* Unit Summaries Rollup */}
      {data?.unit_summaries && (
        <ReportUnitSummaries summaries={data.unit_summaries} />
      )}

      {/* Main Table */}
      <div className="bg-white border border-slate-200 rounded-xl shadow-sm overflow-hidden">
        {loading ? (
          <LoadingSkeleton columnsCount={9} rowsCount={8} />
        ) : error ? (
          <ErrorState error={error} onRetry={loadData} />
        ) : !data || data.items.length === 0 ? (
          <EmptyState onResetFilters={handleResetFilters} />
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-left text-xs">
              <thead className="bg-slate-50 border-b border-slate-200 text-slate-600 font-semibold uppercase tracking-wider">
                <tr>
                  <th className="px-4 py-3">Timestamp (UTC)</th>
                  <th className="px-4 py-3">Movement Type</th>
                  <th className="px-4 py-3">Batch & Produce</th>
                  <th className="px-4 py-3 text-right">Quantity</th>
                  <th className="px-4 py-3">Source Slot</th>
                  <th className="px-4 py-3">Destination Slot</th>
                  <th className="px-4 py-3">Reference</th>
                  <th className="px-4 py-3">Performed By</th>
                  <th className="px-4 py-3">Remarks</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100 text-slate-700">
                {data.items.map((row) => (
                  <tr key={row.movement_id} className="hover:bg-slate-50/70 transition-colors">
                    <td className="px-4 py-2.5 font-mono text-slate-600">
                      {new Date(row.created_at).toLocaleString('en-IN', {
                        year: 'numeric',
                        month: 'short',
                        day: '2-digit',
                        hour: '2-digit',
                        minute: '2-digit',
                        second: '2-digit',
                      })}
                    </td>
                    <td className="px-4 py-2.5">
                      <span className={`inline-block px-2 py-0.5 rounded text-[10px] font-semibold border ${getMovementBadge(row.movement_type)}`}>
                        {row.movement_type}
                      </span>
                    </td>
                    <td className="px-4 py-2.5">
                      <div className="font-mono font-semibold text-slate-900">{row.batch_number}</div>
                      <div className="text-[10px] text-slate-500">
                        {row.commodity} ({row.variety})
                      </div>
                    </td>
                    <td className="px-4 py-2.5 text-right font-mono font-bold text-slate-900">
                      {Number(row.quantity).toLocaleString('en-IN', {
                        minimumFractionDigits: 2,
                        maximumFractionDigits: 2,
                      })}{' '}
                      <span className="text-[10px] font-normal text-slate-500">{row.unit}</span>
                    </td>
                    <td className="px-4 py-2.5 font-mono text-slate-700">
                      {row.source_slot_code ? (
                        <span className="px-1.5 py-0.5 bg-slate-100 rounded text-[10px] font-medium text-slate-800">
                          {row.source_slot_code}
                        </span>
                      ) : (
                        <span className="text-slate-400 font-sans">—</span>
                      )}
                    </td>
                    <td className="px-4 py-2.5 font-mono text-slate-700">
                      {row.destination_slot_code ? (
                        <span className="px-1.5 py-0.5 bg-slate-100 rounded text-[10px] font-medium text-slate-800">
                          {row.destination_slot_code}
                        </span>
                      ) : (
                        <span className="text-slate-400 font-sans">—</span>
                      )}
                    </td>
                    <td className="px-4 py-2.5">
                      <div className="font-mono text-slate-800 font-medium">{row.reference_type}</div>
                      {row.reference_id && (
                        <div className="text-[10px] text-slate-400 font-mono truncate max-w-[120px]">
                          {row.reference_id}
                        </div>
                      )}
                    </td>
                    <td className="px-4 py-2.5 text-slate-800">
                      {row.performed_by_user_name || <span className="text-slate-400">—</span>}
                    </td>
                    <td className="px-4 py-2.5 text-slate-500 max-w-xs truncate">
                      {row.remarks || '—'}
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
