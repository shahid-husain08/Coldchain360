import React, { useEffect, useState } from 'react';
import { useForm } from 'react-hook-form';
import { zodResolver } from '@hookform/resolvers/zod';
import { z } from 'zod';
import { Modal, Input, Select, Button, ErrorAlert } from '../common';
import { Floor, FloorCreate, FloorUpdate, CapacityUnit } from '../../types/warehouse';
import { useCreateFloor, useUpdateFloor } from '../../hooks/useWarehouses';
import { useToast } from '../common/Toast';

const floorSchema = z.object({
  name: z.string().min(1, 'Floor name is required').max(255).trim(),
  floor_number: z
    .string()
    .min(1, 'Floor number is required')
    .refine((v) => !isNaN(Number(v)) && Number(v) >= 0 && Number.isInteger(Number(v)), {
      message: 'Floor number must be a non-negative integer (0, 1, 2...)',
    }),
  capacity: z
    .string()
    .min(1, 'Capacity is required')
    .refine((v) => !isNaN(Number(v)) && Number(v) > 0, 'Capacity must be greater than 0'),
  capacity_unit: z.enum(['BAGS', 'CRATES', 'KG', 'QUINTAL', 'TONNE'] as const).optional(),
});

type FloorFormData = z.infer<typeof floorSchema>;

export interface FloorFormModalProps {
  isOpen: boolean;
  onClose: () => void;
  chamberId: string;
  warehouseId: string;
  floor?: Floor | null;
  defaultUnit?: CapacityUnit;
}

export const FloorFormModal: React.FC<FloorFormModalProps> = ({
  isOpen,
  onClose,
  chamberId,
  warehouseId,
  floor,
  defaultUnit = 'BAGS',
}) => {
  const isEdit = !!floor;
  const createMutation = useCreateFloor();
  const updateMutation = useUpdateFloor();
  const { success, error: toastError } = useToast();
  const [apiError, setApiError] = useState<string | null>(null);

  const {
    register,
    handleSubmit,
    reset,
    formState: { errors, isSubmitting },
  } = useForm<FloorFormData>({
    resolver: zodResolver(floorSchema),
    defaultValues: {
      name: '',
      floor_number: '0',
      capacity: '500',
      capacity_unit: defaultUnit,
    },
  });

  useEffect(() => {
    if (floor) {
      reset({
        name: floor.name,
        floor_number: String(floor.floor_number),
        capacity: String(floor.capacity),
        capacity_unit: floor.capacity_unit || defaultUnit,
      });
    } else {
      reset({
        name: '',
        floor_number: '0',
        capacity: '500',
        capacity_unit: defaultUnit,
      });
    }
    setApiError(null);
  }, [floor, defaultUnit, reset, isOpen]);

  const onSubmit = async (data: FloorFormData) => {
    setApiError(null);
    try {
      if (isEdit && floor) {
        const updatePayload: FloorUpdate = {
          name: data.name,
          floor_number: parseInt(data.floor_number, 10),
          capacity: Number(data.capacity),
          capacity_unit: data.capacity_unit as CapacityUnit,
        };
        await updateMutation.mutateAsync({
          id: floor.id,
          warehouseId,
          data: updatePayload,
        });
        success('Floor Updated', `${data.name} was updated successfully.`);
      } else {
        const createPayload: FloorCreate = {
          name: data.name,
          floor_number: parseInt(data.floor_number, 10),
          capacity: Number(data.capacity),
          capacity_unit: data.capacity_unit as CapacityUnit,
        };
        await createMutation.mutateAsync({
          chamberId,
          warehouseId,
          data: createPayload,
        });
        success('Floor Created', `${data.name} was added to chamber.`);
      }
      onClose();
    } catch (err: unknown) {
      const msg = err instanceof Error ? err.message : 'Failed to save floor';
      setApiError(msg);
      toastError('Operation Failed', msg);
    }
  };

  return (
    <Modal
      isOpen={isOpen}
      onClose={onClose}
      title={isEdit ? `Edit Floor: ${floor?.name}` : 'Add Floor Level'}
      description="Configure storage floor tier inside the chamber."
      maxWidth="md"
    >
      {apiError && (
        <div className="mb-4">
          <ErrorAlert title="Error saving floor" message={apiError} />
        </div>
      )}

      <form onSubmit={handleSubmit(onSubmit)} className="space-y-4">
        <div>
          <Input
            label="Floor Name"
            placeholder="e.g. Ground Level / Tier 1"
            required
            error={errors.name?.message}
            {...register('name')}
          />
        </div>

        <div>
          <Input
            label="Floor Index Number"
            type="number"
            min={0}
            step={1}
            placeholder="0"
            required
            error={errors.floor_number?.message}
            helperText="0 for Ground floor, 1 for Mezzanine/First floor, etc."
            {...register('floor_number')}
          />
        </div>

        <div className="grid grid-cols-2 gap-3">
          <div>
            <Input
              label="Floor Capacity"
              type="number"
              step="any"
              placeholder="e.g. 1000"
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

        <div className="flex justify-end gap-3 pt-4 border-t border-slate-100">
          <Button variant="secondary" onClick={onClose} disabled={isSubmitting}>
            Cancel
          </Button>
          <Button type="submit" variant="primary" isLoading={isSubmitting}>
            {isEdit ? 'Save Changes' : 'Create Floor'}
          </Button>
        </div>
      </form>
    </Modal>
  );
};

