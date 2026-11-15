import React, { useState } from 'react';
import { useForm, useFieldArray } from 'react-hook-form';
import { zodResolver } from '@hookform/resolvers/zod';
import { z } from 'zod';
import { Plus, Trash2, AlertCircle, FileText, Info } from 'lucide-react';
import { Modal } from '../common/Modal';
import { Input } from '../common/Input';
import { Select } from '../common/Select';
import { Button } from '../common/Button';
import { ErrorAlert } from '../common/ErrorAlert';
import { CapacityUnit } from '../../types/warehouse';
import { OutwardOrderCreate } from '../../types/outward';
import { useCustomers } from '../../hooks/useCustomers';
import { useWarehouses } from '../../hooks/useWarehouses';
import { useCreateOutwardOrder } from '../../hooks/useOutward';
import { isPositiveDecimal, formatDecimal, addDecimals } from '../../utils/decimal';

const capacityUnitOptions: { value: CapacityUnit; label: string }[] = [
  { value: 'BAGS', label: 'Bags' },
  { value: 'CRATES', label: 'Crates' },
  { value: 'KG', label: 'Kilograms (KG)' },
  { value: 'QUINTAL', label: 'Quintals' },
  { value: 'TONNE', label: 'Metric Tonnes' },
];

const orderLineSchema = z.object({
  commodity: z.string().min(1, 'Commodity is required').max(100),
  variety: z.string().min(1, 'Variety is required').max(100),
  grade: z.string().max(100).optional().or(z.literal('')),
  requested_quantity: z
    .string()
    .min(1, 'Quantity is required')
    .refine((val) => isPositiveDecimal(val), 'Quantity must be greater than zero'),
  unit: z.enum(['BAGS', 'CRATES', 'KG', 'QUINTAL', 'TONNE'] as const),
});

const outwardOrderSchema = z.object({
  customer_id: z.string().min(1, 'Please select a customer'),
  warehouse_id: z.string().min(1, 'Please select a warehouse facility'),
  order_date: z.string().optional().or(z.literal('')),
  requested_dispatch_date: z.string().optional().or(z.literal('')),
  notes: z.string().optional().or(z.literal('')),
  lines: z.array(orderLineSchema).min(1, 'At least one produce request line is required'),
});

type OutwardOrderFormData = z.infer<typeof outwardOrderSchema>;

interface OutwardOrderFormModalProps {
  isOpen: boolean;
  onClose: () => void;
  onSuccess?: () => void;
}

