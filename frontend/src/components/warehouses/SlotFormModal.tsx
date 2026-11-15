import React, { useEffect, useState } from 'react';
import { useForm } from 'react-hook-form';
import { zodResolver } from '@hookform/resolvers/zod';
import { z } from 'zod';
import { Modal, Input, Select, Button, ErrorAlert } from '../common';
import { StorageSlot, StorageSlotCreate, StorageSlotUpdate, CapacityUnit, SlotStatus } from '../../types/warehouse';
import { useCreateSlot, useUpdateSlot } from '../../hooks/useWarehouses';
import { useToast } from '../common/Toast';

const slotSchema = z.object({
  name: z.string().min(1, 'Slot name is required').max(100).trim(),
  code: z
    .string()
    .min(1, 'Slot code is required')
    .max(50)
    .trim()
    .toUpperCase(),
  capacity: z
    .string()
    .min(1, 'Capacity is required')
    .refine((v) => !isNaN(Number(v)) && Number(v) > 0, 'Capacity must be greater than 0'),
  capacity_unit: z.enum(['BAGS', 'CRATES', 'KG', 'QUINTAL', 'TONNE'] as const).optional(),
  status: z.enum(['AVAILABLE', 'MAINTENANCE', 'INACTIVE'] as const).default('AVAILABLE'),
});

type SlotFormData = z.infer<typeof slotSchema>;

export interface SlotFormModalProps {
  isOpen: boolean;
  onClose: () => void;
  floorId: string;
  warehouseId: string;
  slot?: StorageSlot | null;
  defaultUnit?: CapacityUnit;
}

export const SlotFormModal: React.FC<SlotFormModalProps> = ({
  isOpen,
  onClose,
  floorId,
  warehouseId,
  slot,
  defaultUnit = 'BAGS',
}) => {
  const isEdit = !!slot;
  const createMutation = useCreateSlot();
  const updateMutation = useUpdateSlot();
  const { success, error: toastError } = useToast();
  const [apiError, setApiError] = useState<string | null>(null);

  const {
    register,
    handleSubmit,
    reset,
    formState: { errors, isSubmitting },
  } = useForm<SlotFormData>({
    resolver: zodResolver(slotSchema),
    defaultValues: {
      name: '',
      code: '',
      capacity: '100',
      capacity_unit: defaultUnit,
      status: 'AVAILABLE',
    },
  });

  useEffect(() => {
    if (slot) {
      // If status is OCCUPIED, PARTIAL, or RESERVED, it was assigned by the system.
      // Manual allowed statuses are AVAILABLE, MAINTENANCE, INACTIVE
      const manualStatus = ['AVAILABLE', 'MAINTENANCE', 'INACTIVE'].includes(slot.status)
        ? (slot.status as 'AVAILABLE' | 'MAINTENANCE' | 'INACTIVE')
        : 'AVAILABLE';

      reset({
        name: slot.name,
        code: slot.code,
        capacity: String(slot.capacity),
        capacity_unit: slot.capacity_unit || defaultUnit,
        status: manualStatus,
      });
    } else {
      reset({
        name: '',
        code: '',
        capacity: '100',
        capacity_unit: defaultUnit,
        status: 'AVAILABLE',
      });
    }
    setApiError(null);
  }, [slot, defaultUnit, reset, isOpen]);

  const onSubmit = async (data: SlotFormData) => {
    setApiError(null);
    try {
      if (isEdit && slot) {
        const updatePayload: StorageSlotUpdate = {
          name: data.name,
          code: data.code,
          capacity: Number(data.capacity),
          capacity_unit: data.capacity_unit as CapacityUnit,
          status: data.status as SlotStatus,
        };
        await updateMutation.mutateAsync({
          id: slot.id,
          warehouseId,
          data: updatePayload,
        });
        success('Storage Slot Updated', `Slot ${data.code} was updated successfully.`);
      } else {
        const createPayload: StorageSlotCreate = {
          name: data.name,
          code: data.code,
          capacity: Number(data.capacity),
          capacity_unit: data.capacity_unit as CapacityUnit,
          status: data.status as SlotStatus,
        };
        await createMutation.mutateAsync({
          floorId,
          warehouseId,
          data: createPayload,
        });
        success('Storage Slot Created', `Slot ${data.code} was created.`);
      }
      onClose();
    } catch (err: unknown) {
      const msg = err instanceof Error ? err.message : 'Failed to save storage slot';
      setApiError(msg);
      toastError('Operation Failed', msg);
    }
  };

  return (
    <Modal
      isOpen={isOpen}
      onClose={onClose}
      title={isEdit ? `Edit Storage Slot: ${slot?.code}` : 'Add Storage Slot'}
      description="Define individual physical storage bin or pallet rack slot."
      maxWidth="md"
    >
      {apiError && (
        <div className="mb-4">
          <ErrorAlert title="Error saving slot" message={apiError} />
        </div>
      )}

      <form onSubmit={handleSubmit(onSubmit)} className="space-y-4">
        <div>
          <Input
            label="Slot Name"
            placeholder="e.g. Bin Rack A1-01"
            required
            error={errors.name?.message}
            {...register('name')}
          />
        </div>

        <div>
          <Input
            label="Slot Code / Locator"
            placeholder="e.g. S-A1-01"
            required
            error={errors.code?.message}
            {...register('code')}
          />
        </div>

        <div className="grid grid-cols-2 gap-3">
          <div>
            <Input
              label="Nominal Capacity"
              type="number"
              step="any"
              placeholder="e.g. 100"
              required
              error={errors.capacity?.message}
              {...register('capacity')}
            />
          </div>
          <div>
            <Select
              label="Measurement Unit"
              error={errors.capacity_unit?.message}
              options={[
                { value: 'BAGS', label: 'Bags' },
                { value: 'CRATES', label: 'Crates' },
                { value: 'KG', label: 'Kilograms (KG)' },
                { value: 'QUINTAL', label: 'Quintal' },
                { value: 'TONNE', label: 'Metric Tonne' },
              ]}
              {...register('capacity_unit')}
            />
          </div>
        </div>

        <div>
          <Select
            label="Manual Status"
            options={[
              { value: 'AVAILABLE', label: 'AVAILABLE (Ready for placement)' },
              { value: 'MAINTENANCE', label: 'MAINTENANCE (Temporarily disabled)' },
              { value: 'INACTIVE', label: 'INACTIVE (Decommissioned)' },
            ]}
            helperText="Occupied/Reserved states are managed automatically by inventory operations."
            {...register('status')}
          />
        </div>

        <div className="flex justify-end gap-3 pt-4 border-t border-slate-100">
          <Button variant="secondary" onClick={onClose} disabled={isSubmitting}>
            Cancel
          </Button>
          <Button type="submit" variant="primary" isLoading={isSubmitting}>
            {isEdit ? 'Save Changes' : 'Create Slot'}
          </Button>
        </div>
      </form>
    </Modal>
  );
};

