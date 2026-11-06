import React, { useState, useEffect, useCallback } from 'react';
import { useAuth } from '../../context/AuthContext';
import {
  CapacityReportItem,
  ReportPageResponse,
  fetchReport,
  downloadReportCsv,
  SlotStatus,
} from '../../services/reportingApi';
import { ReportHeader } from '../../components/reports/ReportHeader';
import { ReportFilterBar } from '../../components/reports/ReportFilterBar';
import { ReportPagination } from '../../components/reports/ReportPagination';
import {
  LoadingSkeleton,
  EmptyState,
  ErrorState,
  ForbiddenState,
} from '../../components/reports/ReportStateViews';
import { AlertTriangle } from 'lucide-react';

export const WarehouseCapacityReport: React.FC = () => {
  const { isCustomer, token } = useAuth();

  const [data, setData] = useState<ReportPageResponse<CapacityReportItem> | null>(null);
  const [loading, setLoading] = useState<boolean>(true);
  const [exporting, setExporting] = useState<boolean>(false);
  const [error, setError] = useState<string | null>(null);

  // Filters
  const [slotStatus, setSlotStatus] = useState<SlotStatus | ''>('');
  const [onlyOverCapacity, setOnlyOverCapacity] = useState<boolean>(false);
  const [onlyAvailable, setOnlyAvailable] = useState<boolean>(false);
  const [limit, setLimit] = useState<number>(25);
  const [offset, setOffset] = useState<number>(0);

  const loadData = useCallback(async () => {
    if (isCustomer) {
      setLoading(false);
      return;
    }

    setLoading(true);
    setError(null);
    try {
      const filters: Record<string, any> = {
        limit,
        offset,
      };
      if (slotStatus) filters.slot_status = slotStatus;
      if (onlyOverCapacity) filters.only_over_capacity = true;
      if (onlyAvailable) filters.only_available = true;

      const res = await fetchReport<CapacityReportItem>('warehouse-capacity', filters, token);
      setData(res);
    } catch (err: any) {
      setError(err.message || 'Failed to fetch warehouse capacity report.');
      setData(null);
    } finally {
      setLoading(false);
    }
  }, [isCustomer, slotStatus, onlyOverCapacity, onlyAvailable, limit, offset, token]);

  useEffect(() => {
    loadData();
  }, [loadData]);

  const handleExportCsv = async () => {
    setExporting(true);
    try {
      const filters: Record<string, any> = {};
      if (slotStatus) filters.slot_status = slotStatus;
      if (onlyOverCapacity) filters.only_over_capacity = true;
      if (onlyAvailable) filters.only_available = true;

      await downloadReportCsv(
        'warehouse-capacity',
        filters,
        'warehouse_capacity_report.csv',
        token
      );
    } catch (err: any) {
      alert(`CSV Export Failed: ${err.message}`);
    } finally {
      setExporting(false);
    }
  };

  const handleResetFilters = () => {
    setSlotStatus('');
    setOnlyOverCapacity(false);
    setOnlyAvailable(false);
    setOffset(0);
  };

  if (isCustomer) {
    return (
      <div className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 py-8">
        <ForbiddenState reportTitle="Warehouse Capacity & Utilization Report" />
      </div>
    );
  }

  const getSlotBadge = (status: string) => {
    switch (status) {
      case 'AVAILABLE':
        return 'bg-emerald-50 text-emerald-700 border-emerald-200';
      case 'OCCUPIED':
        return 'bg-blue-50 text-blue-700 border-blue-200';
      case 'PARTIAL':
        return 'bg-indigo-50 text-indigo-700 border-indigo-200';
      case 'MAINTENANCE':
        return 'bg-amber-50 text-amber-700 border-amber-200';
      case 'INACTIVE':
        return 'bg-slate-100 text-slate-600 border-slate-200';
      default:
        return 'bg-slate-100 text-slate-700 border-slate-200';
    }
  };

  return (
    <div className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 py-8">
      <ReportHeader
        title="Warehouse Capacity & Utilization"
        category="Capacity"
        description="Slot-first capacity accounting auditing nominal capacity, physical occupancy, active inward reservations, and signed available capacity."
        onRefresh={loadData}
        onExportCsv={handleExportCsv}
        loading={loading}
        exporting={exporting}
      />

      <ReportFilterBar
        onReset={handleResetFilters}
        onApply={loadData}
        showDateFilter={false}
        showCommodityFilter={false}
      >
        <div className="flex flex-wrap items-center gap-3">
          <select
            value={slotStatus}
            onChange={(e) => {
              setSlotStatus(e.target.value as SlotStatus);
              setOffset(0);
            }}
            className="px-2.5 py-1.5 text-xs bg-slate-50 border border-slate-200 rounded-lg text-slate-800 focus:outline-none focus:ring-1 focus:ring-slate-900"
          >
            <option value="">All Slot Statuses</option>
            <option value="AVAILABLE">AVAILABLE</option>
            <option value="OCCUPIED">OCCUPIED</option>
            <option value="PARTIAL">PARTIAL</option>
            <option value="MAINTENANCE">MAINTENANCE</option>
            <option value="INACTIVE">INACTIVE</option>
          </select>

          <label className="inline-flex items-center space-x-1.5 text-xs text-slate-700 font-medium cursor-pointer">
            <input
              type="checkbox"
              checked={onlyOverCapacity}
              onChange={(e) => {
                setOnlyOverCapacity(e.target.checked);
                setOffset(0);
              }}
              className="rounded border-slate-300 text-slate-900 focus:ring-slate-900"
            />
            <span className="text-rose-700 font-semibold flex items-center">
              <AlertTriangle className="w-3.5 h-3.5 mr-1" />
              Over-Capacity Only
            </span>
          </label>

          <label className="inline-flex items-center space-x-1.5 text-xs text-slate-700 font-medium cursor-pointer">
            <input
              type="checkbox"
              checked={onlyAvailable}
              onChange={(e) => {
                setOnlyAvailable(e.target.checked);
                setOffset(0);
              }}
              className="rounded border-slate-300 text-slate-900 focus:ring-slate-900"
            />
            <span>Available Capacity &gt; 0</span>
          </label>
        </div>
      </ReportFilterBar>

      {/* Main Data Table */}
      <div className="bg-white border border-slate-200 rounded-xl shadow-sm overflow-hidden">
        {loading ? (
          <LoadingSkeleton columnsCount={11} rowsCount={8} />
        ) : error ? (
          <ErrorState error={error} onRetry={loadData} />
        ) : !data || data.items.length === 0 ? (
          <EmptyState onResetFilters={handleResetFilters} />
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-left text-xs">
              <thead className="bg-slate-50 border-b border-slate-200 text-slate-600 font-semibold uppercase tracking-wider">
                <tr>
                  <th className="px-4 py-3">Facility</th>
                  <th className="px-4 py-3">Chamber / Floor</th>
                  <th className="px-4 py-3">Slot Code</th>
                  <th className="px-4 py-3">Status</th>
                  <th className="px-4 py-3 text-right">Nominal</th>
                  <th className="px-4 py-3 text-right">Occupied</th>
                  <th className="px-4 py-3 text-right">Reserved</th>
                  <th className="px-4 py-3 text-right">Available</th>
                  <th className="px-4 py-3 text-center">Occupancy %</th>
                  <th className="px-4 py-3 text-center">Alert</th>
                  <th className="px-4 py-3 text-center">Batches</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100 text-slate-700">
                {data.items.map((row) => (
                  <tr key={row.slot_id} className="hover:bg-slate-50/70 transition-colors">
                    <td className="px-4 py-2.5 font-medium text-slate-900">{row.warehouse_name}</td>
                    <td className="px-4 py-2.5">
                      <div>{row.chamber_name}</div>
                      <div className="text-[10px] text-slate-400">Floor {row.floor_number}</div>
                    </td>
                    <td className="px-4 py-2.5">
                      <div className="font-mono font-semibold text-slate-900">{row.slot_code}</div>
                      {row.slot_name && <div className="text-[10px] text-slate-400">{row.slot_name}</div>}
                    </td>
                    <td className="px-4 py-2.5">
                      <span className={`inline-block px-2 py-0.5 rounded text-[10px] font-semibold border ${getSlotBadge(row.slot_status)}`}>
                        {row.slot_status}
                      </span>
                    </td>
                    <td className="px-4 py-2.5 text-right font-mono font-semibold text-slate-800">
                      {Number(row.nominal_capacity).toLocaleString('en-IN', {
                        minimumFractionDigits: 2,
                        maximumFractionDigits: 2,
                      })}{' '}
                      <span className="text-[10px] font-normal text-slate-500">{row.capacity_unit}</span>
                    </td>
                    <td className="px-4 py-2.5 text-right font-mono text-slate-800">
                      {Number(row.physical_occupied).toLocaleString('en-IN', {
                        minimumFractionDigits: 2,
                        maximumFractionDigits: 2,
                      })}
                    </td>
                    <td className="px-4 py-2.5 text-right font-mono text-amber-700 font-medium">
                      {Number(row.active_reservations).toLocaleString('en-IN', {
                        minimumFractionDigits: 2,
                        maximumFractionDigits: 2,
                      })}
                    </td>
                    <td className={`px-4 py-2.5 text-right font-mono font-bold ${
                      Number(row.available_capacity) < 0 ? 'text-rose-600' : 'text-emerald-700'
                    }`}>
                      {Number(row.available_capacity).toLocaleString('en-IN', {
                        minimumFractionDigits: 2,
                        maximumFractionDigits: 2,
                      })}
                    </td>
                    <td className="px-4 py-2.5 text-center font-mono">
                      {row.occupancy_percentage !== null && row.occupancy_percentage !== undefined ? (
                        <span className="font-semibold text-slate-800">
                          {Number(row.occupancy_percentage).toFixed(1)}%
                        </span>
                      ) : (
                        <span className="text-slate-400">—</span>
                      )}
                    </td>
                    <td className="px-4 py-2.5 text-center">
                      {row.is_over_capacity ? (
                        <span className="inline-flex items-center px-2 py-0.5 rounded text-[10px] font-bold bg-rose-100 text-rose-800 border border-rose-300">
                          OVER
                        </span>
                      ) : (
                        <span className="text-slate-400 text-[10px]">OK</span>
                      )}
                    </td>
                    <td className="px-4 py-2.5 text-center font-mono font-medium text-slate-700">
                      {row.stored_batches_count}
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
