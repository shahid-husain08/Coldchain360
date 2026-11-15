import React, { useState } from 'react';
import {
  Boxes,
  Download,
  Search,
  RefreshCw,
  Clock,
  AlertCircle,
  Hourglass,
} from 'lucide-react';
import { useCustomerStock, useCustomerBatchAgeing } from '../../hooks/usePortal';
import { portalApi } from '../../api/portalApi';
import { Badge } from '../../components/common/Badge';
import { formatDecimal } from '../../utils/decimal';

type StockViewTab = 'batches' | 'ageing';

export const PortalStockPage: React.FC = () => {
  const [activeTab, setActiveTab] = useState<StockViewTab>('batches');
  const [commoditySearch, setCommoditySearch] = useState('');
  const [statusFilter, setStatusFilter] = useState<string>('');
  const [ageingBracketFilter, setAgeingBracketFilter] = useState<string>('');
  const [isExporting, setIsExporting] = useState(false);

  // Query 1: Active Produce Stock
  const {
    data: stockData,
    isLoading: loadingStock,
    error: stockError,
    refetch: refetchStock,
  } = useCustomerStock({
    commodity: commoditySearch.trim() || undefined,
    status: statusFilter || undefined,
    limit: 50,
    offset: 0,
  });

  // Query 2: Batch Storage Ageing
  const {
    data: ageingData,
    isLoading: loadingAgeing,
    error: ageingError,
    refetch: refetchAgeing,
  } = useCustomerBatchAgeing({
    commodity: commoditySearch.trim() || undefined,
    status: statusFilter || undefined,
    ageing_bracket: ageingBracketFilter || undefined,
    limit: 50,
    offset: 0,
  });

  const handleExport = async () => {
    setIsExporting(true);
    try {
      if (activeTab === 'batches') {
        await portalApi.exportCustomerStockCsv({
          commodity: commoditySearch.trim() || undefined,
          status: statusFilter || undefined,
        });
      } else {
        await portalApi.exportBatchAgeingCsv({
          commodity: commoditySearch.trim() || undefined,
          status: statusFilter || undefined,
          ageing_bracket: ageingBracketFilter || undefined,
        });
      }
    } catch {
      // Export handled in downloadBlob
    } finally {
      setIsExporting(false);
    }
  };

  const getStatusBadge = (status: string) => {
    switch (status) {
      case 'ACTIVE':
        return <Badge variant="success">ACTIVE</Badge>;
      case 'QUARANTINE':
      case 'QUARANTINED':
        return <Badge variant="warning">QUARANTINE</Badge>;
      case 'DAMAGED':
        return <Badge variant="danger">DAMAGED</Badge>;
      case 'DEPLETED':
        return <Badge variant="neutral">DEPLETED</Badge>;
      default:
        return <Badge variant="neutral">{status}</Badge>;
    }
  };

  const getAgeingBadge = (bracket: string) => {
    switch (bracket) {
      case '0-30':
        return <Badge variant="success">0-30 Days</Badge>;
      case '31-60':
        return <Badge variant="neutral">31-60 Days</Badge>;
      case '61-90':
        return <Badge variant="warning">61-90 Days</Badge>;
      case '91-180':
        return <Badge variant="accent">91-180 Days</Badge>;
      case '>180':
        return <Badge variant="danger">&gt;180 Days</Badge>;
      default:
        return <Badge variant="neutral">{bracket}</Badge>;
    }
  };

  const totalBatches = stockData?.total || 0;
  const totalAgeingItems = ageingData?.total || 0;

  return (
    <div className="space-y-6">
      {/* Header */}
      <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-4">
        <div>
          <h1 className="text-xl font-bold text-slate-900 tracking-tight">My Produce Stock</h1>
          <p className="text-xs text-slate-500 mt-0.5">
            Active produce batches stored across cold chain chambers with ageing and quality tracking
          </p>
        </div>
        <div className="flex items-center gap-2">
          <button
            onClick={() => (activeTab === 'batches' ? refetchStock() : refetchAgeing())}
            className="p-2 rounded-xl border border-slate-200/80 bg-white hover:bg-slate-50 text-slate-600 text-xs font-medium transition-colors"
            title="Refresh stock"
          >
            <RefreshCw className="h-4 w-4" />
          </button>
          <button
            onClick={handleExport}
            disabled={isExporting || (activeTab === 'batches' ? totalBatches === 0 : totalAgeingItems === 0)}
            className="inline-flex items-center gap-1.5 px-3.5 py-2 rounded-xl border border-slate-200/80 bg-white hover:bg-slate-50 text-slate-700 text-xs font-semibold shadow-sm transition-colors disabled:opacity-50"
          >
            <Download className="h-4 w-4" />
            <span>
              {isExporting
                ? 'Exporting...'
                : activeTab === 'batches'
                ? 'Export Stock CSV'
                : 'Export Ageing CSV'}
            </span>
          </button>
        </div>
      </div>

      {/* Tab Navigation */}
      <div className="flex items-center gap-2 border-b border-slate-200 pb-px">
        <button
          onClick={() => setActiveTab('batches')}
          className={`flex items-center gap-2 px-4 py-2.5 text-xs font-semibold rounded-t-xl border-b-2 transition-colors ${
            activeTab === 'batches'
              ? 'border-emerald-600 text-emerald-700 bg-emerald-50/50'
              : 'border-transparent text-slate-500 hover:text-slate-800'
          }`}
        >
          <Boxes className="h-4 w-4" />
          <span>Active Batches ({totalBatches})</span>
        </button>
        <button
          onClick={() => setActiveTab('ageing')}
          className={`flex items-center gap-2 px-4 py-2.5 text-xs font-semibold rounded-t-xl border-b-2 transition-colors ${
            activeTab === 'ageing'
              ? 'border-emerald-600 text-emerald-700 bg-emerald-50/50'
              : 'border-transparent text-slate-500 hover:text-slate-800'
          }`}
        >
          <Hourglass className="h-4 w-4" />
          <span>Storage Ageing Analysis ({totalAgeingItems})</span>
        </button>
      </div>

      {(stockError || ageingError) && (
        <div className="p-4 rounded-xl bg-rose-50 border border-rose-200 text-rose-700 text-xs flex items-center gap-2">
          <AlertCircle className="h-4 w-4 shrink-0" />
          <span>Unable to retrieve produce stock. Please try again.</span>
        </div>
      )}

      {/* Filter Toolbar */}
      <div className="p-4 rounded-2xl bg-white border border-slate-200/80 shadow-sm flex flex-col sm:flex-row items-center gap-3">
        <div className="relative flex-1 w-full">
          <Search className="absolute left-3 top-2.5 h-4 w-4 text-slate-400" />
          <input
            type="text"
            placeholder="Search commodity or variety..."
            value={commoditySearch}
            onChange={(e) => setCommoditySearch(e.target.value)}
            className="w-full pl-9 pr-3 py-2 text-xs rounded-xl border border-slate-200 bg-slate-50/50 text-slate-900 focus:outline-none focus:ring-2 focus:ring-emerald-500"
          />
        </div>

        {activeTab === 'ageing' && (
          <div className="w-full sm:w-48">
            <select
              value={ageingBracketFilter}
              onChange={(e) => setAgeingBracketFilter(e.target.value)}
              className="w-full py-2 px-3 text-xs rounded-xl border border-slate-200 bg-white text-slate-700 focus:outline-none focus:ring-2 focus:ring-emerald-500"
            >
              <option value="">All Ageing Brackets</option>
              <option value="0-30">0-30 Days</option>
              <option value="31-60">31-60 Days</option>
              <option value="61-90">61-90 Days</option>
              <option value="91-180">91-180 Days</option>
              <option value=">180">&gt;180 Days</option>
            </select>
          </div>
        )}

        <div className="w-full sm:w-48">
          <select
            value={statusFilter}
            onChange={(e) => setStatusFilter(e.target.value)}
            className="w-full py-2 px-3 text-xs rounded-xl border border-slate-200 bg-white text-slate-700 focus:outline-none focus:ring-2 focus:ring-emerald-500"
          >
            <option value="">All Quality Statuses</option>
            <option value="ACTIVE">ACTIVE</option>
            <option value="QUARANTINE">QUARANTINE</option>
            <option value="DAMAGED">DAMAGED</option>
            <option value="DEPLETED">DEPLETED</option>
          </select>
        </div>
      </div>

      {/* Main Stock Content Table */}
      {activeTab === 'batches' ? (
        /* Tab 1: Active Produce Batches */
        <div className="rounded-2xl border border-slate-200/80 bg-white shadow-sm overflow-hidden">
          <div className="px-5 py-3.5 border-b border-slate-200 flex items-center justify-between bg-slate-50/40">
            <div className="flex items-center gap-2">
              <Boxes className="h-4 w-4 text-emerald-600" />
              <h2 className="text-xs font-bold uppercase tracking-wider text-slate-700">
                Stored Produce Batches ({totalBatches})
              </h2>
            </div>
            <div className="text-[11px] text-slate-400">
              Internal storage slot coordinates are masked for facility confidentiality
            </div>
          </div>

          <div className="overflow-x-auto">
            <table className="w-full text-xs text-left">
              <thead className="bg-slate-50 text-slate-500 uppercase tracking-wider text-[10px] border-b border-slate-200">
                <tr>
                  <th className="py-3 px-4">Batch Number</th>
                  <th className="py-3 px-4">Produce Details</th>
                  <th className="py-3 px-4">Warehouse Facility</th>
                  <th className="py-3 px-4 text-right">Stored Balance</th>
                  <th className="py-3 px-4 text-right">Initial Intake</th>
                  <th className="py-3 px-4">Received Date</th>
                  <th className="py-3 px-4 text-center">Ageing</th>
                  <th className="py-3 px-4 text-center">Status</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {loadingStock ? (
                  <tr>
                    <td colSpan={8} className="py-12 text-center text-slate-400">
                      <div className="inline-block animate-spin rounded-full h-6 w-6 border-b-2 border-emerald-600"></div>
                      <p className="mt-2 text-xs">Loading produce stock...</p>
                    </td>
                  </tr>
                ) : stockData?.items && stockData.items.length > 0 ? (
                  stockData.items.map((item) => (
                    <tr key={item.batch_id} className="hover:bg-slate-50/60 transition-colors">
                      <td className="py-3 px-4 font-mono font-semibold text-slate-900">
                        {item.batch_number}
                      </td>
                      <td className="py-3 px-4">
                        <div className="font-semibold text-slate-900">{item.commodity}</div>
                        <div className="text-[11px] text-slate-500">
                          {item.variety} {item.grade ? `• Grade ${item.grade}` : ''}
                        </div>
                      </td>
                      <td className="py-3 px-4 text-slate-700 font-medium">
                        {item.warehouse_name}
                      </td>
                      <td className="py-3 px-4 text-right font-mono font-bold text-emerald-800 text-sm">
                        {formatDecimal(item.current_quantity)} {item.unit}
                      </td>
                      <td className="py-3 px-4 text-right font-mono text-slate-500">
                        {formatDecimal(item.original_quantity)} {item.unit}
                      </td>
                      <td className="py-3 px-4 text-slate-600">{item.received_date}</td>
                      <td className="py-3 px-4 text-center">
                        <div className="inline-flex items-center gap-1 font-mono text-slate-700 font-semibold bg-slate-100 px-2 py-0.5 rounded-lg text-[11px]">
                          <Clock className="h-3 w-3 text-slate-400" />
                          <span>{item.days_in_storage} d</span>
                        </div>
                      </td>
                      <td className="py-3 px-4 text-center">{getStatusBadge(item.status)}</td>
                    </tr>
                  ))
                ) : (
                  <tr>
                    <td colSpan={8} className="py-12 text-center text-slate-400">
                      <Boxes className="h-8 w-8 mx-auto text-slate-300 mb-2" />
                      <p className="text-xs font-medium text-slate-600">No produce batches found.</p>
                      <p className="text-[11px] text-slate-400 mt-0.5">
                        Batches will appear here once Goods Receipt (GRN) intake is approved by the warehouse.
                      </p>
                    </td>
                  </tr>
                )}
              </tbody>
            </table>
          </div>
        </div>
      ) : (
        /* Tab 2: Storage Ageing Analysis */
        <div className="rounded-2xl border border-slate-200/80 bg-white shadow-sm overflow-hidden">
          <div className="px-5 py-3.5 border-b border-slate-200 flex items-center justify-between bg-slate-50/40">
            <div className="flex items-center gap-2">
              <Hourglass className="h-4 w-4 text-emerald-600" />
              <h2 className="text-xs font-bold uppercase tracking-wider text-slate-700">
                Storage Ageing Breakdown ({totalAgeingItems})
              </h2>
            </div>
            <div className="text-[11px] text-slate-400">
              Categorized elapsed days in storage since initial arrival
            </div>
          </div>

          <div className="overflow-x-auto">
            <table className="w-full text-xs text-left">
              <thead className="bg-slate-50 text-slate-500 uppercase tracking-wider text-[10px] border-b border-slate-200">
                <tr>
                  <th className="py-3 px-4">Batch Number</th>
                  <th className="py-3 px-4">Produce Details</th>
                  <th className="py-3 px-4">Warehouse Facility</th>
                  <th className="py-3 px-4 text-right">Remaining Stock</th>
                  <th className="py-3 px-4 text-center">Ageing Bracket</th>
                  <th className="py-3 px-4 text-center">Days in Storage</th>
                  <th className="py-3 px-4">Received Date</th>
                  <th className="py-3 px-4 text-center">Status</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {loadingAgeing ? (
                  <tr>
                    <td colSpan={8} className="py-12 text-center text-slate-400">
                      <div className="inline-block animate-spin rounded-full h-6 w-6 border-b-2 border-emerald-600"></div>
                      <p className="mt-2 text-xs">Calculating storage ageing...</p>
                    </td>
                  </tr>
                ) : ageingData?.items && ageingData.items.length > 0 ? (
                  ageingData.items.map((item) => (
                    <tr key={item.batch_id} className="hover:bg-slate-50/60 transition-colors">
                      <td className="py-3 px-4 font-mono font-semibold text-slate-900">
                        {item.batch_number}
                      </td>
                      <td className="py-3 px-4">
                        <div className="font-semibold text-slate-900">{item.commodity}</div>
                        <div className="text-[11px] text-slate-500">
                          {item.variety} {item.grade ? `• Grade ${item.grade}` : ''}
                        </div>
                      </td>
                      <td className="py-3 px-4 text-slate-700 font-medium">
                        {item.warehouse_name}
                      </td>
                      <td className="py-3 px-4 text-right font-mono font-bold text-emerald-800 text-sm">
                        {formatDecimal(item.current_quantity)} {item.unit}
                      </td>
                      <td className="py-3 px-4 text-center">{getAgeingBadge(item.ageing_bracket)}</td>
                      <td className="py-3 px-4 text-center font-mono font-bold text-slate-700">
                        {item.days_in_storage} days
                      </td>
                      <td className="py-3 px-4 text-slate-600">{item.received_date}</td>
                      <td className="py-3 px-4 text-center">{getStatusBadge(item.status)}</td>
                    </tr>
                  ))
                ) : (
                  <tr>
                    <td colSpan={8} className="py-12 text-center text-slate-400">
                      <Hourglass className="h-8 w-8 mx-auto text-slate-300 mb-2" />
                      <p className="text-xs font-medium text-slate-600">No ageing records found.</p>
                    </td>
                  </tr>
                )}
              </tbody>
            </table>
          </div>
        </div>
      )}
    </div>
  );
};
