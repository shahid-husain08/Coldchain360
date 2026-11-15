import React, { useState, useMemo } from 'react';
import { useForm, useFieldArray } from 'react-hook-form';
import { zodResolver } from '@hookform/resolvers/zod';
import { z } from 'zod';
import { Truck, Sparkles, Layers, Info, Plus, Trash2 } from 'lucide-react';
import { Modal } from '../common/Modal';
import { Input } from '../common/Input';
import { Select } from '../common/Select';
import { Button } from '../common/Button';
import { ErrorAlert } from '../common/ErrorAlert';
import {
  OutwardOrderResponse,
  OutwardDispatchCreate,
} from '../../types/outward';
import { useCreateOutwardDispatch } from '../../hooks/useOutward';
import { useQuery } from '@tanstack/react-query';
import { apiClient } from '../../api/client';
import { BatchListResponse } from '../../types/inventory';
import { isPositiveDecimal, formatDecimal, addDecimals } from '../../utils/decimal';

const manualItemSchema = z.object({
  order_line_id: z.string().min(1, 'Please select an order line'),
  batch_id: z.string().min(1, 'Please select a produce batch'),
  storage_slot_id: z.string().min(1, 'Please select a source slot'),
  allocated_quantity: z
    .string()
    .min(1, 'Quantity is required')
    .refine((val) => isPositiveDecimal(val), 'Quantity must be greater than zero'),
});

const createDispatchSchema = z.object({
  unit: z.enum(['BAGS', 'CRATES', 'KG', 'QUINTAL', 'TONNE'] as const),
  vehicle_number: z.string().max(50).optional().or(z.literal('')),
  driver_name: z.string().max(100).optional().or(z.literal('')),
  driver_phone: z.string().max(20).optional().or(z.literal('')),
  transporter_name: z.string().max(100).optional().or(z.literal('')),
  remarks: z.string().optional().or(z.literal('')),
  auto_allocate_fifo: z.boolean().default(true),
  manual_items: z.array(manualItemSchema).optional(),
});

type CreateDispatchFormData = z.infer<typeof createDispatchSchema>;

interface CreateDispatchModalProps {
  isOpen: boolean;
  onClose: () => void;
  order: OutwardOrderResponse;
  onSuccess?: () => void;
}

