import React, { useState } from 'react';
import { useParams, useNavigate, Link } from 'react-router-dom';
import {
  ArrowLeft,
  Truck,
  Warehouse as WarehouseIcon,
  CheckCircle2,
  XCircle,
  AlertTriangle,
  Edit,
  ShieldCheck,
  Package,
  Clock,
} from 'lucide-react';
import { useAuth } from '../../context/AuthContext';
import {
  useGoodsReceipt,
  useApproveGoodsReceipt,
  useRejectGoodsReceipt,
  useCancelGoodsReceipt,
} from '../../hooks/useGoodsReceipts';
import { useCustomer } from '../../hooks/useCustomers';
import { useWarehouse } from '../../hooks/useWarehouses';
import { useBooking } from '../../hooks/useBookings';
import { PageHeader } from '../../components/common/PageHeader';
import { Button } from '../../components/common/Button';
import { LoadingSpinner } from '../../components/common/LoadingSpinner';
import { ErrorAlert } from '../../components/common/ErrorAlert';
import { ConfirmDialog } from '../../components/common/ConfirmDialog';
import { GRNStatusBadge } from '../../components/inward/GRNStatusBadge';
import { WeighbridgeCard } from '../../components/inward/WeighbridgeCard';
import { GRNApprovalDialog } from '../../components/inward/GRNApprovalDialog';
import { GoodsReceiptFormModal } from '../../components/inward/GoodsReceiptFormModal';
import { formatDecimal, addDecimals } from '../../utils/decimal';

