import React, { useEffect, useState } from 'react';
import { useForm } from 'react-hook-form';
import { zodResolver } from '@hookform/resolvers/zod';
import { z } from 'zod';
import { Modal, Input, Button, ErrorAlert } from '../common';
import { Warehouse, WarehouseCreate, WarehouseUpdate } from '../../types/warehouse';
import { useCreateWarehouse, useUpdateWarehouse } from '../../hooks/useWarehouses';
import { useToast } from '../common/Toast';

const warehouseSchema = z.object({
  name: z.string().min(1, 'Warehouse name is required').max(255).trim(),
  code: z
    .string()
    .min(1, 'Warehouse code is required')
    .max(50)
    .trim()
    .toUpperCase(),
  address: z.string().optional(),
  is_active: z.boolean().default(true),
});

type WarehouseFormData = z.infer<typeof warehouseSchema>;

export interface WarehouseFormModalProps {
  isOpen: boolean;
  onClose: () => void;
  warehouse?: Warehouse | null; // If provided, edit mode; otherwise create mode
}

export const WarehouseFormModal: React.FC<WarehouseFormModalProps> = ({
  isOpen,
  onClose,
  warehouse,
}) => {
  const isEdit = !!warehouse;
  const createMutation = useCreateWarehouse();
  const updateMutation = useUpdateWarehouse();
  const { success, error: toastError } = useToast();
  const [apiError, setApiError] = useState<string | null>(null);

  const {
    register,
    handleSubmit,
    reset,
    formState: { errors, isSubmitting },
  } = useForm<WarehouseFormData>({
    resolver: zodResolver(warehouseSchema),
    defaultValues: {
      name: '',
      code: '',
      address: '',
      is_active: true,
    },
  });

  useEffect(() => {
    if (warehouse) {
      reset({
        name: warehouse.name,
        code: warehouse.code,
        address: warehouse.address || '',
        is_active: warehouse.is_active,
      });
    } else {
      reset({
        name: '',
        code: '',
        address: '',
        is_active: true,
      });
    }
    setApiError(null);
  }, [warehouse, reset, isOpen]);

  const onSubmit = async (data: WarehouseFormData) => {
    setApiError(null);
    try {
      if (isEdit && warehouse) {
        const updatePayload: WarehouseUpdate = {
          name: data.name,
          code: data.code,
          address: data.address || null,
          is_active: data.is_active,
        };
        await updateMutation.mutateAsync({ id: warehouse.id, data: updatePayload });
        success('Warehouse Updated', `${data.name} was updated successfully.`);
      } else {
        const createPayload: WarehouseCreate = {
          name: data.name,
          code: data.code,
          address: data.address || null,
          is_active: data.is_active,
        };
        await createMutation.mutateAsync(createPayload);
        success('Warehouse Created', `${data.name} has been provisioned.`);
      }
      onClose();
    } catch (err: unknown) {
      const msg = err instanceof Error ? err.message : 'Failed to save warehouse';
      setApiError(msg);
      toastError('Operation Failed', msg);
    }
  };

  return (
    <Modal
      isOpen={isOpen}
      onClose={onClose}
      title={isEdit ? `Edit Warehouse: ${warehouse?.name}` : 'Create New Warehouse'}
      description="Define physical cold storage facility details."
      maxWidth="md"
    >
      {apiError && (
        <div className="mb-4">
          <ErrorAlert title="Validation or Server Error" message={apiError} />
        </div>
      )}

      <form onSubmit={handleSubmit(onSubmit)} className="space-y-4">
        <div>
          <Input
            label="Warehouse Name"
            placeholder="e.g. Central Cold Hub 1"
            required
            error={errors.name?.message}
            {...register('name')}
          />
        </div>

        <div>
          <Input
            label="Facility Code"
            placeholder="e.g. WH-NORTH-01"
            required
            error={errors.code?.message}
            {...register('code')}
          />
        </div>

        <div>
          <label className="block text-xs font-semibold text-slate-700 uppercase tracking-wider mb-1.5">
            Physical Address
          </label>
          <textarea
            rows={3}
            placeholder="Complete site street address, district, state..."
            className="block w-full rounded-lg border border-slate-300 text-sm py-2 px-3 text-slate-900 focus:outline-none focus:ring-2 focus:border-slate-800 focus:ring-slate-200"
            {...register('address')}
          />
        </div>

        {isEdit && (
          <div className="flex items-center gap-2 pt-2">
            <input
              type="checkbox"
              id="is_active"
              className="h-4 w-4 rounded border-slate-300 text-slate-900 focus:ring-slate-500"
              {...register('is_active')}
            />
            <label htmlFor="is_active" className="text-xs font-medium text-slate-700">
              Active facility status (available for bookings and inward receiving)
            </label>
          </div>
        )}

        <div className="flex justify-end gap-3 pt-4 border-t border-slate-100">
          <Button variant="secondary" onClick={onClose} disabled={isSubmitting}>
            Cancel
          </Button>
          <Button type="submit" variant="primary" isLoading={isSubmitting}>
            {isEdit ? 'Save Changes' : 'Create Warehouse'}
          </Button>
        </div>
      </form>
    </Modal>
  );
};