export const CreateDispatchModal: React.FC<CreateDispatchModalProps> = ({
  isOpen,
  onClose,
  order,
  onSuccess,
}) => {
  const [backendError, setBackendError] = useState<string | null>(null);
  const [autoFifo, setAutoFifo] = useState(true);

  const createDispatchMutation = useCreateOutwardDispatch();

  // Query customer's active batches in the warehouse for manual allocation
  const { data: batchList } = useQuery<BatchListResponse>({
    queryKey: ['inventory', 'batches', { customer_id: order.customer_id, warehouse_id: order.warehouse_id, status: 'ACTIVE' }],
    queryFn: async () => {
      const res = await apiClient.get<BatchListResponse>('/api/v1/inventory/batches', {
        params: {
          customer_id: order.customer_id,
          warehouse_id: order.warehouse_id,
          status: 'ACTIVE',
          limit: 100,
        },
      });
      return res.data;
    },
    enabled: isOpen && !autoFifo,
  });

  const {
    register,
    handleSubmit,
    control,
    reset,
    setValue,
    watch,
    formState: { errors },
  } = useForm<CreateDispatchFormData>({
    resolver: zodResolver(createDispatchSchema),
    defaultValues: {
      unit: order.lines[0]?.unit || 'BAGS',
      vehicle_number: '',
      driver_name: '',
      driver_phone: '',
      transporter_name: '',
      remarks: '',
      auto_allocate_fifo: true,
      manual_items: [],
    },
  });

  const { fields, append, remove } = useFieldArray({
    control,
    name: 'manual_items',
  });

  // Reset form when modal closes
  React.useEffect(() => {
    if (!isOpen) {
      setBackendError(null);
      setAutoFifo(true);
      reset();
    } else {
      setValue('unit', order.lines[0]?.unit || 'BAGS');
    }
  }, [isOpen, order, reset, setValue]);

  const watchedManualItems = watch('manual_items') || [];
  const manualTotal = addDecimals(...watchedManualItems.map((i) => i.allocated_quantity || '0'));

  // Flatten available batch locations for manual picker
  const availableLocations = useMemo(() => {
    if (!batchList?.items) return [];
    return batchList.items.flatMap((batch) =>
      batch.locations.map((loc) => ({
        batchId: batch.id,
        batchNumber: batch.batch_number,
        commodity: batch.commodity,
        variety: batch.variety,
        grade: batch.grade,
        slotId: loc.storage_slot_id,
        slotCode: loc.storage_slot_code || loc.storage_slot_id.slice(0, 8),
        availableQty: loc.current_quantity,
        unit: loc.unit,
      }))
    );
  }, [batchList]);

  const onSubmit = async (data: CreateDispatchFormData) => {
    setBackendError(null);
    try {
      if (!autoFifo && (!data.manual_items || data.manual_items.length === 0)) {
        setBackendError('Please add at least one manual batch allocation item.');
        return;
      }

      const payload: OutwardDispatchCreate = {
        order_id: order.id,
        unit: data.unit,
        vehicle_number: data.vehicle_number?.trim() || null,
        driver_name: data.driver_name?.trim() || null,
        driver_phone: data.driver_phone?.trim() || null,
        transporter_name: data.transporter_name?.trim() || null,
        remarks: data.remarks?.trim() || null,
        auto_allocate_fifo: autoFifo,
        manual_items: autoFifo
          ? null
          : data.manual_items?.map((item) => ({
              order_line_id: item.order_line_id,
              batch_id: item.batch_id,
              storage_slot_id: item.storage_slot_id,
              allocated_quantity: item.allocated_quantity,
            })),
      };

      await createDispatchMutation.mutateAsync(payload);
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
      setBackendError('Failed to create dispatch. Please check stock availability and allocations.');
    }
  };

  return (
    <Modal
      isOpen={isOpen}
      onClose={onClose}
      title={`Create Outward Dispatch for Order ${order.order_number}`}
      description="Plan picking allocations and transport details to fulfill confirmed order demand."
      maxWidth="2xl"
    >
      <form onSubmit={handleSubmit(onSubmit)} className="space-y-6">
        {backendError && <ErrorAlert title="Dispatch Allocation Error" message={backendError} />}

        {/* Operational Invariant Card */}
        <div className="p-3 bg-amber-50 border border-amber-200 rounded-lg flex items-start gap-2.5 text-xs text-amber-900">
          <Info className="h-4 w-4 text-amber-600 shrink-0 mt-0.5" />
          <p>
            Creating a dispatch places a <strong>soft reservation</strong> on stock (decrementing Available-to-Pick). Physical inventory is{' '}
            <strong>NOT deducted</strong> until final manager authorization.
          </p>
        </div>

        {/* Unfulfilled Demand Summary */}
        <div className="bg-slate-50 p-4 rounded-lg border border-slate-200">
          <h3 className="text-xs font-semibold uppercase tracking-wider text-slate-700 mb-2">
            Confirmed Order Produce Lines to Fulfill
          </h3>
          <div className="divide-y divide-slate-200 text-xs">
            {order.lines.map((line) => {
              const remaining = Math.max(
                0,
                Number(line.requested_quantity) - Number(line.dispatched_quantity) - Number(line.allocated_quantity)
              );
              return (
                <div key={line.id} className="py-2 flex items-center justify-between">
                  <div>
                    <span className="font-semibold text-slate-900">
                      {line.commodity} — {line.variety}
                    </span>
                    {line.grade && <span className="text-slate-500 ml-1">({line.grade})</span>}
                  </div>
                  <div className="text-right">
                    <span className="text-slate-500 block">
                      Remaining Demand:{' '}
                      <strong className="text-indigo-700 font-mono">
                        {formatDecimal(remaining)} {line.unit}
                      </strong>
                    </span>
                  </div>
                </div>
              );
            })}
          </div>
        </div>

        {/* Allocation Strategy: Automatic FIFO vs Manual Batch Picking */}
        <div className="bg-slate-50 p-4 rounded-lg border border-slate-200 space-y-4">
          <h3 className="text-xs font-semibold uppercase tracking-wider text-slate-700">
            Stock Allocation Method
          </h3>

          <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
            <button
              type="button"
              onClick={() => {
                setAutoFifo(true);
                setValue('auto_allocate_fifo', true);
              }}
              className={`p-3 rounded-lg border text-left flex items-start gap-3 transition-colors ${
                autoFifo
                  ? 'border-indigo-600 bg-indigo-50/70 text-indigo-950'
                  : 'border-slate-200 bg-white text-slate-700 hover:bg-slate-50'
              }`}
            >
              <Sparkles className="h-5 w-5 text-indigo-600 shrink-0 mt-0.5" />
              <div>
                <span className="font-bold text-xs block">Automatic FIFO Allocation (Recommended)</span>
                <span className="text-[11px] text-slate-500 mt-0.5 block leading-relaxed">
                  Backend selects oldest available produce batches by received date under 3-level database locks.
                </span>
              </div>
            </button>

            <button
              type="button"
              onClick={() => {
                setAutoFifo(false);
                setValue('auto_allocate_fifo', false);
              }}
              className={`p-3 rounded-lg border text-left flex items-start gap-3 transition-colors ${
                !autoFifo
                  ? 'border-indigo-600 bg-indigo-50/70 text-indigo-950'
                  : 'border-slate-200 bg-white text-slate-700 hover:bg-slate-50'
              }`}
            >
              <Layers className="h-5 w-5 text-indigo-600 shrink-0 mt-0.5" />
              <div>
                <span className="font-bold text-xs block">Manual Batch & Slot Selection</span>
                <span className="text-[11px] text-slate-500 mt-0.5 block leading-relaxed">
                  Explicitly specify source batches and storage slots for custom lot fulfillment.
                </span>
              </div>
            </button>
          </div>

          {/* Manual Items Picker */}
          {!autoFifo && (
            <div className="space-y-3 pt-3 border-t border-slate-200">
              <div className="flex items-center justify-between">
                <span className="text-xs font-semibold text-slate-700">
                  Manual Pick Allocations ({fields.length})
                </span>
                <Button
                  type="button"
                  variant="outline"
                  size="sm"
                  onClick={() =>
                    append({
                      order_line_id: order.lines[0]?.id || '',
                      batch_id: '',
                      storage_slot_id: '',
                      allocated_quantity: '',
                    })
                  }
                >
                  <Plus className="h-3.5 w-3.5 mr-1" />
                  Add Pick Item
                </Button>
              </div>

              {fields.map((field, index) => (
                <div
                  key={field.id}
                  className="p-3 bg-white rounded-lg border border-slate-200 space-y-3 shadow-2xs"
                >
                  <div className="flex items-center justify-between pb-2 border-b border-slate-100">
                    <span className="text-xs font-bold text-slate-700">Pick Item #{index + 1}</span>
                    <button
                      type="button"
                      onClick={() => remove(index)}
                      className="text-rose-500 hover:text-rose-700 p-1"
                    >
                      <Trash2 className="h-3.5 w-3.5" />
                    </button>
                  </div>

                  <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                    <Select
                      label="Fulfilling Order Line"
                      required
                      options={order.lines.map((l) => ({
                        value: l.id,
                        label: `${l.commodity} — ${l.variety} (${l.grade || 'Standard'})`,
                      }))}
                      {...register(`manual_items.${index}.order_line_id`)}
                    />

                    <Select
                      label="Source Batch & Slot Location"
                      required
                      options={[
                        { value: '', label: 'Select source batch & slot...' },
                        ...availableLocations.map((loc) => ({
                          value: `${loc.batchId}|${loc.slotId}`,
                          label: `${loc.batchNumber} in Slot ${loc.slotCode} (${formatDecimal(loc.availableQty)} ${loc.unit} avail)`,
                        })),
                      ]}
                      onChange={(e) => {
                        const val = e.target.value;
                        if (val) {
                          const [batchId, slotId] = val.split('|');
                          setValue(`manual_items.${index}.batch_id`, batchId);
                          setValue(`manual_items.${index}.storage_slot_id`, slotId);
                        } else {
                          setValue(`manual_items.${index}.batch_id`, '');
                          setValue(`manual_items.${index}.storage_slot_id`, '');
                        }
                      }}
                    />
                  </div>

                  <Input
                    label="Allocated Quantity"
                    placeholder="e.g. 100.00"
                    required
                    error={errors.manual_items?.[index]?.allocated_quantity?.message}
                    {...register(`manual_items.${index}.allocated_quantity`)}
                  />
                </div>
              ))}

              <div className="p-2.5 bg-white border border-slate-200 rounded flex justify-between text-xs">
                <span className="text-slate-500 font-medium">Total Manually Allocated:</span>
                <span className="font-mono font-bold text-indigo-700">
                  {formatDecimal(manualTotal)} {order.lines[0]?.unit}
                </span>
              </div>
            </div>
          )}
        </div>

        {/* Transport & Driver Logistics (Optional at creation, required before authorization) */}
        <div className="bg-slate-50 p-4 rounded-lg border border-slate-200 space-y-3">
          <h3 className="text-xs font-semibold uppercase tracking-wider text-slate-700">
            Transport & Dock Logistics (Optional at Creation)
          </h3>
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
            <Input
              label="Vehicle Registration #"
              placeholder="e.g. MH-15-AB-5678"
              error={errors.vehicle_number?.message}
              {...register('vehicle_number')}
            />
            <Input
              label="Driver Name"
              placeholder="e.g. Santosh Gaikwad"
              error={errors.driver_name?.message}
              {...register('driver_name')}
            />
            <Input
              label="Driver Phone"
              placeholder="e.g. +91 98220 99887"
              error={errors.driver_phone?.message}
              {...register('driver_phone')}
            />
            <Input
              label="Transport Company"
              placeholder="e.g. Nashik Express Logistics"
              error={errors.transporter_name?.message}
              {...register('transporter_name')}
            />
          </div>

          <Input
            label="Dispatch Instructions / Remarks"
            placeholder="e.g. Palletized loading; seal truck rear door"
            error={errors.remarks?.message}
            {...register('remarks')}
          />
        </div>

        {/* Actions */}
        <div className="flex items-center justify-end gap-3 pt-3 border-t border-slate-200">
          <Button type="button" variant="outline" onClick={onClose} disabled={createDispatchMutation.isPending}>
            Cancel
          </Button>
          <Button type="submit" isLoading={createDispatchMutation.isPending}>
            <Truck className="h-4 w-4 mr-2" />
            Create Dispatch & Reserve Stock
          </Button>
        </div>
      </form>
    </Modal>
  );
};