export const OutwardOrderFormModal: React.FC<OutwardOrderFormModalProps> = ({
  isOpen,
  onClose,
  onSuccess,
}) => {
  const [backendError, setBackendError] = useState<string | null>(null);

  // Fetch Master Data
  const { data: customerListResponse } = useCustomers({ limit: 100 });
  const { data: warehouses } = useWarehouses(true);

  const createOrderMutation = useCreateOutwardOrder();

  const {
    register,
    handleSubmit,
    control,
    reset,
    watch,
    formState: { errors },
  } = useForm<OutwardOrderFormData>({
    resolver: zodResolver(outwardOrderSchema),
    defaultValues: {
      customer_id: '',
      warehouse_id: '',
      order_date: new Date().toISOString().split('T')[0],
      requested_dispatch_date: '',
      notes: '',
      lines: [
        {
          commodity: '',
          variety: '',
          grade: '',
          requested_quantity: '',
          unit: 'BAGS',
        },
      ],
    },
  });

  const { fields, append, remove } = useFieldArray({
    control,
    name: 'lines',
  });

  const watchedLines = watch('lines') || [];
  const totalContainers = addDecimals(...watchedLines.map((l) => l.requested_quantity || '0'));
  const distinctUnits = Array.from(new Set(watchedLines.map((l) => l.unit))).join(', ');

  // Reset form when modal closes
  React.useEffect(() => {
    if (!isOpen) {
      setBackendError(null);
      reset();
    }
  }, [isOpen, reset]);

  const onSubmit = async (data: OutwardOrderFormData) => {
    setBackendError(null);
    try {
      const payload: OutwardOrderCreate = {
        customer_id: data.customer_id,
        warehouse_id: data.warehouse_id,
        order_date: data.order_date || null,
        requested_dispatch_date: data.requested_dispatch_date || null,
        notes: data.notes?.trim() || null,
        lines: data.lines.map((l) => ({
          commodity: l.commodity.trim(),
          variety: l.variety.trim(),
          grade: l.grade?.trim() || null,
          requested_quantity: l.requested_quantity,
          unit: l.unit,
        })),
      };

      await createOrderMutation.mutateAsync(payload);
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
      setBackendError('Failed to create outward order. Please check all line items.');
    }
  };

  return (
    <Modal
      isOpen={isOpen}
      onClose={onClose}
      title="Create Customer Outward Order"
      description="Record a customer request to withdraw stored produce from the cold warehouse."
      maxWidth="2xl"
    >
      <form onSubmit={handleSubmit(onSubmit)} className="space-y-6">
        {backendError && <ErrorAlert title="Order Creation Error" message={backendError} />}

        {/* Operational Invariant Notice */}
        <div className="p-3 bg-indigo-50 border border-indigo-200 rounded-lg flex items-start gap-2.5 text-xs text-indigo-900">
          <Info className="h-4 w-4 text-indigo-600 shrink-0 mt-0.5" />
          <p>
            An <strong>Outward Order</strong> represents a commercial withdrawal request. It does{' '}
            <strong>NOT</strong> deduct physical inventory. Physical stock is deducted only upon subsequent dispatch picking and manager authorization.
          </p>
        </div>

        {/* Customer & Facility Information */}
        <div className="bg-slate-50 p-4 rounded-lg border border-slate-200">
          <h3 className="text-xs font-semibold uppercase tracking-wider text-slate-700 mb-3">
            Customer & Warehouse Facility
          </h3>
          <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
            <Select
              label="Requesting Customer"
              required
              error={errors.customer_id?.message}
              options={[
                { value: '', label: 'Select customer...' },
                ...(customerListResponse?.items.map((c) => ({
                  value: c.id,
                  label: `${c.name} (${c.code || c.customer_type})`,
                })) || []),
              ]}
              {...register('customer_id')}
            />

            <Select
              label="Fulfillment Warehouse"
              required
              error={errors.warehouse_id?.message}
              options={[
                { value: '', label: 'Select warehouse...' },
                ...(warehouses?.map((w) => ({
                  value: w.id,
                  label: `${w.name} (${w.code})`,
                })) || []),
              ]}
              {...register('warehouse_id')}
            />
          </div>

          <div className="grid grid-cols-1 md:grid-cols-2 gap-4 mt-4">
            <Input
              type="date"
              label="Order Date"
              error={errors.order_date?.message}
              {...register('order_date')}
            />

            <Input
              type="date"
              label="Requested Dispatch Date"
              placeholder="YYYY-MM-DD"
              error={errors.requested_dispatch_date?.message}
              {...register('requested_dispatch_date')}
            />
          </div>

          <div className="mt-4">
            <Input
              label="Delivery / Pickup Instructions"
              placeholder="e.g. Bring covered transport truck; contact driver prior to gate arrival"
              error={errors.notes?.message}
              {...register('notes')}
            />
          </div>
        </div>

        {/* Multi-Line Produce Requests */}
        <div className="bg-slate-50 p-4 rounded-lg border border-slate-200 space-y-4">
          <div className="flex items-center justify-between">
            <div>
              <h3 className="text-xs font-semibold uppercase tracking-wider text-slate-700">
                Requested Produce Lines ({fields.length})
              </h3>
              <p className="text-[11px] text-slate-500">
                Itemize commodities, varieties, and withdrawal quantities.
              </p>
            </div>
            <Button
              type="button"
              variant="outline"
              size="sm"
              onClick={() =>
                append({
                  commodity: '',
                  variety: '',
                  grade: '',
                  requested_quantity: '',
                  unit: 'BAGS',
                })
              }
            >
              <Plus className="h-3.5 w-3.5 mr-1" />
              Add Line
            </Button>
          </div>

          {errors.lines?.root && (
            <div className="p-2.5 bg-rose-50 border border-rose-200 rounded text-xs text-rose-700 flex items-center gap-1.5">
              <AlertCircle className="h-4 w-4 shrink-0" />
              <span>{errors.lines.root.message}</span>
            </div>
          )}

          <div className="space-y-3">
            {fields.map((field, index) => (
              <div
                key={field.id}
                className="p-3 bg-white rounded-lg border border-slate-200 space-y-3 shadow-2xs"
              >
                <div className="flex items-center justify-between pb-2 border-b border-slate-100">
                  <span className="text-xs font-bold text-slate-700 font-mono">Line #{index + 1}</span>
                  {fields.length > 1 && (
                    <button
                      type="button"
                      onClick={() => remove(index)}
                      className="text-rose-500 hover:text-rose-700 transition-colors p-1"
                      title="Remove line"
                    >
                      <Trash2 className="h-4 w-4" />
                    </button>
                  )}
                </div>

                <div className="grid grid-cols-1 sm:grid-cols-3 gap-3">
                  <Input
                    label="Commodity"
                    placeholder="e.g. Potato"
                    required
                    error={errors.lines?.[index]?.commodity?.message}
                    {...register(`lines.${index}.commodity`)}
                  />
                  <Input
                    label="Variety"
                    placeholder="e.g. Kufri Jyoti"
                    required
                    error={errors.lines?.[index]?.variety?.message}
                    {...register(`lines.${index}.variety`)}
                  />
                  <Input
                    label="Grade / Quality"
                    placeholder="e.g. Grade A, Seed"
                    error={errors.lines?.[index]?.grade?.message}
                    {...register(`lines.${index}.grade`)}
                  />
                </div>

                <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                  <Input
                    label="Requested Quantity"
                    placeholder="e.g. 250.00"
                    required
                    error={errors.lines?.[index]?.requested_quantity?.message}
                    {...register(`lines.${index}.requested_quantity`)}
                  />
                  <Select
                    label="Packaging Unit"
                    required
                    options={capacityUnitOptions}
                    error={errors.lines?.[index]?.unit?.message}
                    {...register(`lines.${index}.unit`)}
                  />
                </div>
              </div>
            ))}
          </div>

          {/* Tally Summary Strip */}
          <div className="p-3 bg-white border border-slate-200 rounded-lg flex items-center justify-between text-xs">
            <span className="text-slate-600 font-medium">Total Requested Containers:</span>
            <span className="font-mono font-bold text-indigo-700 text-sm">
              {formatDecimal(totalContainers)} <span className="font-sans text-xs">{distinctUnits}</span>
            </span>
          </div>
        </div>

        {/* Actions */}
        <div className="flex items-center justify-end gap-3 pt-3 border-t border-slate-200">
          <Button type="button" variant="outline" onClick={onClose} disabled={createOrderMutation.isPending}>
            Cancel
          </Button>
          <Button type="submit" isLoading={createOrderMutation.isPending}>
            <FileText className="h-4 w-4 mr-2" />
            Create Outward Order
          </Button>
        </div>
      </form>
    </Modal>
  );
};

