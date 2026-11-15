import React, { useState, useEffect, useMemo } from 'react';
import { useForm, useFieldArray, useWatch } from 'react-hook-form';
import { zodResolver } from '@hookform/resolvers/zod';
import { z } from 'zod';
import { Modal } from '../common/Modal';
import { Input } from '../common/Input';
import { Select } from '../common/Select';
import { Button } from '../common/Button';
import { ErrorAlert } from '../common/ErrorAlert';
import { CapacityUnit, StorageSlotTree } from '../../types/warehouse';
import {
  GoodsReceiptCreate,
  GoodsReceiptUpdate,
  GoodsReceiptResponse,
  GoodsReceiptLineCreate,
} from '../../types/goodsReceipt';
import { useCustomers } from '../../hooks/useCustomers';
import { useWarehouses, useWarehouseTree } from '../../hooks/useWarehouses';
import { useBookings, useBooking } from '../../hooks/useBookings';
import { useCreateGoodsReceipt, useUpdateGoodsReceipt } from '../../hooks/useGoodsReceipts';
import {
  subtractDecimals,
  compareDecimals,
  isPositiveDecimal,
  isValidDecimal,
  formatDecimal,
} from '../../utils/decimal';

const capacityUnitOptions: { value: CapacityUnit; label: string }[] = [
  { value: 'BAGS', label: 'Bags' },
  { value: 'CRATES', label: 'Crates' },
  { value: 'KG', label: 'Kilograms (KG)' },
  { value: 'QUINTAL', label: 'Quintals' },
  { value: 'TONNE', label: 'Metric Tonnes' },
];

const grnLineSchema = z.object({
  commodity: z.string().min(1, 'Commodity name is required').max(100),
  variety: z.string().min(1, 'Variety is required').max(100),
  grade: z.string().min(1, 'Grade is required (e.g. Grade A, Seed, Mini)').max(100),
  quantity: z
    .string()
    .min(1, 'Quantity is required')
    .refine((val) => isPositiveDecimal(val), 'Quantity must be greater than zero'),
  unit: z.enum(['BAGS', 'CRATES', 'KG', 'QUINTAL', 'TONNE'] as const),
  storage_slot_id: z.string().min(1, 'Please select a destination storage slot'),
  booking_allocation_id: z.string().optional().or(z.literal('')),
  remarks: z.string().max(500).optional().or(z.literal('')),
});

const grnFormSchema = z.object({
  customer_id: z.string().min(1, 'Please select a delivering customer'),
  warehouse_id: z.string().min(1, 'Please select a warehouse facility'),
  booking_id: z.string().optional().or(z.literal('')),
  vehicle_number: z.string().min(1, 'Vehicle registration number is required').max(50),
  driver_name: z.string().max(100).optional().or(z.literal('')),
  weighbridge_slip_number: z.string().max(50).optional().or(z.literal('')),
  gross_weight: z
    .string()
    .min(1, 'Gross weight is required')
    .refine((val) => isValidDecimal(val) && compareDecimals(val, '0') >= 0, 'Gross weight must be >= 0'),
  tare_weight: z
    .string()
    .min(1, 'Tare weight is required')
    .refine((val) => isValidDecimal(val) && compareDecimals(val, '0') >= 0, 'Tare weight must be >= 0'),
  weight_unit: z.string().min(1).default('KG'),
  notes: z.string().optional().or(z.literal('')),
  lines: z.array(grnLineSchema).min(1, 'At least one produce tally line is required'),
});

type GRNFormData = z.infer<typeof grnFormSchema>;

interface GoodsReceiptFormModalProps {
  isOpen: boolean;
  onClose: () => void;
  onSuccess?: () => void;
  initialReceipt?: GoodsReceiptResponse | null;
}

