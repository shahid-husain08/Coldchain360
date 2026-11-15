import React, { useState } from 'react';
import { XCircle, AlertTriangle } from 'lucide-react';
import { Modal } from '../common/Modal';
import { Button } from '../common/Button';
import { ErrorAlert } from '../common/ErrorAlert';
import { LoadingSpinner } from '../common/LoadingSpinner';
import { useRejectStockCount } from '../../hooks/useInventory';
import { PhysicalStockCountResponse } from '../../types/inventory';
import { formatDecimal } from '../../utils/decimal';

export interface StockCountRejectDialogProps {
  isOpen: boolean;
  onClose: () => void;
  count: PhysicalStockCountResponse | null;
  onSuccessReject?: () => void;
}

export const StockCountRejectDialog: React.FC<StockCountRejectDialogProps> = ({
  isOpen,
  onClose,
  count,
  onSuccessReject,
}) => {
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const rejectMutation = useRejectStockCount();

  if (!count) return null;

  const handleReject = async () => {
    setErrorMsg(null);
    try {
      await rejectMutation.mutateAsync(count.id);
      if (onSuccessReject) {
        onSuccessReject();
      }
      onClose();
    } catch (err: unknown) {
      setErrorMsg(
        (err as { response?: { data?: { detail?: string } } })?.response?.data?.detail ||
        (err as Error)?.message ||
        'Failed to reject stock count audit.'
      );
    }
  };

  return (
    <Modal
      isOpen={isOpen}
      onClose={onClose}
      title="Reject Physical Count Audit"
      maxWidth="sm"
    >
      <div className="space-y-4">
        {errorMsg && <ErrorAlert message={errorMsg} />}

        <div className="bg-rose-50 border border-rose-200 rounded-lg p-3.5 flex items-start gap-3">
          <AlertTriangle className="h-5 w-5 text-rose-600 flex-shrink-0 mt-0.5" />
          <div className="text-xs text-rose-800 space-y-1">
            <p className="font-semibold text-rose-900">Are you sure you want to reject this count?</p>
            <p>
              Rejecting count <span className="font-mono font-semibold">{count.count_number}</span> will mark it as{' '}
              <span className="font-bold">REJECTED</span>. Physical inventory balances will remain completely unchanged.
            </p>
          </div>
        </div>

        <div className="text-xs bg-slate-50 border border-slate-200 rounded-lg p-3 space-y-1 text-slate-700">
          <div>
            <span className="text-slate-500">Slot & Batch:</span> {count.storage_slot_code} &bull;{' '}
            {count.batch_number}
          </div>
          <div>
            <span className="text-slate-500">Observed Variance:</span>{' '}
            <span className="font-mono font-semibold">
              {formatDecimal(count.variance_quantity)} {count.unit}
            </span>
          </div>
        </div>

        <div className="flex justify-end gap-3 pt-3 border-t border-slate-200">
          <Button variant="outline" onClick={onClose} disabled={rejectMutation.isPending}>
            Cancel
          </Button>
          <Button
            variant="danger"
            onClick={handleReject}
            disabled={rejectMutation.isPending}
          >
            {rejectMutation.isPending ? (
              <span className="flex items-center gap-2">
                <LoadingSpinner size="sm" /> Rejecting...
              </span>
            ) : (
              <span className="flex items-center gap-1.5">
                <XCircle className="h-4 w-4" /> Reject Count
              </span>
            )}
          </Button>
        </div>
      </div>
    </Modal>
  );
};

