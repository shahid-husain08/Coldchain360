import React, { useState, useEffect, useMemo } from 'react';
import { useForm, useFieldArray, useWatch } from 'react-hook-form';
import { zodResolver } from '@hookform/resolvers/zod';
import { z } from 'zod';
import { Modal } from '../common/Modal';
import { Input } from '../common/Input';
import { Select } from '../common/Select';
import { Button } from '../common/Button';
import { ErrorAlert } from '../common/ErrorAlert';
import { CapacityUnit } from '../../types/warehouse';
import { BookingCreate } from '../../types/booking';
import { useCustomers } from '../../hooks/useCustomers';
import { useWarehouses, useWarehouseTree } from '../../hooks/useWarehouses';
import { useCreateBooking } from '../../hooks/useBookings';
import {
  addDecimals,
  subtractDecimals,
  compareDecimals,
  isEqualDecimals,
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

const allocationItemSchema = z.object({
  storage_slot_id: z.string().min(1, 'Please select a storage slot'),
  reserved_quantity: z
    .string()
    .min(1, 'Quantity is required')
    .refine((val) => isPositiveDecimal(val), 'Quantity must be greater than zero'),
});

const bookingFormSchema = z.object({
  customer_id: z.string().min(1, 'Please select a customer'),
  warehouse_id: z.string().min(1, 'Please select a warehouse facility'),
  commodity: z.string().min(1, 'Commodity is required').max(100),
  variety: z.string().max(100).optional().or(z.literal('')),
  requested_quantity: z
    .string()
    .min(1, 'Requested quantity is required')
    .refine((val) => isPositiveDecimal(val), 'Requested quantity must be greater than zero'),
  capacity_unit: z.enum(['BAGS', 'CRATES', 'KG', 'QUINTAL', 'TONNE'] as const),
  expected_arrival_date: z.string().min(1, 'Expected arrival date is required'),
  expires_at: z.string().optional().or(z.literal('')),
  notes: z.string().optional().or(z.literal('')),
  allocations: z.array(allocationItemSchema).min(1, 'At least one slot allocation is required'),
});

type BookingFormData = z.infer<typeof bookingFormSchema>;

interface BookingFormModalProps {
  isOpen: boolean;
  onClose: () => void;
  onSuccess?: () => void;
}

export const BookingFormModal: React.FC<BookingFormModalProps> = ({
  isOpen,
  onClose,
  onSuccess,
}) => {
  const [backendError, setBackendError] = useState<string | null>(null);

  const { data: customerListResponse } = useCustomers({ limit: 100 });
  const { data: warehouses } = useWarehouses(true);

  const {
    register,
    handleSubmit,
    control,
    reset,
    formState: { errors },
  } = useForm<BookingFormData>({
    resolver: zodResolver(bookingFormSchema),
    defaultValues: {
      customer_id: '',
      warehouse_id: '',
      commodity: '',
      variety: '',
      requested_quantity: '',
      capacity_unit: 'BAGS',
      expected_arrival_date: new Date().toISOString().split('T')[0],
      expires_at: '',
      notes: '',
      allocations: [{ storage_slot_id: '', reserved_quantity: '' }],
    },
  });

  const { fields, append, remove } = useFieldArray({
    control,
    name: 'allocations',
  });

  const selectedWarehouseId = useWatch({ control, name: 'warehouse_id' });
  const selectedCapacityUnit = useWatch({ control, name: 'capacity_unit' }) || 'BAGS';
  const watchedRequestedQty = useWatch({ control, name: 'requested_quantity' });
  const watchedAllocations = useWatch({ control, name: 'allocations' }) || [];

  // Fetch target warehouse tree to get all physical slots
  const { data: warehouseTree, isLoading: isLoadingTree } = useWarehouseTree(selectedWarehouseId);

  const createBookingMutation = useCreateBooking();

  // Reset form when modal closes
  useEffect(() => {
    if (!isOpen) {
      setBackendError(null);
      reset({
        customer_id: '',
        warehouse_id: '',
        commodity: '',
        variety: '',
        requested_quantity: '',
        capacity_unit: 'BAGS',
        expected_arrival_date: new Date().toISOString().split('T')[0],
        expires_at: '',
        notes: '',
        allocations: [{ storage_slot_id: '', reserved_quantity: '' }],
      });
    }
  }, [isOpen]);

  // Extract slots from warehouse topology
  const allSlots = useMemo(() => {
    if (!warehouseTree?.chambers) return [];
    const slots: {
      id: string;
      code: string;
      name: string;
      chamberName: string;
      floorName: string;
      capacity: string | number;
      capacity_unit: CapacityUnit;
      status: string;
      isCompatibleUnit: boolean;
      isOperational: boolean;
    }[] = [];

    for (const chamber of warehouseTree.chambers) {
      for (const floor of chamber.floors) {
        for (const slot of floor.slots) {
          const isCompatible = slot.capacity_unit === selectedCapacityUnit;
          const isOp = slot.status !== 'MAINTENANCE' && slot.status !== 'INACTIVE';
          slots.push({
            id: slot.id,
            code: slot.code,
            name: slot.name,
            chamberName: chamber.name,
            floorName: floor.name,
            capacity: slot.capacity,
            capacity_unit: slot.capacity_unit,
            status: slot.status,
            isCompatibleUnit: isCompatible,
            isOperational: isOp,
          });
        }
      }
    }
    return slots;
  }, [warehouseTree, selectedCapacityUnit]);

  // Safe Decimal Allocation Calculations
  const totalAllocated = useMemo(() => {
    const quantities = watchedAllocations.map((a) => a?.reserved_quantity || '0');
    return addDecimals(...quantities);
  }, [watchedAllocations]);

  const remainingUnallocated = useMemo(() => {
    if (!isValidDecimal(watchedRequestedQty)) return '0.00';
    return subtractDecimals(watchedRequestedQty, totalAllocated);
  }, [watchedRequestedQty, totalAllocated]);

  const allocationComparison = useMemo(() => {
    if (!isValidDecimal(watchedRequestedQty)) return null;
    return compareDecimals(totalAllocated, watchedRequestedQty);
  }, [totalAllocated, watchedRequestedQty]);

  const isExactSumMatched = allocationComparison === 0;

  // Options lists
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
      { value: '', label: 'Select warehouse facility...' },
      ...(warehouses || []).map((w) => ({
        value: w.id,
        label: `${w.name} (${w.code})`,
      })),
    ];
  }, [warehouses]);

  const slotOptions = useMemo(() => {
    return [
      { value: '', label: 'Select storage slot...' },
      ...allSlots.map((s) => {
        let label = `${s.code} [${s.chamberName} > ${s.floorName}] — Cap: ${s.capacity} ${s.capacity_unit}`;
        if (!s.isCompatibleUnit) {
          label += ` (Incompatible Unit: ${s.capacity_unit})`;
        } else if (!s.isOperational) {
          label += ` (${s.status})`;
        }
        return {
          value: s.id,
          label,
          disabled: !s.isCompatibleUnit || !s.isOperational,
        };
      }),
    ];
  }, [allSlots]);

  // Handle Submission
  const onSubmit = async (data: BookingFormData) => {
    setBackendError(null);

    // Verify exact allocation sum matches requested quantity
    if (!isEqualDecimals(totalAllocated, data.requested_quantity)) {
      setBackendError(
        `Allocation sum (${totalAllocated} ${data.capacity_unit}) must exactly equal requested quantity (${data.requested_quantity} ${data.capacity_unit}).`
      );
      return;
    }

    // Check duplicate slots
    const selectedSlotIds = data.allocations.map((a) => a.storage_slot_id);
    const uniqueSlotIds = new Set(selectedSlotIds);
    if (uniqueSlotIds.size !== selectedSlotIds.length) {
      setBackendError('Duplicate storage slots found in allocation breakdown. Each slot can only be allocated once.');
      return;
    }

    const payload: BookingCreate = {
      customer_id: data.customer_id,
      warehouse_id: data.warehouse_id,
      commodity: data.commodity.trim(),
      variety: data.variety?.trim() || null,
      requested_quantity: data.requested_quantity,
      capacity_unit: data.capacity_unit,
      expected_arrival_date: data.expected_arrival_date,
      expires_at: data.expires_at ? new Date(data.expires_at).toISOString() : null,
      notes: data.notes?.trim() || null,
      preferred_slot_id: data.allocations[0].storage_slot_id,
      allocations: data.allocations.map((a) => ({
        storage_slot_id: a.storage_slot_id,
        reserved_quantity: a.reserved_quantity,
      })),
    };

    try {
      await createBookingMutation.mutateAsync(payload);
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
      setBackendError('Failed to create space booking. Please check facility capacity and try again.');
    }
  };

  return (
    <Modal
      isOpen={isOpen}
      onClose={onClose}
      title="Create Storage Space Booking"
      description="Advance reservation of warehouse slot capacity. Zero physical inventory is created until goods receipt."
      maxWidth="2xl"
    >
      <form id="booking-create-form" onSubmit={handleSubmit(onSubmit)} className="space-y-6">
        {backendError && <ErrorAlert title="Booking Error" message={backendError} />}

        {/* Section 1: Facility & Customer */}
        <div className="bg-slate-50 p-4 rounded-lg border border-slate-200">
          <h3 className="text-xs font-semibold uppercase tracking-wider text-slate-700 mb-3">
            Customer & Facility
          </h3>
          <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
            <Select
              label="Delivering Customer"
              required
              options={customerOptions}
              error={errors.customer_id?.message}
              {...register('customer_id')}
            />
            <Select
              label="Destination Warehouse"
              required
              options={warehouseOptions}
              error={errors.warehouse_id?.message}
              {...register('warehouse_id')}
            />
          </div>
        </div>

        {/* Section 2: Commodity & Requested Quantity */}
        <div className="bg-slate-50 p-4 rounded-lg border border-slate-200">
          <h3 className="text-xs font-semibold uppercase tracking-wider text-slate-700 mb-3">
            Produce Specifications & Quantity
          </h3>
          <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
            <Input
              label="Commodity"
              placeholder="e.g. Potato, Apple, Onion"
              required
              error={errors.commodity?.message}
              {...register('commodity')}
            />
            <Input
              label="Variety / Grade"
              placeholder="e.g. Kufri Jyoti, Royal Delicious"
              error={errors.variety?.message}
              {...register('variety')}
            />
          </div>

          <div className="grid grid-cols-1 md:grid-cols-2 gap-4 mt-4">
            <Input
              label="Requested Quantity"
              placeholder="e.g. 500"
              required
              error={errors.requested_quantity?.message}
              helperText="Decimal string (e.g. 500 or 250.50)"
              {...register('requested_quantity')}
            />
            <Select
              label="Capacity Unit"
              required
              options={capacityUnitOptions}
              error={errors.capacity_unit?.message}
              {...register('capacity_unit')}
            />
          </div>
        </div>

        {/* Section 3: Schedule & Expiration */}
        <div className="bg-slate-50 p-4 rounded-lg border border-slate-200">
          <h3 className="text-xs font-semibold uppercase tracking-wider text-slate-700 mb-3">
            Schedule & Reservation Expiry
          </h3>
          <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
            <Input
              label="Expected Arrival Date"
              type="date"
              required
              error={errors.expected_arrival_date?.message}
              {...register('expected_arrival_date')}
            />
            <Input
              label="Reservation Expiry Timestamp"
              type="datetime-local"
              error={errors.expires_at?.message}
              helperText="Optional. Auto-defaults to arrival date + 24h if left blank."
              {...register('expires_at')}
            />
          </div>
        </div>

        {/* Section 4: Slot Allocation Breakdown */}
        <div className="bg-slate-50 p-4 rounded-lg border border-slate-200">
          <div className="flex justify-between items-center mb-3">
            <div>
              <h3 className="text-xs font-semibold uppercase tracking-wider text-slate-700">
                Storage Slot Allocations
              </h3>
              <p className="text-xs text-slate-500">
                Reserve specific physical slots. Sum must exactly match requested quantity.
              </p>
            </div>
            <Button
              type="button"
              variant="outline"
              size="sm"
              disabled={!selectedWarehouseId || isLoadingTree}
              onClick={() => append({ storage_slot_id: '', reserved_quantity: '' })}
            >
              + Add Slot Allocation
            </Button>
          </div>

          {!selectedWarehouseId ? (
            <div className="p-4 bg-amber-50 text-amber-800 text-xs rounded border border-amber-200">
              Please select a destination warehouse facility above to load available storage slots.
            </div>
          ) : isLoadingTree ? (
            <div className="p-4 text-xs text-slate-500 text-center">Loading storage slots for selected warehouse...</div>
          ) : (
            <div className="space-y-3">
              {fields.map((field, index) => (
                <div
                  key={field.id}
                  className="p-3 bg-white rounded border border-slate-200 shadow-sm flex flex-col md:flex-row gap-3 items-start md:items-center"
                >
                  <div className="flex-1 w-full">
                    <Select
                      label={`Slot #${index + 1}`}
                      required
                      options={slotOptions}
                      error={errors.allocations?.[index]?.storage_slot_id?.message}
                      {...register(`allocations.${index}.storage_slot_id`)}
                    />
                  </div>
                  <div className="w-full md:w-44">
                    <Input
                      label="Reserved Qty"
                      placeholder="e.g. 250"
                      required
                      error={errors.allocations?.[index]?.reserved_quantity?.message}
                      {...register(`allocations.${index}.reserved_quantity`)}
                    />
                  </div>
                  {fields.length > 1 && (
                    <div className="mt-2 md:mt-6">
                      <Button
                        type="button"
                        variant="ghost"
                        size="sm"
                        className="text-rose-600 hover:text-rose-700"
                        onClick={() => remove(index)}
                      >
                        Remove
                      </Button>
                    </div>
                  )}
                </div>
              ))}

              {errors.allocations?.root?.message && (
                <p className="text-xs text-rose-600">{errors.allocations.root.message}</p>
              )}

              {/* Live Safe Decimal Tally Bar */}
              <div className="mt-4 p-3 rounded-lg bg-slate-100 border border-slate-300">
                <div className="grid grid-cols-1 sm:grid-cols-3 gap-2 text-center text-xs">
                  <div>
                    <span className="text-slate-500 block">Requested Quantity:</span>
                    <span className="font-semibold text-slate-800 text-sm">
                      {formatDecimal(watchedRequestedQty)} {selectedCapacityUnit}
                    </span>
                  </div>
                  <div>
                    <span className="text-slate-500 block">Total Allocated:</span>
                    <span className="font-semibold text-indigo-700 text-sm">
                      {formatDecimal(totalAllocated)} {selectedCapacityUnit}
                    </span>
                  </div>
                  <div>
                    <span className="text-slate-500 block">Remaining Unallocated:</span>
                    <span
                      className={`font-semibold text-sm ${
                        isExactSumMatched
                          ? 'text-emerald-700'
                          : compareDecimals(remainingUnallocated, '0') > 0
                          ? 'text-amber-700'
                          : 'text-rose-700'
                      }`}
                    >
                      {formatDecimal(remainingUnallocated)} {selectedCapacityUnit}
                    </span>
                  </div>
                </div>

                {/* Validation Status Message */}
                <div className="mt-2 pt-2 border-t border-slate-200 text-center text-xs">
                  {isExactSumMatched ? (
                    <span className="text-emerald-700 font-medium">
                      ✓ Allocation sum matches requested quantity ({totalAllocated} {selectedCapacityUnit})
                    </span>
                  ) : compareDecimals(totalAllocated, watchedRequestedQty) < 0 ? (
                    <span className="text-amber-700 font-medium">
                      ⚠ Need to allocate {remainingUnallocated} more {selectedCapacityUnit} to match requested quantity.
                    </span>
                  ) : (
                    <span className="text-rose-700 font-medium">
                      ✕ Over-allocated by {subtractDecimals(totalAllocated, watchedRequestedQty)} {selectedCapacityUnit}.
                      Allocation sum must exactly equal requested quantity.
                    </span>
                  )}
                </div>
              </div>
            </div>
          )}
        </div>

        {/* Section 5: Operational Notes */}
        <div>
          <label className="block text-xs font-semibold uppercase tracking-wider text-slate-700 mb-1">
            Operational Notes
          </label>
          <textarea
            className="w-full text-sm rounded-lg border border-slate-300 px-3 py-2 focus:outline-none focus:ring-2 focus:ring-indigo-500"
            rows={2}
            placeholder="Special temperature preferences, packing type, or handling instructions..."
            {...register('notes')}
          />
        </div>

        {/* Modal Action Footer */}
        <div className="flex flex-col sm:flex-row justify-between items-center gap-3 pt-4 border-t border-slate-200">
          <div className="text-xs text-slate-500">
            {isExactSumMatched ? (
              <span className="text-emerald-700 font-medium">✓ Allocation matches requested quantity</span>
            ) : (
              <span className="text-amber-700">Allocation sum must equal requested quantity</span>
            )}
          </div>
          <div className="flex gap-3 w-full sm:w-auto justify-end">
            <Button variant="outline" onClick={onClose} type="button" disabled={createBookingMutation.isPending}>
              Cancel
            </Button>
            <Button
              type="submit"
              isLoading={createBookingMutation.isPending}
              disabled={createBookingMutation.isPending || !isExactSumMatched}
            >
              Confirm Booking Reservation
            </Button>
          </div>
        </div>
      </form>
    </Modal>
  );
};