export const GoodsReceiptDetailPage: React.FC = () => {
  const { receiptId } = useParams<{ receiptId: string }>();
  const navigate = useNavigate();
  const { role } = useAuth();

  const isManager = role === 'OWNER' || role === 'WAREHOUSE_MANAGER';
  const canEdit = isManager || role === 'STAFF';

  // Action Dialog States
  const [isEditOpen, setIsEditOpen] = useState(false);
  const [isApproveOpen, setIsApproveOpen] = useState(false);
  const [isRejectOpen, setIsRejectOpen] = useState(false);
  const [isCancelOpen, setIsCancelOpen] = useState(false);
  const [actionError, setActionError] = useState<string | null>(null);

  const { data: receipt, isLoading, isError, error, refetch } = useGoodsReceipt(receiptId || '');

  // Fetch linked Customer, Warehouse, and optional Booking
  const { data: customer } = useCustomer(receipt?.customer_id || '');
  const { data: warehouse } = useWarehouse(receipt?.warehouse_id || '');
  const { data: booking } = useBooking(receipt?.booking_id || '');

  // Mutations
  const approveMutation = useApproveGoodsReceipt();
  const rejectMutation = useRejectGoodsReceipt();
  const cancelMutation = useCancelGoodsReceipt();

  if (isLoading) {
    return (
      <div className="py-16 flex justify-center">
        <LoadingSpinner size="lg" message="Loading goods receipt..." />
      </div>
    );
  }

  if (isError || !receipt) {
    return (
      <div className="space-y-4">
        <Button variant="outline" size="sm" onClick={() => navigate('/inward')}>
          <ArrowLeft className="h-4 w-4 mr-2" />
          Back to Goods Receipts
        </Button>
        <ErrorAlert
          title="Goods Receipt Not Found"
          message={error instanceof Error ? error.message : 'The requested goods receipt could not be loaded.'}
        />
      </div>
    );
  }

  const isDraft = receipt.status === 'DRAFT';
  const isApproved = receipt.status === 'APPROVED';
  const isRejected = receipt.status === 'REJECTED';
  const isCancelled = receipt.status === 'CANCELLED';

  const canApprove = isManager && isDraft;
  const canReject = isManager && isDraft;
  const canCancelAction = isManager && isDraft;
  const canEditDraft = canEdit && isDraft;

  // Handlers
  const handleApproveConfirm = async () => {
    setActionError(null);
    try {
      await approveMutation.mutateAsync(receipt.id);
      setIsApproveOpen(false);
      refetch();
    } catch (err: unknown) {
      const errorMsg =
        (err as { response?: { data?: { detail?: string } } })?.response?.data?.detail ||
        (err instanceof Error ? err.message : 'Failed to approve goods receipt');
      setActionError(errorMsg);
      setIsApproveOpen(false);
    }
  };

  const handleRejectConfirm = async () => {
    setActionError(null);
    try {
      await rejectMutation.mutateAsync(receipt.id);
      setIsRejectOpen(false);
      refetch();
    } catch (err: unknown) {
      const errorMsg =
        (err as { response?: { data?: { detail?: string } } })?.response?.data?.detail ||
        (err instanceof Error ? err.message : 'Failed to reject goods receipt');
      setActionError(errorMsg);
      setIsRejectOpen(false);
    }
  };

  const handleCancelConfirm = async () => {
    setActionError(null);
    try {
      await cancelMutation.mutateAsync(receipt.id);
      setIsCancelOpen(false);
      refetch();
    } catch (err: unknown) {
      const errorMsg =
        (err as { response?: { data?: { detail?: string } } })?.response?.data?.detail ||
        (err instanceof Error ? err.message : 'Failed to cancel goods receipt');
      setActionError(errorMsg);
      setIsCancelOpen(false);
    }
  };

  const totalContainers = addDecimals(...receipt.lines.map((l) => l.quantity));
  const distinctUnits = Array.from(new Set(receipt.lines.map((l) => l.unit))).join(', ');

  return (
    <div className="space-y-6">
      {/* Top Breadcrumbs & Back Navigation */}
      <div className="flex items-center justify-between">
        <Button variant="outline" size="sm" onClick={() => navigate('/inward')}>
          <ArrowLeft className="h-4 w-4 mr-2" />
          Back to Inward Receipts
        </Button>
        <div className="flex items-center text-xs text-slate-500 gap-1.5">
          <Link to="/inward" className="hover:text-indigo-600 transition-colors">
            Inward Operations
          </Link>
          <span>/</span>
          <span className="font-mono text-slate-900 font-semibold">{receipt.grn_number}</span>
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

      {/* Main Header */}
      <PageHeader
        title={receipt.grn_number}
        subtitle={`Dock Intake & Produce Tally for Vehicle ${receipt.vehicle_number}`}
        badge={<GRNStatusBadge status={receipt.status} />}
        actionSlot={
          <div className="flex flex-wrap items-center gap-2">
            {/* Edit Draft (Staff + Manager) */}
            {canEditDraft && (
              <Button variant="outline" size="sm" onClick={() => setIsEditOpen(true)}>
                <Edit className="h-3.5 w-3.5 mr-1.5" />
                Edit Draft
              </Button>
            )}

            {/* Reject Intake (Manager Only) */}
            {canReject && (
              <Button
                variant="outline"
                size="sm"
                onClick={() => setIsRejectOpen(true)}
                className="text-rose-600 border-rose-200 hover:bg-rose-50"
              >
                <XCircle className="h-3.5 w-3.5 mr-1.5" />
                Reject
              </Button>
            )}

            {/* Cancel Draft (Manager Only) */}
            {canCancelAction && (
              <Button
                variant="outline"
                size="sm"
                onClick={() => setIsCancelOpen(true)}
                className="text-slate-600 border-slate-200 hover:bg-slate-50"
              >
                Cancel
              </Button>
            )}

            {/* Approve & Post Stock (Manager Only) */}
            {canApprove && (
              <Button size="sm" onClick={() => setIsApproveOpen(true)}>
                <CheckCircle2 className="h-3.5 w-3.5 mr-1.5" />
                Approve & Post Stock
              </Button>
            )}
          </div>
        }
      />

      {/* Operational Invariant Card */}
      {isDraft && (
        <div className="p-4 bg-amber-50/80 border border-amber-200/90 rounded-xl flex items-start gap-3 text-xs text-amber-900 shadow-sm">
          <AlertTriangle className="h-5 w-5 text-amber-600 shrink-0 mt-0.5" />
          <div className="space-y-1">
            <span className="font-semibold text-amber-950 block text-sm">
              Draft Status — Physical Stock Not Yet Posted
            </span>
            <p className="leading-relaxed">
              This goods receipt is currently a draft intake tally. In strict accordance with ColdChain360 ledger invariants,{' '}
              <strong>zero physical inventory batches, slot balance records, or stock ledger movements</strong> have been created.
              Stock will only be committed upon final approval by a warehouse manager.
            </p>
          </div>
        </div>
      )}

      {isApproved && (
        <div className="p-4 bg-emerald-50/80 border border-emerald-200/90 rounded-xl flex items-start gap-3 text-xs text-emerald-900 shadow-sm">
          <ShieldCheck className="h-5 w-5 text-emerald-600 shrink-0 mt-0.5" />
          <div className="space-y-1">
            <span className="font-semibold text-emerald-950 block text-sm">
              Approved & Posted to Physical Warehouse Ledger
            </span>
            <p className="leading-relaxed">
              This inward goods receipt was approved on{' '}
              <strong>
                {receipt.approved_at ? new Date(receipt.approved_at).toLocaleString() : 'N/A'}
              </strong>
              . Inventory batches have been created, destination slot capacities have been updated, and an inward stock movement ledger entry was posted.
            </p>
          </div>
        </div>
      )}

      {isRejected && (
        <div className="p-4 bg-rose-50/80 border border-rose-200/90 rounded-xl flex items-start gap-3 text-xs text-rose-900 shadow-sm">
          <XCircle className="h-5 w-5 text-rose-600 shrink-0 mt-0.5" />
          <div className="space-y-1">
            <span className="font-semibold text-rose-950 block text-sm">
              Rejected Intake — Produce Not Accepted
            </span>
            <p className="leading-relaxed">
              This goods receipt intake was rejected at the dock. No physical inventory was accepted or posted to the warehouse ledger.
            </p>
          </div>
        </div>
      )}

      {isCancelled && (
        <div className="p-4 bg-slate-50 border border-slate-200 rounded-xl flex items-start gap-3 text-xs text-slate-700 shadow-sm">
          <AlertTriangle className="h-5 w-5 text-slate-400 shrink-0 mt-0.5" />
          <div className="space-y-1">
            <span className="font-semibold text-slate-900 block text-sm">
              Cancelled Goods Receipt
            </span>
            <p className="leading-relaxed">
              This intake tally was cancelled prior to approval. No physical inventory was received.
            </p>
          </div>
        </div>
      )}

      {/* 3-Column Overview Cards */}
      <div className="grid grid-cols-1 md:grid-cols-3 gap-6">
        {/* Card 1: Transport & Vehicle Intake */}
        <div className="bg-white p-5 rounded-xl border border-slate-200/80 shadow-sm space-y-4">
          <div className="flex items-center gap-2 pb-3 border-b border-slate-100">
            <Truck className="h-5 w-5 text-indigo-600" />
            <h3 className="font-semibold text-slate-900 text-sm">Transport & Vehicle Intake</h3>
          </div>

          <div className="space-y-3 text-xs">
            <div>
              <span className="text-slate-500 block">Vehicle Registration #</span>
              <span className="font-mono font-bold text-slate-900 text-sm">{receipt.vehicle_number}</span>
            </div>

            <div>
              <span className="text-slate-500 block">Driver Name</span>
              <span className="font-medium text-slate-900">
                {receipt.driver_name || <span className="text-slate-400 italic">Not specified</span>}
              </span>
            </div>

            <div>
              <span className="text-slate-500 block">Received At (Dock Intake)</span>
              <span className="font-medium text-slate-900">
                {new Date(receipt.received_at).toLocaleString()}
              </span>
            </div>

            {receipt.notes && (
              <div>
                <span className="text-slate-500 block">Intake Notes</span>
                <span className="text-slate-700 italic block mt-0.5">{receipt.notes}</span>
              </div>
            )}
          </div>
        </div>

        {/* Card 2: Delivering Customer & Facility */}
        <div className="bg-white p-5 rounded-xl border border-slate-200/80 shadow-sm space-y-4">
          <div className="flex items-center gap-2 pb-3 border-b border-slate-100">
            <WarehouseIcon className="h-5 w-5 text-indigo-600" />
            <h3 className="font-semibold text-slate-900 text-sm">Delivering Customer & Facility</h3>
          </div>

          <div className="space-y-3 text-xs">
            <div>
              <span className="text-slate-500 block">Customer</span>
              <span className="font-bold text-slate-900 text-sm">
                {customer?.name || `Customer ID: ${receipt.customer_id}`}
              </span>
              {customer?.code && (
                <span className="text-[11px] text-slate-400 font-mono block">Code: {customer.code}</span>
              )}
            </div>

            <div>
              <span className="text-slate-500 block">Warehouse Facility</span>
              <span className="font-medium text-slate-900">
                {warehouse?.name || (receipt.warehouse_id ? `Facility ID: ${receipt.warehouse_id}` : 'Facility')}
              </span>
            </div>

            <div>
              <span className="text-slate-500 block">Intake Reservation</span>
              {receipt.booking_id ? (
                <div className="mt-1 flex items-center gap-2">
                  <span className="inline-flex items-center px-2 py-0.5 rounded-full text-[10px] font-semibold bg-sky-50 text-sky-700 border border-sky-200">
                    Booked Intake
                  </span>
                  <Link
                    to={`/bookings/${receipt.booking_id}`}
                    className="font-mono text-xs font-semibold text-indigo-600 hover:text-indigo-800 underline"
                  >
                    {booking?.booking_number || receipt.booking_id.slice(0, 8)}
                  </Link>
                </div>
              ) : (
                <span className="inline-flex items-center px-2 py-0.5 rounded-full text-[10px] font-semibold bg-amber-50 text-amber-700 border border-amber-200 mt-1">
                  Walk-in (Unreserved Slot Allocation)
                </span>
              )}
            </div>
          </div>
        </div>

        {/* Card 3: Weighbridge Card */}
        <WeighbridgeCard
          grossWeight={receipt.gross_weight}
          tareWeight={receipt.tare_weight}
          netWeight={receipt.net_weight}
          weightUnit={receipt.weight_unit}
          slipNumber={receipt.weighbridge_slip_number}
        />
      </div>

      {/* Produce Putaway Lines Tally Table */}
      <div className="bg-white rounded-xl border border-slate-200/80 shadow-sm overflow-hidden">
        <div className="p-4 bg-slate-50/75 border-b border-slate-200 flex flex-wrap items-center justify-between gap-3">
          <div className="flex items-center gap-2">
            <Package className="h-5 w-5 text-indigo-600" />
            <h3 className="font-semibold text-slate-900 text-sm">Produce Tally & Putaway Allocation</h3>
            <span className="px-2 py-0.5 bg-slate-200 text-slate-700 rounded-full text-[11px] font-medium">
              {receipt.lines.length} {receipt.lines.length === 1 ? 'Line' : 'Lines'}
            </span>
          </div>

          <div className="flex items-center gap-4 text-xs">
            <span className="text-slate-500">
              Total Containers:{' '}
              <strong className="text-slate-900 font-mono text-sm">
                {formatDecimal(totalContainers)}
              </strong>{' '}
              {distinctUnits}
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
                <th className="py-3 px-4 text-right">Quantity</th>
                <th className="py-3 px-4">Unit</th>
                <th className="py-3 px-4">Destination Slot</th>
                <th className="py-3 px-4">Allocation Ref</th>
                <th className="py-3 px-4">Remarks</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100 text-slate-700">
              {receipt.lines.map((line, idx) => (
                <tr key={line.id || idx} className="hover:bg-slate-50/60 transition-colors">
                  <td className="py-3 px-4 text-center font-mono text-slate-400 font-medium">
                    {idx + 1}
                  </td>
                  <td className="py-3 px-4 font-semibold text-slate-900">
                    {line.commodity}
                  </td>
                  <td className="py-3 px-4 text-slate-700">
                    {line.variety}
                  </td>
                  <td className="py-3 px-4 text-slate-700">
                    <span className="inline-flex items-center px-2 py-0.5 rounded bg-slate-100 text-slate-700 font-medium">
                      {line.grade}
                    </span>
                  </td>
                  <td className="py-3 px-4 text-right font-mono font-bold text-slate-900">
                    {formatDecimal(line.quantity)}
                  </td>
                  <td className="py-3 px-4 font-medium text-slate-600">
                    {line.unit}
                  </td>
                  <td className="py-3 px-4 font-mono font-medium text-indigo-600">
                    {line.storage_slot_id || <span className="text-slate-400 italic">None</span>}
                  </td>
                  <td className="py-3 px-4 font-mono text-[11px] text-slate-500">
                    {line.booking_allocation_id ? (
                      <span className="truncate max-w-[120px] block" title={line.booking_allocation_id}>
                        {line.booking_allocation_id.slice(0, 8)}...
                      </span>
                    ) : (
                      <span className="text-slate-400 italic">Direct / Walk-in</span>
                    )}
                  </td>
                  <td className="py-3 px-4 text-slate-500 italic">
                    {line.remarks || '—'}
                  </td>
                </tr>
              ))}
            </tbody>
            <tfoot>
              <tr className="bg-slate-50 font-semibold text-slate-900 border-t border-slate-200">
                <td colSpan={4} className="py-3 px-4 text-right">
                  Total Produce Putaway Tally:
                </td>
                <td className="py-3 px-4 text-right font-mono text-indigo-700 text-sm">
                  {formatDecimal(totalContainers)}
                </td>
                <td className="py-3 px-4 text-slate-600">
                  {distinctUnits}
                </td>
                <td colSpan={3} className="py-3 px-4 text-slate-500 font-normal">
                  Distributed across {Array.from(new Set(receipt.lines.map((l) => l.storage_slot_id))).length} destination slot(s)
                </td>
              </tr>
            </tfoot>
          </table>
        </div>
      </div>

      {/* Audit & Metadata Card */}
      <div className="bg-white p-5 rounded-xl border border-slate-200/80 shadow-sm">
        <div className="flex items-center gap-2 pb-3 border-b border-slate-100 mb-3">
          <Clock className="h-4 w-4 text-slate-400" />
          <h4 className="font-semibold text-slate-800 text-xs uppercase tracking-wider">
            Audit & System Information
          </h4>
        </div>
        <div className="grid grid-cols-2 sm:grid-cols-4 gap-4 text-xs">
          <div>
            <span className="text-slate-400 block mb-0.5">Created By User</span>
            <span className="font-mono text-slate-700">{receipt.created_by_user_id.slice(0, 8)}...</span>
          </div>
          <div>
            <span className="text-slate-400 block mb-0.5">Created Timestamp</span>
            <span className="text-slate-700">{new Date(receipt.created_at).toLocaleString()}</span>
          </div>
          <div>
            <span className="text-slate-400 block mb-0.5">Approved By User</span>
            <span className="font-mono text-slate-700">
              {receipt.approved_by_user_id ? `${receipt.approved_by_user_id.slice(0, 8)}...` : 'Pending'}
            </span>
          </div>
          <div>
            <span className="text-slate-400 block mb-0.5">Approved Timestamp</span>
            <span className="text-slate-700">
              {receipt.approved_at ? new Date(receipt.approved_at).toLocaleString() : 'Pending'}
            </span>
          </div>
        </div>
      </div>

      {/* Edit Draft Modal */}
      {isEditOpen && (
        <GoodsReceiptFormModal
          isOpen={isEditOpen}
          onClose={() => setIsEditOpen(false)}
          onSuccess={() => {
            setIsEditOpen(false);
            refetch();
          }}
          initialReceipt={receipt}
        />
      )}

      {/* Manager Approval Modal */}
      {isApproveOpen && (
        <GRNApprovalDialog
          isOpen={isApproveOpen}
          onClose={() => setIsApproveOpen(false)}
          onConfirm={handleApproveConfirm}
          receipt={receipt}
          isLoading={approveMutation.isPending}
        />
      )}

      {/* Reject Confirmation Dialog */}
      <ConfirmDialog
        isOpen={isRejectOpen}
        onClose={() => setIsRejectOpen(false)}
        onConfirm={handleRejectConfirm}
        title={`Reject Inward Receipt ${receipt.grn_number}`}
        message="Are you sure you want to reject this inward goods receipt? This will transition the intake to REJECTED status and no physical inventory will be accepted."
        confirmLabel="Reject Receipt"
        variant="danger"
        isLoading={rejectMutation.isPending}
      />

      {/* Cancel Confirmation Dialog */}
      <ConfirmDialog
        isOpen={isCancelOpen}
        onClose={() => setIsCancelOpen(false)}
        onConfirm={handleCancelConfirm}
        title={`Cancel Inward Receipt ${receipt.grn_number}`}
        message="Are you sure you want to cancel this inward goods receipt draft? This action marks the intake CANCELLED."
        confirmLabel="Cancel Receipt"
        variant="danger"
        isLoading={cancelMutation.isPending}
      />
    </div>
  );
};
