import React, { useState } from 'react';
import { useParams, useNavigate, Link } from 'react-router-dom';
import {
  ArrowLeft,
  Truck,
  Warehouse as WarehouseIcon,
  Scale,
  ShieldCheck,
  FileText,
  Printer,
  CheckCircle2,
  XCircle,
  RotateCcw,
  AlertTriangle,
  Layers,
  Clock,
} from 'lucide-react';
import { useAuth } from '../../context/AuthContext';
import {
  useOutwardDispatch,
  useAuthorizeDispatch,
  useCancelDispatch,
  useDispatchPickSheet,
} from '../../hooks/useOutward';
import { useCustomer } from '../../hooks/useCustomers';
import { useWarehouse } from '../../hooks/useWarehouses';
import { PageHeader } from '../../components/common/PageHeader';
import { Button } from '../../components/common/Button';
import { LoadingSpinner } from '../../components/common/LoadingSpinner';
import { ErrorAlert } from '../../components/common/ErrorAlert';
import { ConfirmDialog } from '../../components/common/ConfirmDialog';
import { DispatchStatusBadge } from '../../components/outward/DispatchStatusBadge';
import { ConfirmPickModal } from '../../components/outward/ConfirmPickModal';
import { DispatchLogisticsModal } from '../../components/outward/DispatchLogisticsModal';
import { DispatchAuthorizationDialog } from '../../components/outward/DispatchAuthorizationDialog';
import { ReturnToStockModal } from '../../components/outward/ReturnToStockModal';
import { WeighbridgeCard } from '../../components/inward/WeighbridgeCard';
import { formatDecimal, addDecimals } from '../../utils/decimal';

