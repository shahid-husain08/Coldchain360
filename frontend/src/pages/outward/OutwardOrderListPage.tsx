import React, { useState, useMemo } from 'react';
import { useNavigate } from 'react-router-dom';
import {
  Plus,
  Search,
  ChevronLeft,
  ChevronRight,
  X,
  FileText,
  Truck,
  ShieldCheck,
} from 'lucide-react';
import { useAuth } from '../../context/AuthContext';
import { useOutwardOrders, useOutwardDispatches, useGatePasses } from '../../hooks/useOutward';
import { useCustomers } from '../../hooks/useCustomers';
import { useWarehouses } from '../../hooks/useWarehouses';
import { OutwardOrderStatus } from '../../types/outward';
import { PageHeader } from '../../components/common/PageHeader';
import { Button } from '../../components/common/Button';
import { Input } from '../../components/common/Input';
import { Select } from '../../components/common/Select';
import { LoadingSpinner } from '../../components/common/LoadingSpinner';
import { ErrorAlert } from '../../components/common/ErrorAlert';
import { EmptyState } from '../../components/common/EmptyState';
import { OutwardOrderStatusBadge } from '../../components/outward/OutwardOrderStatusBadge';
import { DispatchStatusBadge } from '../../components/outward/DispatchStatusBadge';
import { GatePassStatusBadge } from '../../components/outward/GatePassStatusBadge';
import { OutwardOrderFormModal } from '../../components/outward/OutwardOrderFormModal';
import { formatDecimal, addDecimals } from '../../utils/decimal';

type ViewTab = 'ORDERS' | 'DISPATCHES' | 'GATE_PASSES';

