import React, { useState } from 'react';
import { useParams, useNavigate, Link } from 'react-router-dom';
import {
  ArrowLeft,
  FileText,
  Warehouse as WarehouseIcon,
  User,
  CheckCircle2,
  XCircle,
  Truck,
  Plus,
  AlertTriangle,
} from 'lucide-react';
import { useAuth } from '../../context/AuthContext';
import {
  useOutwardOrder,
  useConfirmOutwardOrder,
  useCancelOutwardOrder,
  useOutwardDispatches,
} from '../../hooks/useOutward';
import { useCustomer } from '../../hooks/useCustomers';
import { useWarehouse } from '../../hooks/useWarehouses';
import { PageHeader } from '../../components/common/PageHeader';
import { Button } from '../../components/common/Button';
import { LoadingSpinner } from '../../components/common/LoadingSpinner';
import { ErrorAlert } from '../../components/common/ErrorAlert';
import { ConfirmDialog } from '../../components/common/ConfirmDialog';
import { OutwardOrderStatusBadge } from '../../components/outward/OutwardOrderStatusBadge';
import { DispatchStatusBadge } from '../../components/outward/DispatchStatusBadge';
import { CreateDispatchModal } from '../../components/outward/CreateDispatchModal';
import { formatDecimal, addDecimals } from '../../utils/decimal';