export const OutwardDispatchDetailPage: React.FC = () => {
  const { dispatchId } = useParams<{ dispatchId: string }>();
  const navigate = useNavigate();
  const { role } = useAuth();

  const isManager = role === 'OWNER' || role === 'WAREHOUSE_MANAGER';
  const canOperate = isManager || role === 'STAFF';

  // Dialog States
  const [isConfirmPickOpen, setIsConfirmPickOpen] = useState(false);
  const [isLogisticsOpen, setIsLogisticsOpen] = useState(false);
  const [isAuthorizeOpen, setIsAuthorizeOpen] = useState(false);
  const [isReturnOpen, setIsReturnOpen] = useState(false);
  const [isCancelOpen, setIsCancelOpen] = useState(false);
  const [actionError, setActionError] = useState<string | null>(null);

  const { data: dispatch, isLoading, isError, error, refetch } = useOutwardDispatch(dispatchId || '');
  const { data: customer } = useCustomer(dispatch?.customer_id || '');
  const { data: warehouse } = useWarehouse(dispatch?.warehouse_id || '');

  // Pick sheet query (triggered on user click)
  const [fetchPickSheet, setFetchPickSheet] = useState(false);
  const { refetch: getPickSheet } = useDispatchPickSheet(dispatchId || '', fetchPickSheet);

  // Mutations
  const authorizeMutation = useAuthorizeDispatch();
  const cancelMutation = useCancelDispatch();

  if (isLoading) {
    return (
      <div className="py-16 flex justify-center">
        <LoadingSpinner size="lg" message="Loading dispatch shipment..." />
      </div>
    );
  }

  if (isError || !dispatch) {
    return (
      <div className="space-y-4">
        <Button variant="outline" size="sm" onClick={() => navigate('/outward')}>
          <ArrowLeft className="h-4 w-4 mr-2" />
          Back to Outward Dispatches
        </Button>
        <ErrorAlert
          title="Dispatch Not Found"
          message={error instanceof Error ? error.message : 'The requested dispatch could not be loaded.'}
        />
      </div>
    );
  }

  const isDraft = dispatch.status === 'DRAFT';
  const isPicking = dispatch.status === 'PICKING';
  const isPicked = dispatch.status === 'PICKED';
  const isDispatched = dispatch.status === 'DISPATCHED';
  const isPartiallyReturned = dispatch.status === 'PARTIALLY_RETURNED';
  const isCancelled = dispatch.status === 'CANCELLED';

  const canPrintPickSheet = canOperate && (isDraft || isPicking);
  const canConfirmPickAction = canOperate && (isDraft || isPicking);
  const canUpdateLogisticsAction = canOperate && (isDraft || isPicking || isPicked);
  const canAuthorizeAction = isManager && isPicked;
  const canCancelAction = isManager && (isDraft || isPicking || isPicked);
  const canReturnAction = isManager && (isDispatched || isPartiallyReturned);

  const handlePrintPickSheet = async () => {
    setFetchPickSheet(true);
    await getPickSheet();
    refetch();
    window.print();
  };

  const handleAuthorizeConfirm = async () => {
    setActionError(null);
    try {
      await authorizeMutation.mutateAsync(dispatch.id);
      setIsAuthorizeOpen(false);
      refetch();
    } catch (err: unknown) {
      const errorMsg =
        (err as { response?: { data?: { detail?: string } } })?.response?.data?.detail ||
        (err instanceof Error ? err.message : 'Failed to authorize dispatch');
      setActionError(errorMsg);
      setIsAuthorizeOpen(false);
    }
  };

  const handleCancelConfirm = async () => {
    setActionError(null);
    try {
      await cancelMutation.mutateAsync(dispatch.id);
      setIsCancelOpen(false);
      refetch();
    } catch (err: unknown) {
      const errorMsg =
        (err as { response?: { data?: { detail?: string } } })?.response?.data?.detail ||
        (err instanceof Error ? err.message : 'Failed to cancel dispatch');
      setActionError(errorMsg);
      setIsCancelOpen(false);
    }
  };

  const totalAllocated = addDecimals(...dispatch.items.map((i) => i.allocated_quantity));
  const totalPicked = addDecimals(...dispatch.items.map((i) => i.picked_quantity));
  const totalDispatched = addDecimals(...dispatch.items.map((i) => i.dispatched_quantity));

  return (
    <div className="space-y-6">
      {/* Top Breadcrumbs & Back Navigation */}
      <div className="flex items-center justify-between">
        <Button variant="outline" size="sm" onClick={() => navigate('/outward')}>
          <ArrowLeft className="h-4 w-4 mr-2" />
          Back to Outward Dispatches
        </Button>
        <div className="flex items-center text-xs text-slate-500 gap-1.5">
          <Link to="/outward" className="hover:text-indigo-600 transition-colors">
            Outward Fulfillment
          </Link>
          <span>/</span>
          <span className="font-mono text-slate-900 font-semibold">{dispatch.dispatch_number}</span>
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
        title={dispatch.dispatch_number}
        subtitle={`Warehouse Outward Shipment for Vehicle ${dispatch.vehicle_number || 'Pending Assignment'}`}
        badge={<DispatchStatusBadge status={dispatch.status} />}
        actionSlot={
          <div className="flex flex-wrap items-center gap-2">
            {/* Pick Sheet Print */}
            {canPrintPickSheet && (
              <Button variant="outline" size="sm" onClick={handlePrintPickSheet}>
                <Printer className="h-3.5 w-3.5 mr-1.5" />
                Print Pick Sheet
              </Button>
            )}

            {/* Confirm Pick */}
            {canConfirmPickAction && (
              <Button variant="outline" size="sm" onClick={() => setIsConfirmPickOpen(true)}>
                <CheckCircle2 className="h-3.5 w-3.5 mr-1.5" />
                Confirm Pick
              </Button>
            )}

            {/* Logistics & Weighbridge */}
            {canUpdateLogisticsAction && (
              <Button variant="outline" size="sm" onClick={() => setIsLogisticsOpen(true)}>
                <Scale className="h-3.5 w-3.5 mr-1.5" />
                Update Logistics
              </Button>
            )}

            {/* Manager Authorization */}
            {canAuthorizeAction && (
              <Button size="sm" onClick={() => setIsAuthorizeOpen(true)}>
                <ShieldCheck className="h-3.5 w-3.5 mr-1.5" />
                Authorize & Issue Gate Pass
              </Button>
            )}

            {/* Return to Stock */}
            {canReturnAction && (
              <Button
                variant="outline"
                size="sm"
                onClick={() => setIsReturnOpen(true)}
                className="text-amber-700 border-amber-300 hover:bg-amber-50"
              >
                <RotateCcw className="h-3.5 w-3.5 mr-1.5" />
                Return to Stock
              </Button>
            )}

            {/* View Gate Pass */}
            {dispatch.gate_pass_id && (
              <Button
                variant="outline"
                size="sm"
                onClick={() => navigate(`/outward/gate-passes/${dispatch.gate_pass_id}`)}
              >
                <FileText className="h-3.5 w-3.5 mr-1.5" />
                View Gate Pass
              </Button>
            )}

            {/* Cancel Dispatch */}
            {canCancelAction && (
              <Button
                variant="outline"
                size="sm"
                onClick={() => setIsCancelOpen(true)}
                className="text-rose-600 border-rose-200 hover:bg-rose-50"
              >
                <XCircle className="h-3.5 w-3.5 mr-1.5" />
                Cancel Dispatch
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
              Draft Dispatch — Stock Soft-Allocated
            </span>
            <p className="leading-relaxed">
              Batches have been soft-reserved (Available-to-Pick reduced).{' '}
              <strong>Zero physical inventory is deducted from storage slots</strong> until manager authorization. Print the pick sheet to transition status to PICKING.
            </p>
          </div>
        </div>
      )}

      {isPicking && (
        <div className="p-4 bg-sky-50 border border-sky-200 rounded-xl flex items-start gap-3 text-xs text-sky-900 shadow-sm">
          <Clock className="h-5 w-5 text-sky-600 shrink-0 mt-0.5" />
          <div className="space-y-1">
            <span className="font-semibold text-sky-950 block text-sm">
              Picking in Progress
            </span>
            <p className="leading-relaxed">
              Warehouse floor staff is pulling produce items from cold storage slots. Confirm verified pick tallies to stage the shipment at the dock.
            </p>
          </div>
        </div>
      )}

      {isPicked && (
        <div className="p-4 bg-indigo-50 border border-indigo-200 rounded-xl flex items-start gap-3 text-xs text-indigo-900 shadow-sm">
          <CheckCircle2 className="h-5 w-5 text-indigo-600 shrink-0 mt-0.5" />
          <div className="space-y-1">
            <span className="font-semibold text-indigo-950 block text-sm">
              Picked & Staged at Loading Dock — Awaiting Authorization
            </span>
            <p className="leading-relaxed">
              Physical pick tallies are verified and staged. Authorize this dispatch to atomically deduct physical inventory from the warehouse ledger and generate the perimeter Gate Pass.
            </p>
          </div>
        </div>
      )}

      {isDispatched && (
        <div className="p-4 bg-emerald-50 border border-emerald-200 rounded-xl flex items-start gap-3 text-xs text-emerald-900 shadow-sm">
          <ShieldCheck className="h-5 w-5 text-emerald-600 shrink-0 mt-0.5" />
          <div className="space-y-1">
            <span className="font-semibold text-emerald-950 block text-sm">
              Authorized & Dispatched to Carrier
            </span>
            <p className="leading-relaxed">
              Physical stock was deducted from warehouse inventory batches on{' '}
              <strong>{dispatch.dispatched_at ? new Date(dispatch.dispatched_at).toLocaleString() : 'N/A'}</strong>. Security Gate Pass{' '}
              <strong>{dispatch.gate_pass_number || 'Issued'}</strong> is active for vehicle exit.
            </p>
          </div>
        </div>
      )}

      {isCancelled && (
        <div className="p-4 bg-slate-50 border border-slate-200 rounded-xl flex items-start gap-3 text-xs text-slate-700 shadow-sm">
          <XCircle className="h-5 w-5 text-slate-400 shrink-0 mt-0.5" />
          <div className="space-y-1">
            <span className="font-semibold text-slate-900 block text-sm">
              Cancelled Dispatch Shipment
            </span>
            <p className="leading-relaxed">
              This dispatch was cancelled. All soft stock reservations were released under database row locks.
            </p>
          </div>
        </div>
      )}

      {/* 3-Column Overview Cards */}
      <div className="grid grid-cols-1 md:grid-cols-3 gap-6">
        {/* Card 1: Carrier & Vehicle Logistics */}
        <div className="bg-white p-5 rounded-xl border border-slate-200/80 shadow-sm space-y-3 text-xs">
          <div className="flex items-center gap-2 pb-2.5 border-b border-slate-100">
            <Truck className="h-4 w-4 text-indigo-600" />
            <h3 className="font-semibold text-slate-900 text-sm">Carrier & Transport Logistics</h3>
          </div>
          <div>
            <span className="text-slate-500 block">Vehicle Registration #</span>
            <span className="font-mono font-bold text-slate-900 text-sm">
              {dispatch.vehicle_number || <span className="text-slate-400 italic">Pending Assignment</span>}
            </span>
          </div>
          <div>
            <span className="text-slate-500 block">Driver Name & Phone</span>
            <span className="font-medium text-slate-900 block">
              {dispatch.driver_name || <span className="text-slate-400 italic">Not set</span>}
            </span>
            {dispatch.driver_phone && (
              <span className="text-[11px] text-slate-500 font-mono block">{dispatch.driver_phone}</span>
            )}
          </div>
          <div>
            <span className="text-slate-500 block">Transport Carrier</span>
            <span className="text-slate-700">
              {dispatch.transporter_name || <span className="text-slate-400 italic">Self / Customer Transport</span>}
            </span>
          </div>
          {dispatch.remarks && (
            <div>
              <span className="text-slate-500 block">Dispatch Notes</span>
              <span className="text-slate-700 italic block mt-0.5">{dispatch.remarks}</span>
            </div>
          )}
        </div>

        {/* Card 2: Delivering Customer & Facility */}
        <div className="bg-white p-5 rounded-xl border border-slate-200/80 shadow-sm space-y-3 text-xs">
          <div className="flex items-center gap-2 pb-2.5 border-b border-slate-100">
            <WarehouseIcon className="h-4 w-4 text-indigo-600" />
            <h3 className="font-semibold text-slate-900 text-sm">Customer & Facility</h3>
          </div>
          <div>
            <span className="text-slate-500 block">Delivering Customer</span>
            <span className="font-bold text-slate-900 text-sm">
              {customer?.name || `Customer ID: ${dispatch.customer_id}`}
            </span>
            {customer?.code && (
              <span className="text-[11px] text-slate-400 font-mono block">Code: {customer.code}</span>
            )}
          </div>
          <div>
            <span className="text-slate-500 block">Warehouse Facility</span>
            <span className="font-medium text-slate-900">
              {warehouse?.name || `Warehouse ID: ${dispatch.warehouse_id}`}
            </span>
          </div>
          <div>
            <span className="text-slate-500 block">Linked Outward Order</span>
            <Link
              to={`/outward/orders/${dispatch.order_id}`}
              className="font-mono text-indigo-600 hover:text-indigo-800 font-semibold underline mt-0.5 block"
            >
              View Order Details &rarr;
            </Link>
          </div>
        </div>

        {/* Card 3: Weighbridge Card */}
        <WeighbridgeCard
          grossWeight={dispatch.gross_weight || '0'}
          tareWeight={dispatch.tare_weight || '0'}
          netWeight={dispatch.net_weight || '0'}
          weightUnit={dispatch.weight_unit || 'KG'}
          slipNumber={dispatch.weighbridge_slip_number}
        />
      </div>

      {/* Allocated & Picked Produce Items Table */}
      <div className="bg-white rounded-xl border border-slate-200/80 shadow-sm overflow-hidden">
        <div className="p-4 bg-slate-50/75 border-b border-slate-200 flex flex-wrap items-center justify-between gap-3">
          <div className="flex items-center gap-2">
            <Layers className="h-4 w-4 text-indigo-600" />
            <h3 className="font-semibold text-slate-900 text-sm">Produce Allocations & Pick Tallies</h3>
            <span className="px-2 py-0.5 bg-slate-200 text-slate-700 rounded-full text-[11px] font-medium">
              {dispatch.items.length} {dispatch.items.length === 1 ? 'Item' : 'Items'}
            </span>
          </div>

          <div className="flex items-center gap-4 text-xs font-mono">
            <span className="text-slate-500">
              Allocated: <strong className="text-slate-900">{formatDecimal(totalAllocated)}</strong>
            </span>
            <span className="text-slate-400">|</span>
            <span className="text-slate-500">
              Picked: <strong className="text-indigo-700">{formatDecimal(totalPicked)}</strong>
            </span>
            <span className="text-slate-400">|</span>
            <span className="text-slate-500">
              Dispatched: <strong className="text-emerald-700">{formatDecimal(totalDispatched)}</strong>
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
                <th className="py-3 px-4">Storage Slot</th>
                <th className="py-3 px-4">Batch #</th>
                <th className="py-3 px-4 text-right">Allocated</th>
                <th className="py-3 px-4 text-right">Picked</th>
                <th className="py-3 px-4 text-right">Dispatched</th>
                <th className="py-3 px-4 text-right">Returned</th>
                <th className="py-3 px-4">Unit</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100 text-slate-700">
              {dispatch.items.map((item, idx) => (
                <tr key={item.id} className="hover:bg-slate-50/60 transition-colors">
                  <td className="py-3 px-4 text-center font-mono text-slate-400 font-medium">
                    {idx + 1}
                  </td>
                  <td className="py-3 px-4 font-semibold text-slate-900">{item.commodity || 'Produce'}</td>
                  <td className="py-3 px-4">{item.variety || 'Standard'}</td>
                  <td className="py-3 px-4 font-mono font-medium text-indigo-600">
                    {item.storage_slot_code || item.storage_slot_id.slice(0, 8)}
                  </td>
                  <td className="py-3 px-4 font-mono text-slate-700">{item.batch_number}</td>
                  <td className="py-3 px-4 text-right font-mono text-slate-900 font-bold">
                    {formatDecimal(item.allocated_quantity)}
                  </td>
                  <td className="py-3 px-4 text-right font-mono text-indigo-700 font-bold">
                    {formatDecimal(item.picked_quantity)}
                  </td>
                  <td className="py-3 px-4 text-right font-mono text-emerald-700 font-bold">
                    {formatDecimal(item.dispatched_quantity)}
                  </td>
                  <td className="py-3 px-4 text-right font-mono text-amber-700">
                    {formatDecimal(item.returned_quantity)}
                  </td>
                  <td className="py-3 px-4 font-medium text-slate-600">{item.unit}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>

      {/* Dialog Integrations */}
      {isConfirmPickOpen && (
        <ConfirmPickModal
          isOpen={isConfirmPickOpen}
          onClose={() => setIsConfirmPickOpen(false)}
          dispatch={dispatch}
          onSuccess={() => {
            setIsConfirmPickOpen(false);
            refetch();
          }}
        />
      )}

      {isLogisticsOpen && (
        <DispatchLogisticsModal
          isOpen={isLogisticsOpen}
          onClose={() => setIsLogisticsOpen(false)}
          dispatch={dispatch}
          onSuccess={() => {
            setIsLogisticsOpen(false);
            refetch();
          }}
        />
      )}

      {isAuthorizeOpen && (
        <DispatchAuthorizationDialog
          isOpen={isAuthorizeOpen}
          onClose={() => setIsAuthorizeOpen(false)}
          onConfirm={handleAuthorizeConfirm}
          dispatch={dispatch}
          isLoading={authorizeMutation.isPending}
        />
      )}

      {isReturnOpen && (
        <ReturnToStockModal
          isOpen={isReturnOpen}
          onClose={() => setIsReturnOpen(false)}
          dispatch={dispatch}
          onSuccess={() => {
            setIsReturnOpen(false);
            refetch();
          }}
        />
      )}

      {/* Cancel Dispatch Dialog */}
      <ConfirmDialog
        isOpen={isCancelOpen}
        onClose={() => setIsCancelOpen(false)}
        onConfirm={handleCancelConfirm}
        title={`Cancel Dispatch ${dispatch.dispatch_number}`}
        message="Are you sure you want to cancel this dispatch? This will release all soft stock reservations under row locks with zero physical movement."
        confirmLabel="Cancel Dispatch"
        variant="danger"
        isLoading={cancelMutation.isPending}
      />
    </div>
  );
};
