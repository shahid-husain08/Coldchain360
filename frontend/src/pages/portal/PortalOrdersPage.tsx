import React, { useState, useMemo } from 'react';
import {
  Truck,
  Plus,
  Download,
  Search,
  RefreshCw,
  ChevronDown,
  ChevronUp,
  AlertCircle,
  Eye,
  CheckCircle2,
  Clock,
  Package,
  X,
  FileText,
  ShieldCheck,
} from 'lucide-react';
import { useCustomerOutwardOrders, useCustomerOutwardHistory } from '../../hooks/usePortal';
import { portalApi } from '../../api/portalApi';
import { PortalNewOrderModal } from '../../components/portal/PortalNewOrderModal';
import { PortalOrderDetailModal } from '../../components/portal/PortalOrderDetailModal';
import { Badge } from '../../components/common/Badge';
import { formatDecimal, addDecimals } from '../../utils/decimal';
import { OutwardOrderStatus, DispatchStatus } from '../../types/outward';

export const PortalOrdersPage: React.FC = () => {
  const [activeTab, setActiveTab] = useState<'orders' | 'history'>('orders');
  const [orderModalOpen, setOrderModalOpen] = useState(false);
  const [selectedOrderId, setSelectedOrderId] = useState<string | null>(null);
  const [searchQuery, setSearchQuery] = useState('');
  const [statusFilter, setStatusFilter] = useState<string>('');
  const [isExporting, setIsExporting] = useState(false);
  const [expandedOrders, setExpandedOrders] = useState<Record<string, boolean>>({});

  // Query outward orders
  const {
    data: ordersData,
    isLoading: loadingOrders,
    isFetching: fetchingOrders,
    error: ordersError,
    refetch: refetchOrders,
  } = useCustomerOutwardOrders({
    order_number: searchQuery.trim() || undefined,
    status: (statusFilter as OutwardOrderStatus) || undefined,
    limit: 50,
    offset: 0,
  });

  // Query outward dispatches history
  const {
    data: historyData,
    isLoading: loadingHistory,
    isFetching: fetchingHistory,
    error: historyError,
    refetch: refetchHistory,
  } = useCustomerOutwardHistory({
    vehicle_number: searchQuery.trim() || undefined,
    status: (statusFilter as DispatchStatus) || undefined,
    limit: 50,
    offset: 0,
  });

  const toggleExpand = (orderId: string) => {
    setExpandedOrders((prev) => ({ ...prev, [orderId]: !prev[orderId] }));
  };

  const handleExportHistory = async () => {
    setIsExporting(true);
    try {
      await portalApi.exportCustomerOutwardCsv({
        vehicle_number: searchQuery.trim() || undefined,
        status: statusFilter || undefined,
      });
    } catch {
      // Handled in downloadBlob
    } finally {
      setIsExporting(false);
    }
  };

  const handleClearFilters = () => {
    setSearchQuery('');
    setStatusFilter('');
  };

  const hasActiveFilters = Boolean(searchQuery.trim() || statusFilter);

  const getOrderStatusBadge = (status: string) => {
    switch (status) {
      case 'COMPLETED':
        return <Badge variant="success">COMPLETED</Badge>;
      case 'PARTIALLY_DISPATCHED':
        return <Badge variant="accent">PARTIAL DISPATCH</Badge>;
      case 'CONFIRMED':
        return <Badge variant="accent">CONFIRMED (PICKING)</Badge>;
      case 'DRAFT':
        return <Badge variant="warning">DRAFT REQUEST</Badge>;
      case 'CANCELLED':
        return <Badge variant="danger">CANCELLED</Badge>;
      default:
        return <Badge variant="neutral">{status}</Badge>;
    }
  };

  const orders = ordersData?.items || [];
  const dispatches = historyData?.items || [];

  // Summary Metrics calculated from loaded items (Accurately labeled as page/filtered view)
  const orderMetrics = useMemo(() => {
    let activeCount = 0;
    let completedCount = 0;
    let totalDispatched = '0.00';
    let primaryUnit = 'BAGS';

    for (const ord of orders) {
      if (ord.status === 'DRAFT' || ord.status === 'CONFIRMED' || ord.status === 'PARTIALLY_DISPATCHED') {
        activeCount += 1;
      } else if (ord.status === 'COMPLETED') {
        completedCount += 1;
      }
      for (const line of ord.lines || []) {
        totalDispatched = addDecimals(totalDispatched, line.dispatched_quantity);
        if (line.unit) primaryUnit = line.unit;
      }
    }

    return {
      activeCount,
      completedCount,
      totalDispatched,
      primaryUnit,
    };
  }, [orders]);

  const isFetching = activeTab === 'orders' ? fetchingOrders : fetchingHistory;
  const isLoading = activeTab === 'orders' ? loadingOrders : loadingHistory;

  return (
    <div className="space-y-6">
      {/* Header */}
      <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-4">
        <div>
          <h1 className="text-xl font-bold text-slate-900 tracking-tight">Produce Withdrawal & Dispatches</h1>
          <p className="text-xs text-slate-500 mt-0.5">
            Place withdrawal requests, track warehouse batch picking, and view vehicle gate pass logs
          </p>
        </div>
        <div className="flex items-center gap-2">
          <button
            onClick={() => (activeTab === 'orders' ? refetchOrders() : refetchHistory())}
            disabled={isFetching}
            className="p-2 rounded-xl border border-slate-200/80 bg-white hover:bg-slate-50 text-slate-600 text-xs font-medium transition-colors disabled:opacity-50"
            title="Refresh records"
            type="button"
          >
            <RefreshCw className={`h-4 w-4 ${isFetching ? 'animate-spin text-emerald-600' : ''}`} />
          </button>
          {activeTab === 'history' && (
            <button
              onClick={handleExportHistory}
              disabled={isExporting || dispatches.length === 0}
              className="inline-flex items-center gap-1.5 px-3.5 py-2 rounded-xl border border-slate-200/80 bg-white hover:bg-slate-50 text-slate-700 text-xs font-semibold shadow-sm transition-colors disabled:opacity-50"
              type="button"
            >
              <Download className="h-4 w-4" />
              <span>{isExporting ? 'Exporting...' : 'Export Dispatch CSV'}</span>
            </button>
          )}
          <button
            onClick={() => setOrderModalOpen(true)}
            className="inline-flex items-center gap-1.5 px-3.5 py-2 rounded-xl bg-emerald-600 hover:bg-emerald-700 text-white text-xs font-semibold shadow-sm transition-colors"
            type="button"
          >
            <Plus className="h-4 w-4" />
            <span>Place Withdrawal Order</span>
          </button>
        </div>
      </div>

      {/* Dock & Stock Deduction Invariant Notice */}
      <div className="p-4 rounded-2xl bg-slate-50 border border-slate-200/80 flex items-start gap-3 text-xs text-slate-700">
        <ShieldCheck className="h-4 w-4 text-emerald-600 mt-0.5 shrink-0" />
        <div>
          <span className="font-semibold text-slate-900">Inventory Deduction Invariant:</span> Submitting a withdrawal order creates a commercial request. Stock is soft-allocated upon warehouse manager confirmation, and permanently deducted from physical inventory only upon physical dispatch authorization at the gate.
        </div>
      </div>

      {/* Summary KPI Cards (Accurately labeled for page view) */}
      <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
        <div className="p-4 rounded-2xl bg-white border border-slate-200/80 shadow-sm">
          <div className="flex items-center justify-between">
            <span className="text-xs font-semibold text-slate-500">Total Withdrawal Orders</span>
            <div className="h-8 w-8 rounded-xl bg-purple-50 text-purple-700 flex items-center justify-center">
              <Truck className="h-4 w-4" />
            </div>
          </div>
          <div className="mt-2 flex items-baseline gap-2">
            <span className="text-2xl font-bold tracking-tight text-slate-900 font-mono">
              {ordersData?.total || 0}
            </span>
            <span className="text-xs text-slate-400">total orders</span>
          </div>
          <div className="text-[10px] text-slate-400 mt-0.5">Recorded historical orders</div>
        </div>

        <div className="p-4 rounded-2xl bg-white border border-slate-200/80 shadow-sm">
          <div className="flex items-center justify-between">
            <span className="text-xs font-semibold text-slate-500">Active Orders</span>
            <div className="h-8 w-8 rounded-xl bg-amber-50 text-amber-700 flex items-center justify-center">
              <Clock className="h-4 w-4" />
            </div>
          </div>
          <div className="mt-2 flex items-baseline gap-2">
            <span className="text-2xl font-bold tracking-tight text-slate-900 font-mono">
              {orderMetrics.activeCount}
            </span>
            <span className="text-xs font-semibold text-amber-700">processing</span>
          </div>
          <div className="text-[10px] text-slate-400 mt-0.5">Draft or confirmed on current view</div>
        </div>

        <div className="p-4 rounded-2xl bg-white border border-slate-200/80 shadow-sm">
          <div className="flex items-center justify-between">
            <span className="text-xs font-semibold text-slate-500">Fully Dispatched</span>
            <div className="h-8 w-8 rounded-xl bg-emerald-50 text-emerald-700 flex items-center justify-center">
              <CheckCircle2 className="h-4 w-4" />
            </div>
          </div>
          <div className="mt-2 flex items-baseline gap-2">
            <span className="text-2xl font-bold tracking-tight text-slate-900 font-mono">
              {orderMetrics.completedCount}
            </span>
            <span className="text-xs font-semibold text-emerald-700">completed</span>
          </div>
          <div className="text-[10px] text-slate-400 mt-0.5">Completed orders on current view</div>
        </div>

        <div className="p-4 rounded-2xl bg-white border border-slate-200/80 shadow-sm">
          <div className="flex items-center justify-between">
            <span className="text-xs font-semibold text-slate-500">Dispatched Volume</span>
            <div className="h-8 w-8 rounded-xl bg-blue-50 text-blue-700 flex items-center justify-center">
              <Package className="h-4 w-4" />
            </div>
          </div>
          <div className="mt-2 flex items-baseline gap-2">
            <span className="text-2xl font-bold tracking-tight text-slate-900 font-mono">
              {formatDecimal(orderMetrics.totalDispatched)}
            </span>
            <span className="text-xs font-semibold text-blue-700 uppercase">
              {orderMetrics.primaryUnit}
            </span>
          </div>
          <div className="text-[10px] text-slate-400 mt-0.5">Fulfilled produce on current view</div>
        </div>
      </div>

      {(ordersError || historyError) && (
        <div className="p-4 rounded-xl bg-rose-50 border border-rose-200 text-rose-700 text-xs flex items-center justify-between">
          <div className="flex items-center gap-2">
            <AlertCircle className="h-4 w-4 shrink-0" />
            <span>Unable to retrieve orders or dispatch data. Please check your connection or retry.</span>
          </div>
          <button
            onClick={() => (activeTab === 'orders' ? refetchOrders() : refetchHistory())}
            type="button"
            className="px-3 py-1 rounded-lg bg-rose-100 hover:bg-rose-200 text-rose-800 font-semibold text-xs transition-colors"
          >
            Retry
          </button>
        </div>
      )}

      {/* Tabs */}
      <div className="flex items-center gap-2 border-b border-slate-200">
        <button
          onClick={() => {
            setActiveTab('orders');
            handleClearFilters();
          }}
          type="button"
          className={`pb-3 px-3 text-xs font-semibold border-b-2 transition-colors ${
            activeTab === 'orders'
              ? 'border-emerald-600 text-emerald-800'
              : 'border-transparent text-slate-500 hover:text-slate-800'
          }`}
        >
          Withdrawal Orders ({ordersData?.total || 0})
        </button>
        <button
          onClick={() => {
            setActiveTab('history');
            handleClearFilters();
          }}
          type="button"
          className={`pb-3 px-3 text-xs font-semibold border-b-2 transition-colors ${
            activeTab === 'history'
              ? 'border-emerald-600 text-emerald-800'
              : 'border-transparent text-slate-500 hover:text-slate-800'
          }`}
        >
          Vehicle Dispatches & Gate Passes ({historyData?.total || 0})
        </button>
      </div>

      {/* Search & Filter Toolbar */}
      <div className="p-4 rounded-2xl bg-white border border-slate-200/80 shadow-sm space-y-3">
        <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-3">
          <div className="relative">
            <Search className="absolute left-3 top-2.5 h-4 w-4 text-slate-400" />
            <input
              type="text"
              placeholder={
                activeTab === 'orders'
                  ? 'Search by order sequence number...'
                  : 'Search by vehicle registration...'
              }
              value={searchQuery}
              onChange={(e) => setSearchQuery(e.target.value)}
              className="w-full pl-9 pr-3 py-2 text-xs rounded-xl border border-slate-200 bg-slate-50/50 text-slate-900 placeholder:text-slate-400 focus:outline-none focus:ring-2 focus:ring-emerald-500"
            />
          </div>

          <div>
            <select
              value={statusFilter}
              onChange={(e) => setStatusFilter(e.target.value)}
              title="Filter by status"
              className="w-full py-2 px-3 text-xs rounded-xl border border-slate-200 bg-white text-slate-700 focus:outline-none focus:ring-2 focus:ring-emerald-500"
            >
              <option value="">All Statuses</option>
              {activeTab === 'orders' ? (
                <>
                  <option value="DRAFT">DRAFT (Pending Review)</option>
                  <option value="CONFIRMED">CONFIRMED (Processing)</option>
                  <option value="PARTIALLY_DISPATCHED">PARTIALLY DISPATCHED</option>
                  <option value="COMPLETED">COMPLETED</option>
                  <option value="CANCELLED">CANCELLED</option>
                </>
              ) : (
                <>
                  <option value="DISPATCHED">DISPATCHED (Departed)</option>
                  <option value="PICKED">PICKED (Staged)</option>
                  <option value="PICKING">PICKING</option>
                  <option value="DRAFT">DRAFT</option>
                  <option value="CANCELLED">CANCELLED</option>
                </>
              )}
            </select>
          </div>
        </div>

        {hasActiveFilters && (
          <div className="flex items-center justify-between pt-2 border-t border-slate-100 text-xs">
            <span className="text-slate-500">Filtered view active</span>
            <button
              onClick={handleClearFilters}
              type="button"
              className="inline-flex items-center gap-1 text-emerald-700 hover:text-emerald-800 font-semibold"
            >
              <X className="h-3.5 w-3.5" />
              <span>Clear filters</span>
            </button>
          </div>
        )}
      </div>

      {/* Tab 1: Orders Directory */}
      {activeTab === 'orders' && (
        <div className="rounded-2xl border border-slate-200/80 bg-white shadow-sm overflow-hidden">
          <div className="px-5 py-3.5 border-b border-slate-200 flex items-center justify-between bg-slate-50/40">
            <div className="flex items-center gap-2">
              <Truck className="h-4 w-4 text-emerald-600" />
              <h2 className="text-xs font-bold uppercase tracking-wider text-slate-700">
                Customer Withdrawal Orders ({ordersData?.total || 0})
              </h2>
            </div>
            <div className="text-[11px] text-slate-400">
              Commercial requests awaiting warehouse staging and dispatch
            </div>
          </div>

          <div className="divide-y divide-slate-100">
            {isLoading ? (
              <div className="py-12 text-center text-slate-400">
                <div className="inline-block animate-spin rounded-full h-6 w-6 border-b-2 border-emerald-600"></div>
                <p className="mt-2 text-xs">Loading withdrawal orders...</p>
              </div>
            ) : orders.length > 0 ? (
              orders.map((order) => {
                const isExpanded = !!expandedOrders[order.id];
                return (
                  <div key={order.id} className="p-4 hover:bg-slate-50/40 transition-colors">
                    <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-3">
                      <div className="flex items-center gap-3">
                        <div className="h-10 w-10 rounded-xl bg-purple-100 text-purple-800 flex items-center justify-center font-bold text-xs shadow-sm">
                          <Truck className="h-5 w-5" />
                        </div>
                        <div>
                          <div className="font-bold text-slate-900 text-sm flex items-center gap-2">
                            <span className="font-mono">{order.order_number}</span>
                            {getOrderStatusBadge(order.status)}
                          </div>
                          <div className="text-[11px] text-slate-400 mt-0.5">
                            Ordered: <span className="text-slate-600 font-medium">{order.order_date}</span> • Requested Pickup:{' '}
                            <span className="font-medium text-slate-700">
                              {order.requested_dispatch_date || 'Standard'}
                            </span>
                          </div>
                        </div>
                      </div>

                      <div className="flex items-center gap-3">
                        <div className="text-right text-xs">
                          <div className="text-slate-600 font-medium">Produce Lines: {order.lines?.length || 0}</div>
                          {order.notes && (
                            <div className="text-[11px] text-slate-400 max-w-xs truncate">{order.notes}</div>
                          )}
                        </div>

                        <button
                          onClick={() => setSelectedOrderId(order.id)}
                          type="button"
                          className="inline-flex items-center gap-1 px-3 py-1.5 rounded-lg border border-slate-200 bg-white hover:bg-slate-50 text-slate-700 text-xs font-semibold shadow-xs transition-colors"
                          title="View Order Details & Fulfillment"
                        >
                          <Eye className="h-3.5 w-3.5 text-slate-500" />
                          <span>Details</span>
                        </button>

                        <button
                          onClick={() => toggleExpand(order.id)}
                          type="button"
                          className="p-1.5 rounded-lg border border-slate-200 text-slate-500 hover:bg-slate-100 transition-colors"
                          title="Toggle line details"
                        >
                          {isExpanded ? <ChevronUp className="h-4 w-4" /> : <ChevronDown className="h-4 w-4" />}
                        </button>
                      </div>
                    </div>

                    {/* Expandable Order Lines Table */}
                    {isExpanded && (
                      <div className="mt-4 pt-3 border-t border-slate-100">
                        <div className="overflow-x-auto rounded-xl border border-slate-200/80 bg-slate-50/60">
                          <table className="w-full text-xs text-left">
                            <thead className="bg-slate-100/70 text-slate-500 uppercase tracking-wider text-[10px]">
                              <tr>
                                <th className="py-2 px-3">Commodity</th>
                                <th className="py-2 px-3">Variety / Grade</th>
                                <th className="py-2 px-3 text-right">Requested Qty</th>
                                <th className="py-2 px-3 text-right">Warehouse Allocated</th>
                                <th className="py-2 px-3 text-right">Dispatched</th>
                              </tr>
                            </thead>
                            <tbody className="divide-y divide-slate-100 bg-white">
                              {order.lines.map((line) => (
                                <tr key={line.id}>
                                  <td className="py-2 px-3 font-semibold text-slate-900">{line.commodity}</td>
                                  <td className="py-2 px-3 text-slate-600">
                                    {line.variety} {line.grade ? `• Grade ${line.grade}` : ''}
                                  </td>
                                  <td className="py-2 px-3 text-right font-mono font-medium text-slate-800">
                                    {formatDecimal(line.requested_quantity)} {line.unit}
                                  </td>
                                  <td className="py-2 px-3 text-right font-mono text-purple-700">
                                    {formatDecimal(line.allocated_quantity)} {line.unit}
                                  </td>
                                  <td className="py-2 px-3 text-right font-mono font-bold text-emerald-800">
                                    {formatDecimal(line.dispatched_quantity)} {line.unit}
                                  </td>
                                </tr>
                              ))}
                            </tbody>
                          </table>
                        </div>
                      </div>
                    )}
                  </div>
                );
              })
            ) : (
              <div className="py-12 text-center text-slate-400">
                <Truck className="h-8 w-8 mx-auto text-slate-300 mb-2" />
                <p className="text-xs font-medium text-slate-600">No withdrawal orders found.</p>
                <p className="text-[11px] text-slate-400 mt-1">
                  {hasActiveFilters
                    ? 'Try clearing active search or status filters.'
                    : "Click 'Place Withdrawal Order' above to submit a new commercial withdrawal."}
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
              </div>
            )}
          </div>
        </div>
      )}

      {/* Tab 2: Dispatches & Gate Passes History */}
      {activeTab === 'history' && (
        <div className="rounded-2xl border border-slate-200/80 bg-white shadow-sm overflow-hidden">
          <div className="px-5 py-3.5 border-b border-slate-200 flex items-center justify-between bg-slate-50/40">
            <div className="flex items-center gap-2">
              <FileText className="h-4 w-4 text-emerald-600" />
              <h2 className="text-xs font-bold uppercase tracking-wider text-slate-700">
                Authorized Dispatches & Gate Passes ({historyData?.total || 0})
              </h2>
            </div>
            <div className="text-[11px] text-slate-400">
              Transport vehicle scale readings and facility exit audit
            </div>
          </div>

          <div className="overflow-x-auto">
            <table className="w-full text-xs text-left">
              <thead className="bg-slate-50 text-slate-500 uppercase tracking-wider text-[10px] border-b border-slate-200">
                <tr>
                  <th className="py-3 px-4">Dispatch #</th>
                  <th className="py-3 px-4">Linked Order</th>
                  <th className="py-3 px-4">Transport Vehicle</th>
                  <th className="py-3 px-4 text-right">Net Produce Departed</th>
                  <th className="py-3 px-4">Digital Gate Pass</th>
                  <th className="py-3 px-4">Departure Time</th>
                  <th className="py-3 px-4 text-center">Dispatch Status</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {isLoading ? (
                  <tr>
                    <td colSpan={7} className="py-12 text-center text-slate-400">
                      <div className="inline-block animate-spin rounded-full h-6 w-6 border-b-2 border-emerald-600"></div>
                      <p className="mt-2 text-xs">Loading dispatch records...</p>
                    </td>
                  </tr>
                ) : dispatches.length > 0 ? (
                  dispatches.map((item) => (
                    <tr key={item.dispatch_id} className="hover:bg-slate-50/60 transition-colors">
                      <td className="py-3 px-4 font-mono font-semibold text-slate-900">
                        {item.dispatch_number}
                      </td>
                      <td className="py-3 px-4 font-mono text-slate-700">
                        #{item.order_number}
                      </td>
                      <td className="py-3 px-4">
                        <div className="font-semibold text-slate-900">{item.vehicle_number || '---'}</div>
                        {item.driver_name && (
                          <div className="text-[11px] text-slate-500">Driver: {item.driver_name}</div>
                        )}
                      </td>
                      <td className="py-3 px-4 text-right font-mono font-bold text-emerald-800 text-sm">
                        {formatDecimal(item.net_dispatched_quantity)} {item.unit}
                        {Number(item.returned_quantity) > 0 && (
                          <div className="text-[10px] text-rose-600 font-normal">
                            Returned: {formatDecimal(item.returned_quantity)} {item.unit}
                          </div>
                        )}
                      </td>
                      <td className="py-3 px-4">
                        {item.gate_pass_number ? (
                          <div>
                            <span className="font-mono font-bold text-emerald-700">
                              {item.gate_pass_number}
                            </span>
                            <div className="text-[10px] text-slate-400">{item.gate_pass_status}</div>
                          </div>
                        ) : (
                          <span className="text-slate-400 italic">Pending gate-pass</span>
                        )}
                      </td>
                      <td className="py-3 px-4 text-slate-600">
                        {item.departed_at
                          ? new Date(item.departed_at).toLocaleString()
                          : item.dispatched_at
                          ? `Authorized ${new Date(item.dispatched_at).toLocaleDateString()}`
                          : 'Loading dock'}
                      </td>
                      <td className="py-3 px-4 text-center">
                        <Badge
                          variant={
                            item.status === 'DISPATCHED'
                              ? 'success'
                              : item.status === 'PICKED'
                              ? 'accent'
                              : 'warning'
                          }
                        >
                          {item.status}
                        </Badge>
                      </td>
                    </tr>
                  ))
                ) : (
                  <tr>
                    <td colSpan={7} className="py-12 text-center text-slate-400">
                      <Truck className="h-8 w-8 mx-auto text-slate-300 mb-2" />
                      <p className="text-xs font-medium text-slate-600">No physical dispatches recorded yet.</p>
                      <p className="text-[11px] text-slate-400 mt-1">
                        Dispatches will appear here once warehouse operators pick and authorize shipments.
                      </p>
                    </td>
                  </tr>
                )}
              </tbody>
            </table>
          </div>
        </div>
      )}

      {/* Place Withdrawal Order Modal */}
      <PortalNewOrderModal
        isOpen={orderModalOpen}
        onClose={() => setOrderModalOpen(false)}
        onSuccess={() => {
          refetchOrders();
        }}
      />

      {/* Order Detail Modal */}
      <PortalOrderDetailModal
        orderId={selectedOrderId}
        isOpen={Boolean(selectedOrderId)}
        onClose={() => setSelectedOrderId(null)}
      />
    </div>
  );
};