export const OutwardOrderDetailPage: React.FC = () => {
  const { orderId } = useParams<{ orderId: string }>();
  const navigate = useNavigate();
  const { role } = useAuth();

  const isManager = role === 'OWNER' || role === 'WAREHOUSE_MANAGER';
  const canDispatch = isManager || role === 'STAFF';

  // Modal & Dialog States
  const [isConfirmOpen, setIsConfirmOpen] = useState(false);
  const [isCancelOpen, setIsCancelOpen] = useState(false);
  const [isCreateDispatchOpen, setIsCreateDispatchOpen] = useState(false);
  const [actionError, setActionError] = useState<string | null>(null);

  const { data: order, isLoading, isError, error, refetch } = useOutwardOrder(orderId || '');
  const { data: customer } = useCustomer(order?.customer_id || '');
  const { data: warehouse } = useWarehouse(order?.warehouse_id || '');

  // Query dispatches fulfilling this order
  const { data: linkedDispatchesResponse, refetch: refetchDispatches } = useOutwardDispatches({
    order_id: orderId,
  });

  // Mutations
  const confirmOrderMutation = useConfirmOutwardOrder();
  const cancelOrderMutation = useCancelOutwardOrder();

  if (isLoading) {
    return (
      <div className="py-16 flex justify-center">
        <LoadingSpinner size="lg" message="Loading outward order..." />
      </div>
    );
  }

  if (isError || !order) {
    return (
      <div className="space-y-4">
        <Button variant="outline" size="sm" onClick={() => navigate('/outward')}>
          <ArrowLeft className="h-4 w-4 mr-2" />
          Back to Outward Orders
        </Button>
        <ErrorAlert
          title="Outward Order Not Found"
          message={error instanceof Error ? error.message : 'The requested outward order could not be loaded.'}
        />
      </div>
    );
  }

  const isDraft = order.status === 'DRAFT';
  const isConfirmed = order.status === 'CONFIRMED';
  const isPartiallyDispatched = order.status === 'PARTIALLY_DISPATCHED';
  const isCompleted = order.status === 'COMPLETED';
  const isCancelled = order.status === 'CANCELLED';

  const canConfirmOrder = isManager && isDraft;
  const canCancelOrderAction = isManager && (isDraft || isConfirmed);
  const canCreateDispatchAction = canDispatch && (isConfirmed || isPartiallyDispatched);

  const handleConfirmOrder = async () => {
    setActionError(null);
    try {
      await confirmOrderMutation.mutateAsync(order.id);
      setIsConfirmOpen(false);
      refetch();
    } catch (err: unknown) {
      const errorMsg =
        (err as { response?: { data?: { detail?: string } } })?.response?.data?.detail ||
        (err instanceof Error ? err.message : 'Failed to confirm outward order');
      setActionError(errorMsg);
      setIsConfirmOpen(false);
    }
  };

  const handleCancelOrder = async () => {
    setActionError(null);
    try {
      await cancelOrderMutation.mutateAsync(order.id);
      setIsCancelOpen(false);
      refetch();
    } catch (err: unknown) {
      const errorMsg =
        (err as { response?: { data?: { detail?: string } } })?.response?.data?.detail ||
        (err instanceof Error ? err.message : 'Failed to cancel outward order');
      setActionError(errorMsg);
      setIsCancelOpen(false);
    }
  };

  const totalRequested = addDecimals(...order.lines.map((l) => l.requested_quantity));
  const totalAllocated = addDecimals(...order.lines.map((l) => l.allocated_quantity));
  const totalDispatched = addDecimals(...order.lines.map((l) => l.dispatched_quantity));

  return (
    <div className="space-y-6">
      {/* Top Breadcrumbs & Back Navigation */}
      <div className="flex items-center justify-between">
        <Button variant="outline" size="sm" onClick={() => navigate('/outward')}>
          <ArrowLeft className="h-4 w-4 mr-2" />
          Back to Outward Fulfillment
        </Button>
        <div className="flex items-center text-xs text-slate-500 gap-1.5">
          <Link to="/outward" className="hover:text-indigo-600 transition-colors">
            Outward Fulfillment
          </Link>
          <span>/</span>
          <span className="font-mono text-slate-900 font-semibold">{order.order_number}</span>
        </div>
      </div>

      {/* Action Error Banner */}
      {actionError && (
        <ErrorAlert
          title="Operation Failed"
          message={actionError}
          onRetry={() => setActionError(null)}
        />
      )}

      {/* Page Header */}
      <PageHeader
        title={order.order_number}
        subtitle={`Customer Produce Withdrawal Request — Order Date: ${order.order_date}`}
        badge={<OutwardOrderStatusBadge status={order.status} />}
        actionSlot={
          <div className="flex flex-wrap items-center gap-2">
            {canConfirmOrder && (
              <Button size="sm" onClick={() => setIsConfirmOpen(true)}>
                <CheckCircle2 className="h-3.5 w-3.5 mr-1.5" />
                Confirm Order
              </Button>
            )}

            {canCreateDispatchAction && (
              <Button size="sm" onClick={() => setIsCreateDispatchOpen(true)}>
                <Truck className="h-3.5 w-3.5 mr-1.5" />
                Create Dispatch
              </Button>
            )}

            {canCancelOrderAction && (
              <Button
                variant="outline"
                size="sm"
                onClick={() => setIsCancelOpen(true)}
                className="text-rose-600 border-rose-200 hover:bg-rose-50"
              >
                <XCircle className="h-3.5 w-3.5 mr-1.5" />
                Cancel Order
              </Button>
            )}
          </div>
        }
      />

      {/* Operational Invariant Notice */}
      {isDraft && (
        <div className="p-4 bg-amber-50/80 border border-amber-200/90 rounded-xl flex items-start gap-3 text-xs text-amber-900 shadow-sm">
          <AlertTriangle className="h-5 w-5 text-amber-600 shrink-0 mt-0.5" />
          <div className="space-y-1">
            <span className="font-semibold text-amber-950 block text-sm">
              Draft Status — Awaiting Manager Confirmation
            </span>
            <p className="leading-relaxed">
              This outward order is currently in draft. In strict compliance with ColdChain360 stock invariants,{' '}
              <strong>zero physical inventory is deducted</strong>. Confirm this order to lock requested demand and enable warehouse dispatch fulfillment.
            </p>
          </div>
        </div>
      )}

      {isConfirmed && (
        <div className="p-4 bg-indigo-50/80 border border-indigo-200/90 rounded-xl flex items-start gap-3 text-xs text-indigo-900 shadow-sm">
          <CheckCircle2 className="h-5 w-5 text-indigo-600 shrink-0 mt-0.5" />
          <div className="space-y-1">
            <span className="font-semibold text-indigo-950 block text-sm">
              Confirmed Order — Ready for Dispatch Soft-Allocation
            </span>
            <p className="leading-relaxed">
              This order was confirmed on{' '}
              <strong>{order.confirmed_at ? new Date(order.confirmed_at).toLocaleString() : 'N/A'}</strong>. You can now generate pick allocations via Automatic FIFO or Manual Batch Selection. Physical inventory will be deducted only upon final dispatch authorization.
            </p>
          </div>
        </div>
      )}

      {isPartiallyDispatched && (
        <div className="p-4 bg-sky-50 border border-sky-200 rounded-xl flex items-start gap-3 text-xs text-sky-900 shadow-sm">
          <Truck className="h-5 w-5 text-sky-600 shrink-0 mt-0.5" />
          <div className="space-y-1">
            <span className="font-semibold text-sky-950 block text-sm">
              Partially Dispatched Order
            </span>
            <p className="leading-relaxed">
              A portion of this order has been dispatched. Create additional dispatches below to fulfill remaining produce lines.
            </p>
          </div>
        </div>
      )}

      {isCompleted && (
        <div className="p-4 bg-emerald-50 border border-emerald-200 rounded-xl flex items-start gap-3 text-xs text-emerald-900 shadow-sm">
          <CheckCircle2 className="h-5 w-5 text-emerald-600 shrink-0 mt-0.5" />
          <div className="space-y-1">
            <span className="font-semibold text-emerald-950 block text-sm">
              Order Completed & Fully Dispatched
            </span>
            <p className="leading-relaxed">
              All produce demand for this order has been successfully picked, authorized, and dispatched.
            </p>
          </div>
        </div>
      )}

      {isCancelled && (
        <div className="p-4 bg-slate-50 border border-slate-200 rounded-xl flex items-start gap-3 text-xs text-slate-700 shadow-sm">
          <XCircle className="h-5 w-5 text-slate-400 shrink-0 mt-0.5" />
          <div className="space-y-1">
            <span className="font-semibold text-slate-900 block text-sm">
              Cancelled Outward Order
            </span>
            <p className="leading-relaxed">
              This withdrawal request was cancelled. No physical inventory was altered.
            </p>
          </div>
        </div>
      )}

      {/* 2-Column Overview Cards */}
      <div className="grid grid-cols-1 md:grid-cols-2 gap-6">
        {/* Customer Details */}
        <div className="bg-white p-5 rounded-xl border border-slate-200/80 shadow-sm space-y-3 text-xs">
          <div className="flex items-center gap-2 pb-2.5 border-b border-slate-100">
            <User className="h-4 w-4 text-indigo-600" />
            <h3 className="font-semibold text-slate-900 text-sm">Requesting Customer</h3>
          </div>
          <div>
            <span className="text-slate-500 block">Customer Name</span>
            <span className="font-bold text-slate-900 text-sm">
              {customer?.name || `Customer ID: ${order.customer_id}`}
            </span>
            {customer?.code && (
              <span className="text-[11px] text-slate-400 font-mono block">Code: {customer.code}</span>
            )}
          </div>
          {customer?.phone && (
            <div>
              <span className="text-slate-500 block">Contact Phone</span>
              <span className="font-mono text-slate-700">{customer.phone}</span>
            </div>
          )}
          {customer?.address && (
            <div>
              <span className="text-slate-500 block">Address</span>
              <span className="text-slate-700">{customer.address}</span>
            </div>
          )}
        </div>

        {/* Facility & Logistics Schedule */}
        <div className="bg-white p-5 rounded-xl border border-slate-200/80 shadow-sm space-y-3 text-xs">
          <div className="flex items-center gap-2 pb-2.5 border-b border-slate-100">
            <WarehouseIcon className="h-4 w-4 text-indigo-600" />
            <h3 className="font-semibold text-slate-900 text-sm">Fulfillment Warehouse & Schedule</h3>
          </div>
          <div>
            <span className="text-slate-500 block">Warehouse Facility</span>
            <span className="font-bold text-slate-900 text-sm">
              {warehouse?.name || `Warehouse ID: ${order.warehouse_id}`}
            </span>
            {warehouse?.code && (
              <span className="text-[11px] text-slate-400 font-mono block">Code: {warehouse.code}</span>
            )}
          </div>
          <div className="grid grid-cols-2 gap-3">
            <div>
              <span className="text-slate-500 block">Order Date</span>
              <span className="font-medium text-slate-900">{order.order_date}</span>
            </div>
            <div>
              <span className="text-slate-500 block">Requested Dispatch Date</span>
              <span className="font-medium text-slate-900">
                {order.requested_dispatch_date || <span className="text-slate-400 italic">Not set</span>}
              </span>
            </div>
          </div>
          {order.notes && (
            <div>
              <span className="text-slate-500 block">Instructions / Notes</span>
              <span className="text-slate-700 italic block mt-0.5">{order.notes}</span>
            </div>
          )}
        </div>
      </div>

      {/* Produce Lines Table */}
      <div className="bg-white rounded-xl border border-slate-200/80 shadow-sm overflow-hidden">
        <div className="p-4 bg-slate-50/75 border-b border-slate-200 flex flex-wrap items-center justify-between gap-3">
          <div className="flex items-center gap-2">
            <FileText className="h-4 w-4 text-indigo-600" />
            <h3 className="font-semibold text-slate-900 text-sm">Requested Produce Lines</h3>
            <span className="px-2 py-0.5 bg-slate-200 text-slate-700 rounded-full text-[11px] font-medium">
              {order.lines.length} {order.lines.length === 1 ? 'Line' : 'Lines'}
            </span>
          </div>

          <div className="flex items-center gap-4 text-xs font-mono">
            <span className="text-slate-500">
              Requested: <strong className="text-slate-900">{formatDecimal(totalRequested)}</strong>
            </span>
            <span className="text-slate-400">|</span>
            <span className="text-slate-500">
              Dispatched: <strong className="text-emerald-700">{formatDecimal(totalDispatched)}</strong>
            </span>
            <span className="text-slate-400">|</span>
            <span className="text-slate-500">
              Allocated: <strong className="text-indigo-700">{formatDecimal(totalAllocated)}</strong>
            </span>
          </div>
        </div>

        <div className="overflow-x-auto">
          <table className="w-full text-left border-collapse text-xs">
            <thead>
              <tr className="border-b border-slate-200 bg-slate-50/50 text-slate-500 font-semibold uppercase tracking-wider">
                <th className="py-3 px-4 w-12 text-center">#</th>
                <th className="py-3 px-4">Commodity</th>
                <th className="py-3 px-4">Variety</th>
                <th className="py-3 px-4">Grade</th>
                <th className="py-3 px-4 text-right">Requested</th>
                <th className="py-3 px-4 text-right">Allocated</th>
                <th className="py-3 px-4 text-right">Dispatched</th>
                <th className="py-3 px-4 text-right">Remaining Demand</th>
                <th className="py-3 px-4">Unit</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100 text-slate-700">
              {order.lines.map((line, idx) => {
                const remaining = Math.max(
                  0,
                  Number(line.requested_quantity) - Number(line.dispatched_quantity) - Number(line.allocated_quantity)
                );

                return (
                  <tr key={line.id} className="hover:bg-slate-50/60 transition-colors">
                    <td className="py-3 px-4 text-center font-mono text-slate-400 font-medium">
                      {idx + 1}
                    </td>
                    <td className="py-3 px-4 font-semibold text-slate-900">{line.commodity}</td>
                    <td className="py-3 px-4">{line.variety}</td>
                    <td className="py-3 px-4">
                      <span className="inline-flex items-center px-2 py-0.5 rounded bg-slate-100 text-slate-700 font-medium">
                        {line.grade || 'Standard'}
                      </span>
                    </td>
                    <td className="py-3 px-4 text-right font-mono font-bold text-slate-900">
                      {formatDecimal(line.requested_quantity)}
                    </td>
                    <td className="py-3 px-4 text-right font-mono text-indigo-700">
                      {formatDecimal(line.allocated_quantity)}
                    </td>
                    <td className="py-3 px-4 text-right font-mono text-emerald-700 font-semibold">
                      {formatDecimal(line.dispatched_quantity)}
                    </td>
                    <td className="py-3 px-4 text-right font-mono text-slate-700 font-bold">
                      {formatDecimal(remaining)}
                    </td>
                    <td className="py-3 px-4 font-medium text-slate-600">{line.unit}</td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      </div>

      {/* Dispatches Fulfilling This Order */}
      <div className="bg-white rounded-xl border border-slate-200/80 shadow-sm overflow-hidden">
        <div className="p-4 bg-slate-50/75 border-b border-slate-200 flex items-center justify-between">
          <div className="flex items-center gap-2">
            <Truck className="h-4 w-4 text-indigo-600" />
            <h3 className="font-semibold text-slate-900 text-sm">Dispatches Fulfilling This Order</h3>
          </div>
          {canCreateDispatchAction && (
            <Button size="sm" variant="outline" onClick={() => setIsCreateDispatchOpen(true)}>
              <Plus className="h-3.5 w-3.5 mr-1" />
              New Dispatch
            </Button>
          )}
        </div>

        {linkedDispatchesResponse?.items.length === 0 ? (
          <div className="p-8 text-center text-xs text-slate-500">
            No dispatches created yet for this order. Click "Create Dispatch" to plan picking allocations.
          </div>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-left border-collapse text-xs">
              <thead>
                <tr className="border-b border-slate-200 bg-slate-50/50 text-slate-500 font-semibold uppercase tracking-wider">
                  <th className="py-3 px-4">Dispatch #</th>
                  <th className="py-3 px-4">Carrier / Vehicle</th>
                  <th className="py-3 px-4 text-right">Items / Quantity</th>
                  <th className="py-3 px-4 text-center">Status</th>
                  <th className="py-3 px-4 text-right">Action</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100 text-slate-700">
                {linkedDispatchesResponse?.items.map((dispatch) => {
                  const totalDispatchQty = addDecimals(
                    ...dispatch.items.map((i) => i.dispatched_quantity || i.allocated_quantity)
                  );
                  return (
                    <tr
                      key={dispatch.id}
                      className="hover:bg-slate-50/60 transition-colors cursor-pointer"
                      onClick={() => navigate(`/outward/dispatches/${dispatch.id}`)}
                    >
                      <td className="py-3 px-4 font-mono font-bold text-indigo-600">
                        {dispatch.dispatch_number}
                      </td>
                      <td className="py-3 px-4">
                        <span className="font-mono font-semibold text-slate-900 block">
                          {dispatch.vehicle_number || 'Pending Vehicle'}
                        </span>
                        <span className="text-[11px] text-slate-400 block">{dispatch.driver_name || 'No driver'}</span>
                      </td>
                      <td className="py-3 px-4 text-right font-mono font-bold text-slate-900">
                        {formatDecimal(totalDispatchQty)} {dispatch.unit}
                      </td>
                      <td className="py-3 px-4 text-center">
                        <DispatchStatusBadge status={dispatch.status} />
                      </td>
                      <td className="py-3 px-4 text-right" onClick={(e) => e.stopPropagation()}>
                        <Button
                          variant="outline"
                          size="sm"
                          onClick={() => navigate(`/outward/dispatches/${dispatch.id}`)}
                        >
                          Manage Dispatch
                        </Button>
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        )}
      </div>

      {/* Create Dispatch Modal */}
      {isCreateDispatchOpen && (
        <CreateDispatchModal
          isOpen={isCreateDispatchOpen}
          onClose={() => setIsCreateDispatchOpen(false)}
          order={order}
          onSuccess={() => {
            setIsCreateDispatchOpen(false);
            refetch();
            refetchDispatches();
          }}
        />
      )}

      {/* Confirm Order Dialog */}
      <ConfirmDialog
        isOpen={isConfirmOpen}
        onClose={() => setIsConfirmOpen(false)}
        onConfirm={handleConfirmOrder}
        title={`Confirm Outward Order ${order.order_number}`}
        message="Are you sure you want to confirm this outward order? Confirming locks the requested quantities and allows warehouse dispatches to be created."
        confirmLabel="Confirm Order"
        variant="primary"
        isLoading={confirmOrderMutation.isPending}
      />

      {/* Cancel Order Dialog */}
      <ConfirmDialog
        isOpen={isCancelOpen}
        onClose={() => setIsCancelOpen(false)}
        onConfirm={handleCancelOrder}
        title={`Cancel Outward Order ${order.order_number}`}
        message="Are you sure you want to cancel this outward order? This action is prohibited if any active dispatches exist."
        confirmLabel="Cancel Order"
        variant="danger"
        isLoading={cancelOrderMutation.isPending}
      />
    </div>
  );
};
