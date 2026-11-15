import React, { useEffect, useState } from 'react';
import { useForm } from 'react-hook-form';
import { zodResolver } from '@hookform/resolvers/zod';
import { z } from 'zod';
import { Modal, Input, Select, Button, ErrorAlert } from '../common';
import { Chamber, ChamberCreate, ChamberUpdate, CapacityUnit } from '../../types/warehouse';
import { useCreateChamber, useUpdateChamber } from '../../hooks/useWarehouses';
import { useToast } from '../common/Toast';

const chamberSchema = z.object({
  name: z.string().min(1, 'Chamber name is required').max(255).trim(),
  code: z
    .string()
    .min(1, 'Chamber code is required')
    .max(50)
    .trim()
    .toUpperCase(),
  capacity: z
    .string()
    .min(1, 'Capacity is required')
    .refine((v) => !isNaN(Number(v)) && Number(v) > 0, 'Capacity must be a positive number'),
  capacity_unit: z.enum(['BAGS', 'CRATES', 'KG', 'QUINTAL', 'TONNE'] as const),
  status: z.string().default('ACTIVE'),
});

type ChamberFormData = z.infer<typeof chamberSchema>;

export interface ChamberFormModalProps {
  isOpen: boolean;
  onClose: () => void;
  warehouseId: string;
  chamber?: Chamber | null; // edit mode if provided
}

export const ChamberFormModal: React.FC<ChamberFormModalProps> = ({
  isOpen,
  onClose,
  warehouseId,
  chamber,
}) => {
  const isEdit = !!chamber;
  const createMutation = useCreateChamber();
  const updateMutation = useUpdateChamber();
  const { success, error: toastError } = useToast();
  const [apiError, setApiError] = useState<string | null>(null);

  const {
    register,
    handleSubmit,
    reset,
    formState: { errors, isSubmitting },
  } = useForm<ChamberFormData>({
    resolver: zodResolver(chamberSchema),
    defaultValues: {
      name: '',
      code: '',
      capacity: '1000',
      capacity_unit: 'BAGS',
      status: 'ACTIVE',
    },
  });

  useEffect(() => {
    if (chamber) {
      reset({
        name: chamber.name,
        code: chamber.code,
        capacity: String(chamber.capacity),
        capacity_unit: chamber.capacity_unit,
        status: chamber.status || 'ACTIVE',
      });
    } else {
      reset({
        name: '',
        code: '',
        capacity: '1000',
        capacity_unit: 'BAGS',
        status: 'ACTIVE',
      });
    }
    setApiError(null);
  }, [chamber, reset, isOpen]);

  const onSubmit = async (data: ChamberFormData) => {
    setApiError(null);
    try {
      if (isEdit && chamber) {
        const updatePayload: ChamberUpdate = {
          name: data.name,
          code: data.code,
          capacity: Number(data.capacity),
          capacity_unit: data.capacity_unit as CapacityUnit,
          status: data.status,
        };
        await updateMutation.mutateAsync({
          id: chamber.id,
          warehouseId,
          data: updatePayload,
        });
        success('Chamber Updated', `${data.name} was updated successfully.`);
      } else {
        const createPayload: ChamberCreate = {
          name: data.name,
          code: data.code,
          capacity: Number(data.capacity),
          capacity_unit: data.capacity_unit as CapacityUnit,
          status: data.status,
        };
        await createMutation.mutateAsync({
          warehouseId,
          data: createPayload,
        });
        success('Chamber Created', `${data.name} was added to warehouse.`);
      }
      onClose();
    } catch (err: unknown) {
      const msg = err instanceof Error ? err.message : 'Failed to save chamber';
      setApiError(msg);
      toastError('Operation Failed', msg);
    }
  };

  return (
    <Modal
      isOpen={isOpen}
      onClose={onClose}
      title={isEdit ? `Edit Chamber: ${chamber?.name}` : 'Add Cold Chamber'}
      description="Configure temperature-controlled storage chamber parameters."
      maxWidth="md"
    >
      {apiError && (
        <div className="mb-4">
          <ErrorAlert title="Error saving chamber" message={apiError} />
        </div>
      )}

      <form onSubmit={handleSubmit(onSubmit)} className="space-y-4">
        <div>
          <Input
            label="Chamber Name"
            placeholder="e.g. Deep Freeze Chamber A"
            required
            error={errors.name?.message}
            {...register('name')}
          />
        </div>

        <div>
          <Input
            label="Chamber Code"
            placeholder="e.g. CH-01"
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
              placeholder="e.g. 5000"
              required
              error={errors.capacity?.message}
              {...register('capacity')}
            />
          </div>
          <div>
            <Select
              label="Measurement Unit"
              required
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
            label="Operational Status"
            options={[
              { value: 'ACTIVE', label: 'ACTIVE (Operational)' },
              { value: 'MAINTENANCE', label: 'MAINTENANCE' },
              { value: 'INACTIVE', label: 'INACTIVE' },
            ]}
            {...register('status')}
          />
        </div>

        <div className="flex justify-end gap-3 pt-4 border-t border-slate-100">
          <Button variant="secondary" onClick={onClose} disabled={isSubmitting}>
            Cancel
          </Button>
          <Button type="submit" variant="primary" isLoading={isSubmitting}>
            {isEdit ? 'Save Changes' : 'Create Chamber'}
          </Button>
        </div>
      </form>
    </Modal>
  );
};

