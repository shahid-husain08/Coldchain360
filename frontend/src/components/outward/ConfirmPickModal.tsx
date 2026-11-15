import React, { useState } from 'react';
import { useForm, useFieldArray } from 'react-hook-form';
import { CheckCircle2, AlertTriangle, Layers } from 'lucide-react';
import { Modal } from '../common/Modal';
import { Input } from '../common/Input';
import { Button } from '../common/Button';
import { ErrorAlert } from '../common/ErrorAlert';
import { OutwardDispatchResponse, ConfirmPickRequest } from '../../types/outward';
import { useConfirmDispatchPick } from '../../hooks/useOutward';
import { formatDecimal, addDecimals, compareDecimals } from '../../utils/decimal';

interface ConfirmPickModalProps {
  isOpen: boolean;
  onClose: () => void;
  dispatch: OutwardDispatchResponse;
  onSuccess?: () => void;
}

export const ConfirmPickModal: React.FC<ConfirmPickModalProps> = ({
  isOpen,
  onClose,
  dispatch,
  onSuccess,
}) => {
  const [backendError, setBackendError] = useState<string | null>(null);
  const confirmPickMutation = useConfirmDispatchPick();

  const {
    register,
    handleSubmit,
    control,
    reset,
    watch,
  } = useForm<ConfirmPickRequest>({
    defaultValues: {
      items: dispatch.items.map((item) => ({
        item_id: item.id,
        picked_quantity: String(item.allocated_quantity),
      })),
    },
  });

  const { fields } = useFieldArray({
    control,
    name: 'items',
  });

  // Reset values when modal opens
  React.useEffect(() => {
    if (isOpen) {
      setBackendError(null);
      reset({
        items: dispatch.items.map((item) => ({
          item_id: item.id,
          picked_quantity: String(item.allocated_quantity),
        })),
      });
    }
  }, [isOpen, dispatch, reset]);

  const watchedItems = watch('items') || [];
  const totalPicked = addDecimals(...watchedItems.map((i) => i.picked_quantity || '0'));
  const totalAllocated = addDecimals(...dispatch.items.map((i) => i.allocated_quantity));

  const onSubmit = async (data: ConfirmPickRequest) => {
    setBackendError(null);
    try {
      // Validate non-negative quantities
      for (const item of data.items) {
        if (!item.picked_quantity || compareDecimals(item.picked_quantity, '0') < 0) {
          setBackendError('Picked quantity cannot be negative.');
          return;
        }
      }

      await confirmPickMutation.mutateAsync({
        id: dispatch.id,
        data: {
          items: data.items.map((i) => ({
            item_id: i.item_id,
            picked_quantity: i.picked_quantity,
          })),
        },
      });

      onSuccess?.();
      onClose();
    } catch (err: unknown) {
      if (err && typeof err === 'object' && 'response' in err) {
        const axErr = err as { response?: { data?: { detail?: string } } };
        if (axErr.response?.data?.detail) {
          setBackendError(axErr.response.data.detail);
          return;
        }
      }
      setBackendError('Failed to confirm pick quantities. Please check inputs.');
    }
  };

  return (
    <Modal
      isOpen={isOpen}
      onClose={onClose}
      title={`Confirm Physical Pick Tallies for ${dispatch.dispatch_number}`}
      description="Record verified produce quantities pulled from storage slots to staging dock."
      maxWidth="lg"
    >
      <form onSubmit={handleSubmit(onSubmit)} className="space-y-5">
        {backendError && <ErrorAlert title="Pick Confirmation Error" message={backendError} />}

        {/* Short-Pick Invariant Rule */}
        <div className="p-3 bg-amber-50 border border-amber-200 rounded-lg flex items-start gap-2.5 text-xs text-amber-900">
          <AlertTriangle className="h-4 w-4 text-amber-600 shrink-0 mt-0.5" />
          <p>
            <strong>Short-Pick Inventory Invariant:</strong> Any unpicked quantity (Allocated minus Picked) is{' '}
            <strong>immediately released back to available stock</strong> and returned to remaining order line demand.
          </p>
        </div>

        {/* Pick Items List */}
        <div className="space-y-3">
          {fields.map((field, idx) => {
            const dispatchItem = dispatch.items.find((i) => i.id === field.item_id) || dispatch.items[idx];
            return (
              <div
                key={field.id}
                className="p-3.5 bg-slate-50 rounded-lg border border-slate-200 space-y-2 text-xs"
              >
                <div className="flex items-center justify-between">
                  <div className="flex items-center gap-2">
                    <Layers className="h-4 w-4 text-indigo-600" />
                    <span className="font-semibold text-slate-900">
                      Slot: <span className="font-mono">{dispatchItem?.storage_slot_code || 'Assigned Slot'}</span>
                    </span>
                    <span className="text-slate-400">|</span>
                    <span className="font-mono text-slate-600">{dispatchItem?.batch_number}</span>
                  </div>
                  <span className="text-slate-500">
                    Allocated:{' '}
                    <strong className="text-slate-900 font-mono">
                      {formatDecimal(dispatchItem?.allocated_quantity || 0)} {dispatch.unit}
                    </strong>
                  </span>
                </div>

                <div className="grid grid-cols-1 sm:grid-cols-2 gap-3 items-center pt-2 border-t border-slate-200/60">
                  <span className="text-slate-500">
                    {dispatchItem?.commodity} — {dispatchItem?.variety}
                  </span>
                  <Input
                    label="Verified Picked Quantity"
                    required
                    placeholder="e.g. 50.00"
                    {...register(`items.${idx}.picked_quantity`)}
                  />
                </div>
              </div>
            );
          })}
        </div>

        {/* Total Summary */}
        <div className="p-3 bg-white border border-slate-200 rounded-lg flex items-center justify-between text-xs">
          <span className="text-slate-600 font-medium">
            Total Picked / Total Allocated:
          </span>
          <span className="font-mono font-bold text-sm">
            <span className="text-indigo-700">{formatDecimal(totalPicked)}</span> /{' '}
            <span className="text-slate-500">{formatDecimal(totalAllocated)}</span> {dispatch.unit}
          </span>
        </div>

        {/* Actions */}
        <div className="flex items-center justify-end gap-3 pt-3 border-t border-slate-200">
          <Button type="button" variant="outline" onClick={onClose} disabled={confirmPickMutation.isPending}>
            Cancel
          </Button>
          <Button type="submit" isLoading={confirmPickMutation.isPending}>
            <CheckCircle2 className="h-4 w-4 mr-2" />
            Confirm Pick & Stage Stock
          </Button>
        </div>
      </form>
    </Modal>
  );
};