export const GoodsReceiptFormModal: React.FC<GoodsReceiptFormModalProps> = ({
  isOpen,
  onClose,
  onSuccess,
  initialReceipt,
}) => {
  const isEditing = Boolean(initialReceipt);
  const [backendError, setBackendError] = useState<string | null>(null);

  // Master Data
  const { data: customerListResponse } = useCustomers({ limit: 100 });
  const { data: warehouses } = useWarehouses(true);

  const {
    register,
    handleSubmit,
    control,
    reset,
    setValue,
    formState: { errors },
  } = useForm<GRNFormData>({
    resolver: zodResolver(grnFormSchema),
    defaultValues: {
      customer_id: '',
      warehouse_id: '',
      booking_id: '',
      vehicle_number: '',
      driver_name: '',
      weighbridge_slip_number: '',
      gross_weight: '',
      tare_weight: '',
      weight_unit: 'KG',
      notes: '',
      lines: [
        {
          commodity: '',
          variety: '',
          grade: 'Grade A',
          quantity: '',
          unit: 'BAGS',
          storage_slot_id: '',
          booking_allocation_id: '',
          remarks: '',
        },
      ],
    },
  });

  const { fields, append, remove } = useFieldArray({
    control,
    name: 'lines',
  });

  // Watch critical reactive form values
  const watchedCustomerId = useWatch({ control, name: 'customer_id' });
  const watchedWarehouseId = useWatch({ control, name: 'warehouse_id' });
  const watchedBookingId = useWatch({ control, name: 'booking_id' });
  const watchedGrossWeight = useWatch({ control, name: 'gross_weight' });
  const watchedTareWeight = useWatch({ control, name: 'tare_weight' });
  const watchedLines = useWatch({ control, name: 'lines' }) || [];

  // Fetch linked booking if selected
  const { data: linkedBooking } = useBooking(watchedBookingId || '');

  // Fetch target warehouse tree for storage slot options
  const { data: warehouseTree, isLoading: isLoadingTree } = useWarehouseTree(watchedWarehouseId || '');

  // Fetch available bookings for selected customer and warehouse
  const { data: eligibleBookingsResponse } = useBookings(
    watchedCustomerId && watchedWarehouseId
      ? {
          customer_id: watchedCustomerId,
          warehouse_id: watchedWarehouseId,
          status: 'CONFIRMED',
          limit: 50,
        }
      : undefined
  );

  const createGRNMutation = useCreateGoodsReceipt();
  const updateGRNMutation = useUpdateGoodsReceipt();

  // Reset form when modal opens or closes
  useEffect(() => {
    if (!isOpen) {
      setBackendError(null);
      reset();
    } else if (initialReceipt) {
      setBackendError(null);
      reset({
        customer_id: initialReceipt.customer_id,
        warehouse_id: initialReceipt.warehouse_id || '',
        booking_id: initialReceipt.booking_id || '',
        vehicle_number: initialReceipt.vehicle_number,
        driver_name: initialReceipt.driver_name || '',
        weighbridge_slip_number: initialReceipt.weighbridge_slip_number || '',
        gross_weight: String(initialReceipt.gross_weight),
        tare_weight: String(initialReceipt.tare_weight),
        weight_unit: initialReceipt.weight_unit || 'KG',
        notes: initialReceipt.notes || '',
        lines: initialReceipt.lines.map((l) => ({
          commodity: l.commodity,
          variety: l.variety,
          grade: l.grade,
          quantity: String(l.quantity),
          unit: l.unit,
          storage_slot_id: l.storage_slot_id || '',
          booking_allocation_id: l.booking_allocation_id || '',
          remarks: l.remarks || '',
        })),
      });
    }
  }, [isOpen, initialReceipt, reset]);

  // Autofill lines from linked booking when selected
  useEffect(() => {
    if (linkedBooking && !isEditing) {
      if (linkedBooking.commodity) {
        setValue('lines.0.commodity', linkedBooking.commodity);
      }
      if (linkedBooking.variety) {
        setValue('lines.0.variety', linkedBooking.variety);
      }
      if (linkedBooking.capacity_unit) {
        setValue('lines.0.unit', linkedBooking.capacity_unit);
      }
    }
  }, [linkedBooking, isEditing, setValue]);

  // Derived Net Weight Calculation
  const derivedNetWeight = useMemo(() => {
    if (!isValidDecimal(watchedGrossWeight) || !isValidDecimal(watchedTareWeight)) {
      return '0.00';
    }
    return subtractDecimals(watchedGrossWeight, watchedTareWeight);
  }, [watchedGrossWeight, watchedTareWeight]);

  const isGrossGteTare = useMemo(() => {
    if (!isValidDecimal(watchedGrossWeight) || !isValidDecimal(watchedTareWeight)) {
      return true;
    }
    return compareDecimals(watchedGrossWeight, watchedTareWeight) >= 0;
  }, [watchedGrossWeight, watchedTareWeight]);

  // Flatten storage slots from warehouse tree
  const allSlots = useMemo(() => {
    if (!warehouseTree?.chambers) return [];
    const list: (StorageSlotTree & { chamberName: string; floorName: string; isOperational: boolean })[] = [];
    for (const chamber of warehouseTree.chambers) {
      for (const floor of chamber.floors) {
        for (const slot of floor.slots) {
          list.push({
            ...slot,
            chamberName: chamber.name,
            floorName: floor.name,
            isOperational: slot.status !== 'MAINTENANCE' && slot.status !== 'INACTIVE',
          });
        }
      }
    }
    return list;
  }, [warehouseTree]);

  // Customer & Warehouse select options
  const customerOptions = useMemo(() => {
    return [
      { value: '', label: 'Select delivering customer...' },
      ...(customerListResponse?.items || []).map((c) => ({
        value: c.id,
        label: `${c.name} (${c.customer_type}${c.code ? ` - ${c.code}` : ''})`,
      })),
    ];
  }, [customerListResponse]);

  const warehouseOptions = useMemo(() => {
    return [
      { value: '', label: 'Select destination warehouse...' },
      ...(warehouses || []).map((w) => ({
        value: w.id,
        label: `${w.name} (${w.code})`,
      })),
    ];
  }, [warehouses]);

  const bookingOptions = useMemo(() => {
    const items = eligibleBookingsResponse?.items || [];
    return [
      { value: '', label: 'None (Walk-in Receipt without Booking)' },
      ...items.map((b) => ({
        value: b.id,
        label: `${b.booking_number} — ${b.commodity} (${formatDecimal(b.requested_quantity)} ${b.capacity_unit})`,
      })),
    ];
  }, [eligibleBookingsResponse]);

  // Submit Handler
  const onSubmit = async (data: GRNFormData) => {
    setBackendError(null);

    // Validate gross >= tare
    if (compareDecimals(data.gross_weight, data.tare_weight) < 0) {
      setBackendError(`Gross weight (${data.gross_weight}) cannot be less than tare weight (${data.tare_weight}).`);
      return;
    }

    const linePayloads: GoodsReceiptLineCreate[] = data.lines.map((l) => ({
      commodity: l.commodity.trim(),
      variety: l.variety.trim(),
      grade: l.grade.trim(),
      quantity: l.quantity,
      unit: l.unit,
      storage_slot_id: l.storage_slot_id,
      booking_allocation_id: l.booking_allocation_id || null,
      remarks: l.remarks?.trim() || null,
    }));

    try {
      if (isEditing && initialReceipt) {
        const updatePayload: GoodsReceiptUpdate = {
          vehicle_number: data.vehicle_number.trim(),
          driver_name: data.driver_name?.trim() || null,
          weighbridge_slip_number: data.weighbridge_slip_number?.trim() || null,
          gross_weight: data.gross_weight,
          tare_weight: data.tare_weight,
          notes: data.notes?.trim() || null,
          lines: linePayloads,
        };
        await updateGRNMutation.mutateAsync({ id: initialReceipt.id, data: updatePayload });
      } else {
        const createPayload: GoodsReceiptCreate = {
          customer_id: data.customer_id,
          warehouse_id: data.warehouse_id,
          booking_id: data.booking_id || null,
          vehicle_number: data.vehicle_number.trim(),
          driver_name: data.driver_name?.trim() || null,
          weighbridge_slip_number: data.weighbridge_slip_number?.trim() || null,
          gross_weight: data.gross_weight,
          tare_weight: data.tare_weight,
          weight_unit: data.weight_unit,
          notes: data.notes?.trim() || null,
          lines: linePayloads,
        };
        await createGRNMutation.mutateAsync(createPayload);
      }
      onSuccess?.();
      onClose();
    } catch (err: unknown) {
      if (err && typeof err === 'object' && 'response' in err) {
        const axErr = err as { response?: { status?: number; data?: { detail?: string } } };
        const detail = axErr.response?.data?.detail;
        if (detail) {
          setBackendError(detail);
          return;
        }
      }
      setBackendError('Failed to save Goods Receipt. Please verify weighbridge readings and slot capacity.');
    }
  };

  const isPending = createGRNMutation.isPending || updateGRNMutation.isPending;

  return (
    <Modal
      isOpen={isOpen}
      onClose={onClose}
      title={isEditing ? `Edit Draft Goods Receipt ${initialReceipt?.grn_number}` : 'Record Inward Goods Receipt Note (GRN)'}
      description="Dock truck arrival, weighbridge scale entry, and produce putaway tally. Physical stock is created only upon manager approval."
      maxWidth="2xl"
    >
      <form id="grn-form" onSubmit={handleSubmit(onSubmit)} className="space-y-6">
        {backendError && <ErrorAlert title="GRN Submission Error" message={backendError} />}

        {/* Section 1: Customer & Warehouse Facility */}
        <div className="bg-slate-50 p-4 rounded-lg border border-slate-200">
          <h3 className="text-xs font-semibold uppercase tracking-wider text-slate-700 mb-3">
            Delivering Customer & Destination Facility
          </h3>
          <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
            <Select
              label="Delivering Customer"
              required
              options={customerOptions}
              disabled={isEditing}
              error={errors.customer_id?.message}
              {...register('customer_id')}
            />
            <Select
              label="Destination Warehouse"
              required
              options={warehouseOptions}
              disabled={isEditing}
              error={errors.warehouse_id?.message}
              {...register('warehouse_id')}
            />
          </div>

          <div className="mt-4">
            <Select
              label="Linked Storage Space Booking"
              options={bookingOptions}
              disabled={isEditing || !watchedCustomerId || !watchedWarehouseId}
              helperText={
                !watchedCustomerId || !watchedWarehouseId
                  ? 'Select customer and warehouse to view confirmed bookings'
                  : 'Optional. Link to fulfill an advance space reservation hold.'
              }
              error={errors.booking_id?.message}
              {...register('booking_id')}
            />
          </div>
        </div>

        {/* Section 2: Vehicle & Driver Information */}
        <div className="bg-slate-50 p-4 rounded-lg border border-slate-200">
          <h3 className="text-xs font-semibold uppercase tracking-wider text-slate-700 mb-3">
            Transport Vehicle & Driver Intake
          </h3>
          <div className="grid grid-cols-1 md:grid-cols-3 gap-4">
            <Input
              label="Vehicle Registration #"
              placeholder="e.g. MH-15-AB-1234"
              required
              error={errors.vehicle_number?.message}
              {...register('vehicle_number')}
            />
            <Input
              label="Driver Name"
              placeholder="e.g. Ramesh Patil"
              error={errors.driver_name?.message}
              {...register('driver_name')}
            />
            <Input
              label="Weighbridge Slip #"
              placeholder="e.g. WB-2026-9812"
              error={errors.weighbridge_slip_number?.message}
              {...register('weighbridge_slip_number')}
            />
          </div>
        </div>

        {/* Section 3: Weighbridge Scale Readings */}
        <div className="bg-slate-50 p-4 rounded-lg border border-slate-200">
          <h3 className="text-xs font-semibold uppercase tracking-wider text-slate-700 mb-3">
            Dock Weighbridge Scale Figures
          </h3>
          <div className="grid grid-cols-1 md:grid-cols-3 gap-4">
            <Input
              label="Gross Weight (Entry)"
              placeholder="e.g. 15400.00"
              required
              error={errors.gross_weight?.message}
              helperText="Full vehicle weight on entry"
              {...register('gross_weight')}
            />
            <Input
              label="Tare Weight (Exit)"
              placeholder="e.g. 5200.00"
              required
              error={errors.tare_weight?.message}
              helperText="Empty vehicle weight on exit"
              {...register('tare_weight')}
            />
            <div className="p-3 bg-indigo-50 border border-indigo-200 rounded-lg flex flex-col justify-center text-center">
              <span className="text-[11px] font-semibold text-indigo-900 uppercase tracking-wider block">
                Derived Net Weight
              </span>
              <span className="text-base font-bold text-indigo-700 font-mono mt-0.5">
                {formatDecimal(derivedNetWeight)} <span className="text-xs font-sans">KG</span>
              </span>
              {!isGrossGteTare && (
                <span className="text-[11px] text-rose-600 font-medium mt-1">
                  ⚠ Gross must be &ge; Tare
                </span>
              )}
            </div>
          </div>
        </div>

        {/* Section 4: Produce Receipt Putaway Lines */}
        <div className="bg-slate-50 p-4 rounded-lg border border-slate-200">
          <div className="flex justify-between items-center mb-3">
            <div>
              <h3 className="text-xs font-semibold uppercase tracking-wider text-slate-700">
                Produce Tally Putaway Lines
              </h3>
              <p className="text-xs text-slate-500">
                Record physical commodity containers and assign destination storage slots.
              </p>
            </div>
            <Button
              type="button"
              variant="outline"
              size="sm"
              disabled={!watchedWarehouseId || isLoadingTree}
              onClick={() =>
                append({
                  commodity: linkedBooking?.commodity || '',
                  variety: linkedBooking?.variety || '',
                  grade: 'Grade A',
                  quantity: '',
                  unit: linkedBooking?.capacity_unit || 'BAGS',
                  storage_slot_id: '',
                  booking_allocation_id: '',
                  remarks: '',
                })
              }
            >
              + Add Produce Line
            </Button>
          </div>

          {!watchedWarehouseId ? (
            <div className="p-4 bg-amber-50 text-amber-800 text-xs rounded border border-amber-200">
              Please select a destination warehouse facility above to load storage slots.
            </div>
          ) : isLoadingTree ? (
            <div className="p-4 text-xs text-slate-500 text-center">Loading storage slots for warehouse...</div>
          ) : (
            <div className="space-y-4">
              {fields.map((field, index) => {
                const currentLineUnit = watchedLines[index]?.unit || 'BAGS';

                // Slot options filtered by unit compatibility
                const slotOptions = [
                  { value: '', label: 'Select putaway slot...' },
                  ...allSlots.map((s) => {
                    let label = `${s.code} [${s.chamberName} > ${s.floorName}] — Cap: ${s.capacity} ${s.capacity_unit}`;
                    const isUnitMatch = s.capacity_unit === currentLineUnit;
                    if (!isUnitMatch) {
                      label += ` (Incompatible Unit: ${s.capacity_unit})`;
                    } else if (!s.isOperational) {
                      label += ` (${s.status})`;
                    }
                    return {
                      value: s.id,
                      label,
                      disabled: !isUnitMatch || !s.isOperational,
                    };
                  }),
                ];

                // Allocation options if linked booking
                const allocOptions = linkedBooking
                  ? [
                      { value: '', label: 'Select booking allocation (optional)...' },
                      ...linkedBooking.allocations.map((a, aIdx) => ({
                        value: a.id,
                        label: `Allocation #${aIdx + 1} — Slot ${a.storage_slot_id} (${formatDecimal(a.reserved_quantity)} ${a.capacity_unit})`,
                      })),
                    ]
                  : [];

                return (
                  <div
                    key={field.id}
                    className="p-3 bg-white rounded border border-slate-200 shadow-sm space-y-3"
                  >
                    <div className="grid grid-cols-1 md:grid-cols-3 gap-3">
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
                        label="Grade"
                        placeholder="e.g. Grade A, Seed, Full"
                        required
                        error={errors.lines?.[index]?.grade?.message}
                        {...register(`lines.${index}.grade`)}
                      />
                    </div>

                    <div className="grid grid-cols-1 md:grid-cols-3 gap-3">
                      <Input
                        label="Received Quantity"
                        placeholder="e.g. 250"
                        required
                        error={errors.lines?.[index]?.quantity?.message}
                        helperText="Physical produce containers"
                        {...register(`lines.${index}.quantity`)}
                      />
                      <Select
                        label="Container Unit"
                        required
                        options={capacityUnitOptions}
                        error={errors.lines?.[index]?.unit?.message}
                        {...register(`lines.${index}.unit`)}
                      />
                      <Select
                        label="Destination Storage Slot"
                        required
                        options={slotOptions}
                        error={errors.lines?.[index]?.storage_slot_id?.message}
                        {...register(`lines.${index}.storage_slot_id`)}
                      />
                    </div>

                    {linkedBooking && (
                      <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
                        <Select
                          label="Fulfilling Booking Allocation"
                          options={allocOptions}
                          helperText="Link this line to reduce reservation hold"
                          error={errors.lines?.[index]?.booking_allocation_id?.message}
                          {...register(`lines.${index}.booking_allocation_id`)}
                        />
                        <Input
                          label="Line Remarks"
                          placeholder="Optional quality or handling notes"
                          error={errors.lines?.[index]?.remarks?.message}
                          {...register(`lines.${index}.remarks`)}
                        />
                      </div>
                    )}

                    {fields.length > 1 && (
                      <div className="flex justify-end pt-1">
                        <Button
                          type="button"
                          variant="ghost"
                          size="sm"
                          className="text-rose-600 hover:text-rose-700"
                          onClick={() => remove(index)}
                        >
                          Remove Line
                        </Button>
                      </div>
                    )}
                  </div>
                );
              })}
            </div>
          )}
        </div>

        {/* Section 5: Operational Notes */}
        <div>
          <label className="block text-xs font-semibold uppercase tracking-wider text-slate-700 mb-1">
            Dock Receiving Notes
          </label>
          <textarea
            className="w-full text-sm rounded-lg border border-slate-300 px-3 py-2 focus:outline-none focus:ring-2 focus:ring-indigo-500"
            rows={2}
            placeholder="Special packing notes, produce condition upon arrival, or dock comments..."
            {...register('notes')}
          />
        </div>

        {/* Action Footer */}
        <div className="flex justify-between items-center pt-4 border-t border-slate-200">
          <div className="text-xs text-slate-500">
            {isGrossGteTare ? (
              <span className="text-emerald-700 font-medium">✓ Weighbridge readings valid</span>
            ) : (
              <span className="text-rose-600 font-medium">✕ Gross weight must be &ge; tare weight</span>
            )}
          </div>
          <div className="flex gap-3">
            <Button variant="outline" onClick={onClose} type="button" disabled={isPending}>
              Cancel
            </Button>
            <Button type="submit" isLoading={isPending} disabled={isPending || !isGrossGteTare}>
              {isEditing ? 'Save Draft Changes' : 'Create Draft Goods Receipt'}
            </Button>
          </div>
        </div>
      </form>
    </Modal>
  );
};

