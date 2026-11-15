import React, { useState } from 'react';
import { useForm, useFieldArray } from 'react-hook-form';
import { zodResolver } from '@hookform/resolvers/zod';
import { z } from 'zod';
import { RotateCcw, AlertTriangle } from 'lucide-react';
import { Modal } from '../common/Modal';
import { Input } from '../common/Input';
import { Select } from '../common/Select';
import { Button } from '../common/Button';
import { ErrorAlert } from '../common/ErrorAlert';
import { OutwardDispatchResponse, DispatchReturnCreate, ReturnCondition } from '../../types/outward';
import { useReturnToStock } from '../../hooks/useOutward';
import { isPositiveDecimal, formatDecimal } from '../../utils/decimal';

const returnItemSchema = z.object({
  dispatch_item_id: z.string().min(1),
  returned_quantity: z
    .string()
    .min(1, 'Quantity is required')
    .refine((val) => isPositiveDecimal(val), 'Quantity must be > 0'),
  condition: z.enum(['GOOD', 'QUARANTINE', 'DAMAGED'] as const),
  destination_slot_id: z.string().optional().or(z.literal('')),
});

const returnFormSchema = z.object({
  reason: z.string().min(10, 'Mandatory return reason must be at least 10 characters').max(500),
  items: z.array(returnItemSchema).min(1, 'At least one item must be returned'),
});

type ReturnFormData = z.infer<typeof returnFormSchema>;

interface ReturnToStockModalProps {
  isOpen: boolean;
  onClose: () => void;
  dispatch: OutwardDispatchResponse;
  onSuccess?: () => void;
}

export const ReturnToStockModal: React.FC<ReturnToStockModalProps> = ({
  isOpen,
  onClose,
  dispatch,
  onSuccess,
}) => {
  const [backendError, setBackendError] = useState<string | null>(null);
  const returnMutation = useReturnToStock();

  const eligibleItems = dispatch.items.filter((item) => {
    const returnable = item.remaining_returnable ?? item.dispatched_quantity;
    return Number(returnable) > 0;
  });

  const {
    register,
    handleSubmit,
    control,
    reset,
    formState: { errors },
  } = useForm<ReturnFormData>({
    resolver: zodResolver(returnFormSchema),
    defaultValues: {
      reason: '',
      items: eligibleItems.map((item) => ({
        dispatch_item_id: item.id,
        returned_quantity: String(item.remaining_returnable ?? item.dispatched_quantity),
        condition: 'GOOD',
        destination_slot_id: item.storage_slot_id || '',
      })),
    },
  });

  const { fields } = useFieldArray({
    control,
    name: 'items',
  });

  React.useEffect(() => {
    if (isOpen) {
      setBackendError(null);
      reset({
        reason: '',
        items: eligibleItems.map((item) => ({
          dispatch_item_id: item.id,
          returned_quantity: String(item.remaining_returnable ?? item.dispatched_quantity),
          condition: 'GOOD',
          destination_slot_id: item.storage_slot_id || '',
        })),
      });
    }
  }, [isOpen, dispatch, reset]);

  const onSubmit = async (data: ReturnFormData) => {
    setBackendError(null);
    try {
      const payload: DispatchReturnCreate = {
        reason: data.reason.trim(),
        items: data.items.map((i) => ({
          dispatch_item_id: i.dispatch_item_id,
          returned_quantity: i.returned_quantity,
          condition: i.condition as ReturnCondition,
          destination_slot_id: i.destination_slot_id || null,
        })),
      };

      await returnMutation.mutateAsync({
        id: dispatch.id,
        data: payload,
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
      setBackendError('Failed to process return to stock. Please verify return conditions.');
    }
  };

  return (
    <Modal
      isOpen={isOpen}
      onClose={onClose}
      title={`Pre-Departure Return to Stock for ${dispatch.dispatch_number}`}
      description="Return produce from staging dock back into storage slots before vehicle departure."
      maxWidth="lg"
    >
      <form onSubmit={handleSubmit(onSubmit)} className="space-y-4">
        {backendError && <ErrorAlert title="Return to Stock Error" message={backendError} />}

        {/* Warning Banner */}
        <div className="p-3 bg-amber-50 border border-amber-200 rounded-lg flex items-start gap-2.5 text-xs text-amber-900">
          <AlertTriangle className="h-4 w-4 text-amber-600 shrink-0 mt-0.5" />
          <div>
            <span className="font-bold block">Pre-Departure Return Policy</span>
            <p className="mt-0.5 leading-relaxed">
              Returns are permitted <strong>only prior to perimeter gate-out</strong>. GOOD stock is restored to original batches; QUARANTINE or DAMAGED produce generates child sub-batches with lineage tracking and compensating ledger movements.
            </p>
          </div>
        </div>

        <Input
          label="Mandatory Operational Reason for Return"
          required
          placeholder="e.g. Truck capacity exceeded / Customer modified delivery destination at loading dock (min 10 characters)"
          error={errors.reason?.message}
          {...register('reason')}
        />

        {/* Items List */}
        <div className="space-y-3">
          {fields.map((field, idx) => {
            const dispatchItem = dispatch.items.find((i) => i.id === field.dispatch_item_id) || dispatch.items[idx];
            const maxReturnable = dispatchItem?.remaining_returnable ?? dispatchItem?.dispatched_quantity ?? '0';

            return (
              <div
                key={field.id}
                className="p-3 bg-slate-50 rounded-lg border border-slate-200 space-y-2 text-xs"
              >
                <div className="flex items-center justify-between">
                  <span className="font-semibold text-slate-900">
                    {dispatchItem?.commodity} — {dispatchItem?.variety} ({dispatchItem?.batch_number})
                  </span>
                  <span className="text-slate-500">
                    Dispatched:{' '}
                    <strong className="text-slate-900 font-mono">
                      {formatDecimal(dispatchItem?.dispatched_quantity || 0)} {dispatch.unit}
                    </strong>
                  </span>
                </div>

                <div className="grid grid-cols-1 sm:grid-cols-2 gap-3 pt-2 border-t border-slate-200/60">
                  <Input
                    label={`Return Quantity (Max: ${formatDecimal(maxReturnable)})`}
                    required
                    placeholder="e.g. 50.00"
                    error={errors.items?.[idx]?.returned_quantity?.message}
                    {...register(`items.${idx}.returned_quantity`)}
                  />

                  <Select
                    label="Produce Condition"
                    required
                    options={[
                      { value: 'GOOD', label: 'Good (Restore to Batch)' },
                      { value: 'QUARANTINE', label: 'Quarantine (Create Sub-batch)' },
                      { value: 'DAMAGED', label: 'Damaged (Create Sub-batch)' },
                    ]}
                    error={errors.items?.[idx]?.condition?.message}
                    {...register(`items.${idx}.condition`)}
                  />
                </div>
              </div>
            );
          })}
        </div>

        {/* Actions */}
        <div className="flex items-center justify-end gap-3 pt-3 border-t border-slate-200">
          <Button type="button" variant="outline" onClick={onClose} disabled={returnMutation.isPending}>
            Cancel
          </Button>
          <Button type="submit" isLoading={returnMutation.isPending} variant="danger">
            <RotateCcw className="h-4 w-4 mr-2" />
            Process Return to Stock
          </Button>
        </div>
      </form>
    </Modal>
  );
};
