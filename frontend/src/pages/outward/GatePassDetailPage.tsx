import React, { useState } from 'react';
import { useParams, useNavigate, Link } from 'react-router-dom';
import {
  ArrowLeft,
  CheckCircle2,
  XCircle,
  Printer,
  AlertTriangle,
} from 'lucide-react';
import { useAuth } from '../../context/AuthContext';
import {
  useGatePass,
  useRecordGatePassExit,
  useCancelGatePass,
} from '../../hooks/useOutward';
import { PageHeader } from '../../components/common/PageHeader';
import { Button } from '../../components/common/Button';
import { Input } from '../../components/common/Input';
import { Modal } from '../../components/common/Modal';
import { LoadingSpinner } from '../../components/common/LoadingSpinner';
import { ErrorAlert } from '../../components/common/ErrorAlert';
import { GatePassSlip } from '../../components/outward/GatePassSlip';
import { GatePassStatusBadge } from '../../components/outward/GatePassStatusBadge';

export const GatePassDetailPage: React.FC = () => {
  const { gatePassId } = useParams<{ gatePassId: string }>();
  const navigate = useNavigate();
  const { role } = useAuth();

  const isManager = role === 'OWNER' || role === 'WAREHOUSE_MANAGER';
  const canGateOut = isManager || role === 'STAFF';

  // Modal States
  const [isExitOpen, setIsExitOpen] = useState(false);
  const [isCancelOpen, setIsCancelOpen] = useState(false);
  const [gateRemarks, setGateRemarks] = useState('');
  const [cancelReason, setCancelReason] = useState('');
  const [actionError, setActionError] = useState<string | null>(null);

  const { data: gatePass, isLoading, isError, error, refetch } = useGatePass(gatePassId || '');

  // Mutations
  const recordExitMutation = useRecordGatePassExit();
  const cancelGatePassMutation = useCancelGatePass();

  if (isLoading) {
    return (
      <div className="py-16 flex justify-center">
        <LoadingSpinner size="lg" message="Loading security gate pass..." />
      </div>
    );
  }

  if (isError || !gatePass) {
    return (
      <div className="space-y-4">
        <Button variant="outline" size="sm" onClick={() => navigate('/outward')}>
          <ArrowLeft className="h-4 w-4 mr-2" />
          Back to Outward Operations
        </Button>
        <ErrorAlert
          title="Gate Pass Not Found"
          message={error instanceof Error ? error.message : 'The requested gate pass could not be loaded.'}
        />
      </div>
    );
  }

  const isIssued = gatePass.status === 'ISSUED';
  const isDeparted = gatePass.status === 'DEPARTED';
  const isCancelled = gatePass.status === 'CANCELLED_AT_GATE';

  const canRecordExit = canGateOut && isIssued;
  const canCancelPass = isManager && isIssued;

  const handleRecordExit = async () => {
    setActionError(null);
    try {
      await recordExitMutation.mutateAsync({
        id: gatePass.id,
        data: { gate_remarks: gateRemarks.trim() || null },
      });
      setIsExitOpen(false);
      refetch();
    } catch (err: unknown) {
      const errorMsg =
        (err as { response?: { data?: { detail?: string } } })?.response?.data?.detail ||
        (err instanceof Error ? err.message : 'Failed to record vehicle departure');
      setActionError(errorMsg);
    }
  };

  const handleCancelPass = async () => {
    setActionError(null);
    if (!cancelReason || cancelReason.trim().length < 10) {
      setActionError('Cancellation reason must be at least 10 characters.');
      return;
    }

    try {
      await cancelGatePassMutation.mutateAsync({
        id: gatePass.id,
        data: { cancellation_reason: cancelReason.trim() },
      });
      setIsCancelOpen(false);
      refetch();
    } catch (err: unknown) {
      const errorMsg =
        (err as { response?: { data?: { detail?: string } } })?.response?.data?.detail ||
        (err instanceof Error ? err.message : 'Failed to cancel gate pass');
      setActionError(errorMsg);
    }
  };

  return (
    <div className="space-y-6">
      {/* Top Breadcrumbs & Back Navigation */}
      <div className="flex items-center justify-between print:hidden">
        <Button variant="outline" size="sm" onClick={() => navigate('/outward')}>
          <ArrowLeft className="h-4 w-4 mr-2" />
          Back to Outward Operations
        </Button>
        <div className="flex items-center text-xs text-slate-500 gap-1.5">
          <Link to="/outward" className="hover:text-indigo-600 transition-colors">
            Outward Operations
          </Link>
          <span>/</span>
          <span className="font-mono text-slate-900 font-semibold">{gatePass.gate_pass_number}</span>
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

      {/* Page Header (hidden in print) */}
      <div className="print:hidden">
        <PageHeader
          title={gatePass.gate_pass_number}
          subtitle={`Perimeter Security Gate Pass for Vehicle ${gatePass.vehicle_number}`}
          badge={<GatePassStatusBadge status={gatePass.status} />}
          actionSlot={
            <div className="flex flex-wrap items-center gap-2">
              <Button variant="outline" size="sm" onClick={() => window.print()}>
                <Printer className="h-3.5 w-3.5 mr-1.5" />
                Print Slip
              </Button>

              {/* Security Guard Exit Recording */}
              {canRecordExit && (
                <Button size="sm" onClick={() => setIsExitOpen(true)}>
                  <CheckCircle2 className="h-3.5 w-3.5 mr-1.5" />
                  Record Vehicle Exit (Gate-Out)
                </Button>
              )}

              {/* Supervisor Cancellation */}
              {canCancelPass && (
                <Button
                  variant="outline"
                  size="sm"
                  onClick={() => setIsCancelOpen(true)}
                  className="text-rose-600 border-rose-200 hover:bg-rose-50"
                >
                  <XCircle className="h-3.5 w-3.5 mr-1.5" />
                  Cancel Gate Pass
                </Button>
              )}
            </div>
          }
        />
      </div>

      {/* Status Notice */}
      {isDeparted && (
        <div className="p-4 bg-emerald-50 border border-emerald-200 rounded-xl flex items-start gap-3 text-xs text-emerald-900 print:hidden">
          <CheckCircle2 className="h-5 w-5 text-emerald-600 shrink-0 mt-0.5" />
          <div>
            <span className="font-bold block text-sm">Vehicle Departed Facility Perimeter</span>
            <p className="mt-0.5 leading-relaxed">
              Vehicle {gatePass.vehicle_number} physically exited the facility on{' '}
              <strong>{gatePass.departed_at ? new Date(gatePass.departed_at).toLocaleString() : 'N/A'}</strong>. The gate pass is permanently closed and pre-departure returns are locked.
            </p>
          </div>
        </div>
      )}

      {isCancelled && (
        <div className="p-4 bg-rose-50 border border-rose-200 rounded-xl flex items-start gap-3 text-xs text-rose-900 print:hidden">
          <XCircle className="h-5 w-5 text-rose-600 shrink-0 mt-0.5" />
          <div>
            <span className="font-bold block text-sm">Gate Pass Cancelled at Perimeter Gate</span>
            <p className="mt-0.5 leading-relaxed">
              Reason: <em>{gatePass.cancellation_reason || 'Cancelled by supervisor'}</em>
            </p>
          </div>
        </div>
      )}

      {/* Official Printable Slip Component */}
      <GatePassSlip gatePass={gatePass} />

      {/* Record Exit Modal */}
      {isExitOpen && (
        <Modal
          isOpen={isExitOpen}
          onClose={() => setIsExitOpen(false)}
          title={`Confirm Gate-Out for ${gatePass.vehicle_number}`}
          description="Security checkpoint verification prior to perimeter barrier release."
          maxWidth="sm"
        >
          <div className="space-y-4 text-xs">
            <div className="p-3 bg-indigo-50 border border-indigo-200 rounded-lg text-indigo-900">
              <span className="font-semibold block mb-0.5">Physical Gate-Out Invariant:</span>
              <p>
                Recording vehicle exit permanently stamps the departure timestamp. Pre-departure returns will be permanently blocked once departed.
              </p>
            </div>

            <Input
              label="Security Guard Observations / Gate Remarks"
              placeholder="e.g. Visual cargo seal verified intact; physical vehicle departure logged"
              value={gateRemarks}
              onChange={(e) => setGateRemarks(e.target.value)}
            />

            <div className="flex justify-end gap-3 pt-3 border-t border-slate-200">
              <Button variant="outline" onClick={() => setIsExitOpen(false)} disabled={recordExitMutation.isPending}>
                Cancel
              </Button>
              <Button onClick={handleRecordExit} isLoading={recordExitMutation.isPending}>
                <CheckCircle2 className="h-4 w-4 mr-2" />
                Confirm Vehicle Departure
              </Button>
            </div>
          </div>
        </Modal>
      )}

      {/* Cancel Gate Pass Modal */}
      {isCancelOpen && (
        <Modal
          isOpen={isCancelOpen}
          onClose={() => setIsCancelOpen(false)}
          title={`Void Gate Pass ${gatePass.gate_pass_number}`}
          description="Supervisor action to cancel a gate pass prior to departure."
          maxWidth="sm"
        >
          <div className="space-y-4 text-xs">
            <div className="p-3 bg-rose-50 border border-rose-200 rounded-lg text-rose-900 flex items-start gap-2">
              <AlertTriangle className="h-4 w-4 text-rose-600 shrink-0 mt-0.5" />
              <p>
                Voiding this gate pass marks it CANCELLED_AT_GATE. A new dispatch or authorization will be required to generate a replacement pass.
              </p>
            </div>

            <Input
              label="Mandatory Reason for Cancellation"
              required
              placeholder="e.g. Driver paperwork discrepancy / Vehicle mechanical issue at dock (min 10 chars)"
              value={cancelReason}
              onChange={(e) => setCancelReason(e.target.value)}
            />

            <div className="flex justify-end gap-3 pt-3 border-t border-slate-200">
              <Button variant="outline" onClick={() => setIsCancelOpen(false)} disabled={cancelGatePassMutation.isPending}>
                Cancel
              </Button>
              <Button variant="danger" onClick={handleCancelPass} isLoading={cancelGatePassMutation.isPending}>
                <XCircle className="h-4 w-4 mr-2" />
                Void Gate Pass
              </Button>
            </div>
          </div>
        </Modal>
      )}
    </div>
  );
};