export const OutwardOrderListPage: React.FC = () => {
  const navigate = useNavigate();
  const { role } = useAuth();
  const canCreate = role === 'OWNER' || role === 'WAREHOUSE_MANAGER' || role === 'STAFF';

  // Active Main View Tab
  const [activeTab, setActiveTab] = useState<ViewTab>('ORDERS');

  // Filters State
  const [searchTerm, setSearchTerm] = useState('');
  const [debouncedSearch, setDebouncedSearch] = useState('');
  const [statusFilter, setStatusFilter] = useState<OutwardOrderStatus | 'ALL'>('ALL');
  const [customerFilter, setCustomerFilter] = useState('');
  const [warehouseFilter, setWarehouseFilter] = useState('');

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

  // Query Outward Orders
  const orderQueryParams = useMemo(() => {
    return {
      limit: pageSize,
      offset: (page - 1) * pageSize,
      status: statusFilter !== 'ALL' ? statusFilter : undefined,
      customer_id: customerFilter || undefined,
      warehouse_id: warehouseFilter || undefined,
      order_number: debouncedSearch ? debouncedSearch : undefined,
    };
  }, [page, pageSize, statusFilter, customerFilter, warehouseFilter, debouncedSearch]);

  const { data: ordersResponse, isLoading: ordersLoading, isError: ordersError, error: orderErr, refetch: refetchOrders } =
    useOutwardOrders(orderQueryParams);

  // Query Dispatches (for Dispatches Tab)
  const { data: dispatchesResponse, isLoading: dispatchesLoading } = useOutwardDispatches({
    limit: pageSize,
    offset: (page - 1) * pageSize,
    dispatch_number: debouncedSearch ? debouncedSearch : undefined,
  });

  // Query Gate Passes (for Gate Passes Tab)
  const { data: gatePassesResponse, isLoading: gatePassesLoading } = useGatePasses({
    limit: pageSize,
    offset: (page - 1) * pageSize,
    vehicle_number: debouncedSearch ? debouncedSearch : undefined,
  });

  // Master Data Lookup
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

  const totalPages = ordersResponse ? Math.ceil(ordersResponse.total / pageSize) : 0;

  const handleResetFilters = () => {
    setSearchTerm('');
    setStatusFilter('ALL');
    setCustomerFilter('');
    setWarehouseFilter('');
    setPage(1);
  };

  const hasActiveFilters =
    Boolean(searchTerm) || statusFilter !== 'ALL' || Boolean(customerFilter) || Boolean(warehouseFilter);

  return (
    <div className="space-y-6">
      {/* Top Header */}
      <PageHeader
        title="Outward Fulfillment & Dispatch"
        subtitle="Manage customer withdrawal orders, batch picking, dock weigh-out, and perimeter gate clearance"
        actionSlot={
          canCreate ? (
            <Button onClick={() => setIsCreateModalOpen(true)}>
              <Plus className="h-4 w-4 mr-2" />
              New Outward Order
            </Button>
          ) : undefined
        }
      />

      {/* Main Section Navigation Tabs (Orders / Dispatches / Gate Passes) */}
      <div className="flex border-b border-slate-200 space-x-6">
        <button
          onClick={() => {
            setActiveTab('ORDERS');
            setPage(1);
          }}
          className={`pb-3 text-xs font-semibold uppercase tracking-wider transition-colors border-b-2 flex items-center gap-2 ${
            activeTab === 'ORDERS'
              ? 'border-indigo-600 text-indigo-600'
              : 'border-transparent text-slate-500 hover:text-slate-700'
          }`}
        >
          <FileText className="h-4 w-4" />
          Outward Orders
          {ordersResponse && (
            <span className="px-1.5 py-0.5 rounded-full text-[10px] bg-slate-100 text-slate-700 font-mono">
              {ordersResponse.total}
            </span>
          )}
        </button>

        <button
          onClick={() => {
            setActiveTab('DISPATCHES');
            setPage(1);
          }}
          className={`pb-3 text-xs font-semibold uppercase tracking-wider transition-colors border-b-2 flex items-center gap-2 ${
            activeTab === 'DISPATCHES'
              ? 'border-indigo-600 text-indigo-600'
              : 'border-transparent text-slate-500 hover:text-slate-700'
          }`}
        >
          <Truck className="h-4 w-4" />
          Dispatches
          {dispatchesResponse && (
            <span className="px-1.5 py-0.5 rounded-full text-[10px] bg-slate-100 text-slate-700 font-mono">
              {dispatchesResponse.total}
            </span>
          )}
        </button>

        <button
          onClick={() => {
            setActiveTab('GATE_PASSES');
            setPage(1);
          }}
          className={`pb-3 text-xs font-semibold uppercase tracking-wider transition-colors border-b-2 flex items-center gap-2 ${
            activeTab === 'GATE_PASSES'
              ? 'border-indigo-600 text-indigo-600'
              : 'border-transparent text-slate-500 hover:text-slate-700'
          }`}
        >
          <ShieldCheck className="h-4 w-4" />
          Security Gate Passes
          {gatePassesResponse && (
            <span className="px-1.5 py-0.5 rounded-full text-[10px] bg-slate-100 text-slate-700 font-mono">
              {gatePassesResponse.total}
            </span>
          )}
        </button>
      </div>

      {/* ==================================================================== */}
      {/* TAB 1: OUTWARD ORDERS DIRECTORY */}
      {/* ==================================================================== */}
      {activeTab === 'ORDERS' && (
        <div className="space-y-4">
          {/* Order Status Filters */}
          <div className="flex border-b border-slate-200 space-x-3 overflow-x-auto text-xs">
            {(['ALL', 'DRAFT', 'CONFIRMED', 'PARTIALLY_DISPATCHED', 'COMPLETED', 'CANCELLED'] as const).map(
              (tab) => (
                <button
                  key={tab}
                  onClick={() => {
                    setStatusFilter(tab);
                    setPage(1);
                  }}
                  className={`pb-2.5 font-semibold uppercase tracking-wider transition-colors border-b-2 whitespace-nowrap px-1 ${
                    statusFilter === tab
                      ? 'border-indigo-600 text-indigo-600'
                      : 'border-transparent text-slate-500 hover:text-slate-700'
                  }`}
                >
                  {tab === 'ALL' ? 'All Orders' : tab.replace('_', ' ')}
                </button>
              )
            )}
          </div>

          {/* Filter Bar */}
          <div className="bg-white p-4 rounded-xl border border-slate-200/80 shadow-sm space-y-3">
            <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-3">
              <Input
                placeholder="Search by Order #"
                value={searchTerm}
                onChange={(e) => setSearchTerm(e.target.value)}
                leftIcon={<Search className="h-4 w-4 text-slate-400" />}
              />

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

              {hasActiveFilters && (
                <div className="flex items-center">
                  <button
                    onClick={handleResetFilters}
                    className="inline-flex items-center text-xs text-rose-600 hover:text-rose-700 font-medium"
                  >
                    <X className="h-3.5 w-3.5 mr-1" />
                    Reset Filters
                  </button>
                </div>
              )}
            </div>
          </div>

          {/* Error View */}
          {ordersError && (
            <ErrorAlert
              title="Failed to Load Outward Orders"
              message={orderErr instanceof Error ? orderErr.message : 'Unknown network error occurred'}
              onRetry={() => refetchOrders()}
            />
          )}

          {/* Loading View */}
          {ordersLoading && (
            <div className="py-16 flex justify-center">
              <LoadingSpinner size="lg" message="Loading outward orders..." />
            </div>
          )}

          {/* Empty State */}
          {!ordersLoading && !ordersError && ordersResponse?.items.length === 0 && (
            <EmptyState
              title="No outward orders found"
              description={
                hasActiveFilters
                  ? 'No orders match the selected filters. Try clearing filters to see more results.'
                  : 'No outward withdrawal orders have been created yet. Click below to record your first customer order.'
              }
              actionLabel={canCreate && !hasActiveFilters ? 'New Outward Order' : undefined}
              onAction={canCreate && !hasActiveFilters ? () => setIsCreateModalOpen(true) : undefined}
            />
          )}

          {/* Orders Directory Table */}
          {!ordersLoading && !ordersError && ordersResponse && ordersResponse.items.length > 0 && (
            <div className="bg-white rounded-xl border border-slate-200/80 shadow-sm overflow-hidden">
              <div className="overflow-x-auto">
                <table className="w-full text-left border-collapse text-xs">
                  <thead>
                    <tr className="border-b border-slate-200 bg-slate-50/75 text-slate-500 font-semibold uppercase tracking-wider">
                      <th className="py-3 px-4">Order #</th>
                      <th className="py-3 px-4">Order Date</th>
                      <th className="py-3 px-4">Customer & Facility</th>
                      <th className="py-3 px-4">Requested Produce</th>
                      <th className="py-3 px-4 text-right">Requested Qty</th>
                      <th className="py-3 px-4 text-right">Dispatched Qty</th>
                      <th className="py-3 px-4 text-center">Status</th>
                      <th className="py-3 px-4 text-right">Action</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-slate-100 text-slate-700">
                    {ordersResponse.items.map((order) => {
                      const customerName =
                        customerMap.get(order.customer_id) || `Customer ${order.customer_id.slice(0, 8)}`;
                      const warehouseName =
                        warehouseMap.get(order.warehouse_id) || `Warehouse ${order.warehouse_id.slice(0, 8)}`;

                      const totalRequested = addDecimals(...order.lines.map((l) => l.requested_quantity));
                      const totalDispatched = addDecimals(...order.lines.map((l) => l.dispatched_quantity));
                      const distinctUnits = Array.from(new Set(order.lines.map((l) => l.unit))).join(', ');
                      const commoditySummary = Array.from(new Set(order.lines.map((l) => l.commodity))).join(', ');

                      return (
                        <tr
                          key={order.id}
                          className="hover:bg-slate-50/60 transition-colors cursor-pointer"
                          onClick={() => navigate(`/outward/orders/${order.id}`)}
                        >
                          <td className="py-3 px-4">
                            <span className="font-mono font-bold text-indigo-600 block">
                              {order.order_number}
                            </span>
                            {order.requested_dispatch_date && (
                              <span className="text-[10px] text-slate-400 block">
                                Due: {order.requested_dispatch_date}
                              </span>
                            )}
                          </td>

                          <td className="py-3 px-4 whitespace-nowrap">
                            <span className="font-medium text-slate-900 block">{order.order_date}</span>
                          </td>

                          <td className="py-3 px-4">
                            <span className="font-medium text-slate-900 block truncate max-w-[180px]">
                              {customerName}
                            </span>
                            <span className="text-[11px] text-slate-400 block truncate max-w-[180px]">
                              {warehouseName}
                            </span>
                          </td>

                          <td className="py-3 px-4">
                            <span className="font-medium text-slate-800 block">
                              {commoditySummary || `${order.lines.length} lines`}
                            </span>
                            <span className="text-[11px] text-slate-400 block">
                              {order.lines.length} line item{order.lines.length > 1 ? 's' : ''}
                            </span>
                          </td>

                          <td className="py-3 px-4 text-right font-mono font-bold text-slate-900">
                            {formatDecimal(totalRequested)} {distinctUnits}
                          </td>

                          <td className="py-3 px-4 text-right font-mono text-slate-600">
                            {formatDecimal(totalDispatched)} {distinctUnits}
                          </td>

                          <td className="py-3 px-4 text-center whitespace-nowrap">
                            <OutwardOrderStatusBadge status={order.status} />
                          </td>

                          <td className="py-3 px-4 text-right whitespace-nowrap" onClick={(e) => e.stopPropagation()}>
                            <Button
                              variant="outline"
                              size="sm"
                              onClick={() => navigate(`/outward/orders/${order.id}`)}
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

              {/* Server-Side Pagination */}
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
        </div>
      )}

      {/* ==================================================================== */}
      {/* TAB 2: DISPATCH SHIPMENTS DIRECTORY */}
      {/* ==================================================================== */}
      {activeTab === 'DISPATCHES' && (
        <div className="space-y-4">
          {dispatchesLoading ? (
            <div className="py-16 flex justify-center">
              <LoadingSpinner size="lg" message="Loading dispatches..." />
            </div>
          ) : dispatchesResponse?.items.length === 0 ? (
            <EmptyState
              title="No dispatches found"
              description="No dispatch shipments have been generated yet. Open a confirmed outward order to create a dispatch."
            />
          ) : (
            <div className="bg-white rounded-xl border border-slate-200/80 shadow-sm overflow-hidden">
              <div className="overflow-x-auto">
                <table className="w-full text-left border-collapse text-xs">
                  <thead>
                    <tr className="border-b border-slate-200 bg-slate-50/75 text-slate-500 font-semibold uppercase tracking-wider">
                      <th className="py-3 px-4">Dispatch #</th>
                      <th className="py-3 px-4">Carrier & Vehicle</th>
                      <th className="py-3 px-4">Customer & Facility</th>
                      <th className="py-3 px-4 text-right">Weighbridge Net</th>
                      <th className="py-3 px-4">Items / Produce</th>
                      <th className="py-3 px-4 text-center">Status</th>
                      <th className="py-3 px-4 text-right">Action</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-slate-100 text-slate-700">
                    {dispatchesResponse?.items.map((dispatch) => {
                      const customerName =
                        customerMap.get(dispatch.customer_id) || `Customer ${dispatch.customer_id.slice(0, 8)}`;
                      const warehouseName =
                        warehouseMap.get(dispatch.warehouse_id) || `Warehouse ${dispatch.warehouse_id.slice(0, 8)}`;
                      const totalQty = addDecimals(
                        ...dispatch.items.map((i) => i.dispatched_quantity || i.allocated_quantity)
                      );

                      return (
                        <tr
                          key={dispatch.id}
                          className="hover:bg-slate-50/60 transition-colors cursor-pointer"
                          onClick={() => navigate(`/outward/dispatches/${dispatch.id}`)}
                        >
                          <td className="py-3 px-4">
                            <span className="font-mono font-bold text-indigo-600 block">
                              {dispatch.dispatch_number}
                            </span>
                            <span className="text-[10px] text-slate-400 font-mono block">
                              Order ID: {dispatch.order_id.slice(0, 8)}
                            </span>
                          </td>

                          <td className="py-3 px-4">
                            <div className="flex items-center gap-1.5 font-semibold text-slate-900">
                              <Truck className="h-3.5 w-3.5 text-slate-400 shrink-0" />
                              <span className="font-mono">{dispatch.vehicle_number || 'No Vehicle'}</span>
                            </div>
                            <span className="text-[11px] text-slate-500 block truncate max-w-[150px]">
                              {dispatch.driver_name || 'No driver noted'}
                            </span>
                          </td>

                          <td className="py-3 px-4">
                            <span className="font-medium text-slate-900 block truncate max-w-[180px]">
                              {customerName}
                            </span>
                            <span className="text-[11px] text-slate-400 block truncate max-w-[180px]">
                              {warehouseName}
                            </span>
                          </td>

                          <td className="py-3 px-4 text-right font-mono font-bold text-slate-900 whitespace-nowrap">
                            {dispatch.net_weight ? `${formatDecimal(dispatch.net_weight)} KG` : 'Pending Scale'}
                          </td>

                          <td className="py-3 px-4">
                            <span className="font-semibold text-slate-900 block">
                              {formatDecimal(totalQty)} {dispatch.unit}
                            </span>
                            <span className="text-[11px] text-slate-400 block">
                              {dispatch.items.length} item{dispatch.items.length > 1 ? 's' : ''}
                            </span>
                          </td>

                          <td className="py-3 px-4 text-center whitespace-nowrap">
                            <DispatchStatusBadge status={dispatch.status} />
                          </td>

                          <td className="py-3 px-4 text-right whitespace-nowrap" onClick={(e) => e.stopPropagation()}>
                            <Button
                              variant="outline"
                              size="sm"
                              onClick={() => navigate(`/outward/dispatches/${dispatch.id}`)}
                            >
                              Manage
                            </Button>
                          </td>
                        </tr>
                      );
                    })}
                  </tbody>
                </table>
              </div>
            </div>
          )}
        </div>
      )}

      {/* ==================================================================== */}
      {/* TAB 3: GATE PASSES DIRECTORY */}
      {/* ==================================================================== */}
      {activeTab === 'GATE_PASSES' && (
        <div className="space-y-4">
          {gatePassesLoading ? (
            <div className="py-16 flex justify-center">
              <LoadingSpinner size="lg" message="Loading gate passes..." />
            </div>
          ) : gatePassesResponse?.items.length === 0 ? (
            <EmptyState
              title="No gate passes issued"
              description="Security gate passes are automatically generated when a warehouse manager authorizes a dispatch."
            />
          ) : (
            <div className="bg-white rounded-xl border border-slate-200/80 shadow-sm overflow-hidden">
              <div className="overflow-x-auto">
                <table className="w-full text-left border-collapse text-xs">
                  <thead>
                    <tr className="border-b border-slate-200 bg-slate-50/75 text-slate-500 font-semibold uppercase tracking-wider">
                      <th className="py-3 px-4">Gate Pass #</th>
                      <th className="py-3 px-4">Issued At</th>
                      <th className="py-3 px-4">Vehicle & Driver</th>
                      <th className="py-3 px-4">Facility</th>
                      <th className="py-3 px-4 text-right">Loaded Qty</th>
                      <th className="py-3 px-4 text-center">Status</th>
                      <th className="py-3 px-4 text-right">Action</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-slate-100 text-slate-700">
                    {gatePassesResponse?.items.map((gatePass) => (
                      <tr
                        key={gatePass.id}
                        className="hover:bg-slate-50/60 transition-colors cursor-pointer"
                        onClick={() => navigate(`/outward/gate-passes/${gatePass.id}`)}
                      >
                        <td className="py-3 px-4">
                          <span className="font-mono font-bold text-indigo-600 block">
                            {gatePass.gate_pass_number}
                          </span>
                          <span className="text-[10px] text-slate-400 font-mono block">
                            Dispatch: {gatePass.dispatch_number || gatePass.dispatch_id.slice(0, 8)}
                          </span>
                        </td>

                        <td className="py-3 px-4 whitespace-nowrap">
                          <span className="font-medium text-slate-900 block">
                            {new Date(gatePass.issued_at).toLocaleDateString()}
                          </span>
                          <span className="text-[10px] text-slate-400 block">
                            {new Date(gatePass.issued_at).toLocaleTimeString()}
                          </span>
                        </td>

                        <td className="py-3 px-4">
                          <div className="flex items-center gap-1.5 font-semibold text-slate-900">
                            <Truck className="h-3.5 w-3.5 text-slate-400 shrink-0" />
                            <span className="font-mono">{gatePass.vehicle_number}</span>
                          </div>
                          <span className="text-[11px] text-slate-500 block truncate max-w-[150px]">
                            {gatePass.driver_name}
                          </span>
                        </td>

                        <td className="py-3 px-4">
                          <span className="font-medium text-slate-900 block">
                            {gatePass.warehouse_name || `Warehouse ${gatePass.warehouse_id.slice(0, 8)}`}
                          </span>
                        </td>

                        <td className="py-3 px-4 text-right font-mono font-bold text-slate-900 whitespace-nowrap">
                          {formatDecimal(gatePass.total_quantity)} {gatePass.unit}
                        </td>

                        <td className="py-3 px-4 text-center whitespace-nowrap">
                          <GatePassStatusBadge status={gatePass.status} />
                        </td>

                        <td className="py-3 px-4 text-right whitespace-nowrap" onClick={(e) => e.stopPropagation()}>
                          <Button
                            variant="outline"
                            size="sm"
                            onClick={() => navigate(`/outward/gate-passes/${gatePass.id}`)}
                          >
                            View Slip
                          </Button>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </div>
          )}
        </div>
      )}

      {/* Outward Order Form Modal */}
      {isCreateModalOpen && (
        <OutwardOrderFormModal
          isOpen={isCreateModalOpen}
          onClose={() => setIsCreateModalOpen(false)}
          onSuccess={() => {
            setIsCreateModalOpen(false);
            refetchOrders();
          }}
        />
      )}
    </div>
  );
};
