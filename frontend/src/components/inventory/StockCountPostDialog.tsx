import React, { useState } from 'react';
import {
  CheckCircle2,
  ShieldCheck,
} from 'lucide-react';
import { Modal } from '../common/Modal';
import { Button } from '../common/Button';
import { ErrorAlert } from '../common/ErrorAlert';
import { LoadingSpinner } from '../common/LoadingSpinner';
import { usePostStockCount } from '../../hooks/useInventory';
import { PhysicalStockCountResponse } from '../../types/inventory';
import { formatDecimal } from '../../utils/decimal';

export interface StockCountPostDialogProps {
  isOpen: boolean;
  onClose: () => void;
  count: PhysicalStockCountResponse | null;
  onSuccessPost?: () => void;
}

export const StockCountPostDialog: React.FC<StockCountPostDialogProps> = ({
  isOpen,
  onClose,
  count,
  onSuccessPost,
}) => {
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const postMutation = usePostStockCount();

  if (!count) return null;

  const varianceVal = parseFloat(String(count.variance_quantity));
  const isZeroVariance = Math.abs(varianceVal) < 0.0001;
  const isSurplus = varianceVal > 0;

  const handlePost = async () => {
    setErrorMsg(null);
    try {
      await postMutation.mutateAsync(count.id);
      if (onSuccessPost) {
        onSuccessPost();
      }
      onClose();
    } catch (err: unknown) {
      const response = (err as { response?: { status?: number; data?: { detail?: string } } })?.response;
      if (response?.status === 409) {
        setErrorMsg(
          'Stale Count Conflict: Physical inventory moved in this slot after the count snapshot was taken. Stale count rejected. Please perform a fresh physical recount.'
        );
      } else {
        setErrorMsg(
          response?.data?.detail ||
          (err as Error)?.message ||
          'Failed to post stock count reconciliation.'
        );
      }
    }
  };

  return (
    <Modal
      isOpen={isOpen}
      onClose={onClose}
      title="Reconcile & Post Physical Count"
      maxWidth="md"
    >
      <div className="space-y-4">
        {errorMsg && <ErrorAlert message={errorMsg} />}

        {/* Audit Header Banner */}
        <div className="bg-slate-50 border border-slate-200 rounded-lg p-3.5">
          <div className="flex items-center justify-between">
            <span className="text-xs font-semibold text-slate-500">Audit Count Reference</span>
            <span className="font-mono text-xs font-bold text-slate-900 bg-white border border-slate-200 px-2 py-0.5 rounded">
              {count.count_number}
            </span>
          </div>
          <div className="mt-2 text-xs text-slate-700">
            <span className="font-semibold">{count.warehouse_name || 'Warehouse'}</span> &bull; Slot{' '}
            <span className="font-mono font-semibold">{count.storage_slot_code}</span> &bull; Batch{' '}
            <span className="font-mono font-semibold">{count.batch_number}</span>
          </div>
          <div className="text-xs text-slate-500 mt-0.5">
            {count.commodity} {count.variety ? `(${count.variety})` : ''}
          </div>
        </div>

        {/* Quantity Comparison Breakdown */}
        <div className="border border-slate-200 rounded-lg overflow-hidden text-xs">
          <div className="grid grid-cols-3 bg-slate-100 p-2.5 font-semibold text-slate-600 border-b border-slate-200">
            <div>Expected System</div>
            <div>Counted Observed</div>
            <div className="text-right">Reconciliation Delta</div>
          </div>
          <div className="grid grid-cols-3 p-3 items-center">
            <div className="font-mono text-slate-800">
              {formatDecimal(count.expected_quantity)} {count.unit}
            </div>
            <div className="font-mono font-bold text-slate-900">
              {formatDecimal(count.counted_quantity)} {count.unit}
            </div>
            <div
              className={`font-mono font-bold text-right text-sm ${
                isZeroVariance
                  ? 'text-slate-700'
                  : isSurplus
                  ? 'text-blue-700'
                  : 'text-rose-700'
              }`}
            >
              {isSurplus ? '+' : ''}
              {formatDecimal(count.variance_quantity)} {count.unit}
            </div>
          </div>
        </div>

        {/* Audit Reason */}
        {count.discrepancy_reason && (
          <div className="text-xs bg-amber-50 border border-amber-200 rounded-lg p-2.5">
            <span className="font-semibold text-amber-900 block">Operator Audit Reason:</span>
            <span className="text-amber-800 italic">&ldquo;{count.discrepancy_reason}&rdquo;</span>
          </div>
        )}

        {/* Ledger & Concurrency Warning */}
        <div className="bg-sky-50 border border-sky-200 rounded-lg p-3 flex items-start gap-2.5 text-xs text-sky-900">
          <ShieldCheck className="h-5 w-5 text-sky-700 flex-shrink-0 mt-0.5" />
          <div className="space-y-1">
            <p className="font-semibold">Authoritative Ledger Reconciliation</p>
            <p className="text-[11px] leading-relaxed text-sky-800">
              Posting updates the authoritative slot and batch balance by{' '}
              <span className="font-mono font-semibold">
                {isSurplus ? '+' : ''}
                {formatDecimal(count.variance_quantity)} {count.unit}
              </span>{' '}
              and writes an immutable <span className="font-semibold">ADJUSTMENT</span> record to the stock movement ledger.
            </p>
            <p className="text-[10px] text-sky-700">
              Backend validates that physical inventory has not moved since this count snapshot.
            </p>
          </div>
        </div>

        {/* Controls */}
        <div className="flex justify-end gap-3 pt-3 border-t border-slate-200">
          <Button variant="outline" onClick={onClose} disabled={postMutation.isPending}>
            Cancel
          </Button>
          <Button
            variant="primary"
            onClick={handlePost}
            disabled={postMutation.isPending}
          >
            {postMutation.isPending ? (
              <span className="flex items-center gap-2">
                <LoadingSpinner size="sm" /> Posting...
              </span>
            ) : (
              <span className="flex items-center gap-1.5">
                <CheckCircle2 className="h-4 w-4" /> Approve & Reconcile Stock
              </span>
            )}
          </Button>
        </div>
      </div>
    </Modal>
  );
};

