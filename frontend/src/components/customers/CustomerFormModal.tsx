import React, { useEffect } from 'react';
import { useForm } from 'react-hook-form';
import { zodResolver } from '@hookform/resolvers/zod';
import { z } from 'zod';
import { Modal } from '../common/Modal';
import { Input } from '../common/Input';
import { Select } from '../common/Select';
import { Button } from '../common/Button';
import { ErrorAlert } from '../common/ErrorAlert';
import { Customer, CustomerType } from '../../types/customer';
import { useCreateCustomer, useUpdateCustomer } from '../../hooks/useCustomers';

const customerTypeOptions: { value: CustomerType; label: string }[] = [
  { value: 'FARMER', label: 'Farmer' },
  { value: 'TRADER', label: 'Trader' },
  { value: 'BUSINESS', label: 'Business / Corporate' },
  { value: 'OTHER', label: 'Other' },
];

const customerFormSchema = z.object({
  name: z.string().min(1, 'Customer name is required').max(255),
  customer_type: z.enum(['FARMER', 'TRADER', 'BUSINESS', 'OTHER'] as const),
  code: z.string().max(50).optional().or(z.literal('')),
  phone: z.string().min(7, 'Phone number must have at least 7 digits').max(50),
  alternate_phone: z.string().max(50).optional().or(z.literal('')),
  email: z.string().email('Invalid email address').optional().or(z.literal('')),
  address: z.string().optional().or(z.literal('')),
  village: z.string().max(100).optional().or(z.literal('')),
  taluka: z.string().max(100).optional().or(z.literal('')),
  district: z.string().max(100).optional().or(z.literal('')),
  state: z.string().max(100).optional().or(z.literal('')),
  pincode: z.string().max(20).optional().or(z.literal('')),
  tax_id: z.string().max(100).optional().or(z.literal('')),
  notes: z.string().optional().or(z.literal('')),
  is_active: z.boolean().optional(),
});

type CustomerFormData = z.infer<typeof customerFormSchema>;

interface CustomerFormModalProps {
  isOpen: boolean;
  onClose: () => void;
  customer?: Customer | null;
  onSuccess?: (customer: Customer) => void;
}

export const CustomerFormModal: React.FC<CustomerFormModalProps> = ({
  isOpen,
  onClose,
  customer,
  onSuccess,
}) => {
  const isEditing = !!customer;
  const createMutation = useCreateCustomer();
  const updateMutation = useUpdateCustomer();

  const {
    register,
    handleSubmit,
    reset,
    formState: { errors, isSubmitting },
  } = useForm<CustomerFormData>({
    resolver: zodResolver(customerFormSchema),
    defaultValues: {
      name: '',
      customer_type: 'FARMER',
      code: '',
      phone: '',
      alternate_phone: '',
      email: '',
      address: '',
      village: '',
      taluka: '',
      district: '',
      state: '',
      pincode: '',
      tax_id: '',
      notes: '',
      is_active: true,
    },
  });

  useEffect(() => {
    if (customer) {
      reset({
        name: customer.name,
        customer_type: customer.customer_type,
        code: customer.code || '',
        phone: customer.phone,
        alternate_phone: customer.alternate_phone || '',
        email: customer.email || '',
        address: customer.address || '',
        village: customer.village || '',
        taluka: customer.taluka || '',
        district: customer.district || '',
        state: customer.state || '',
        pincode: customer.pincode || '',
        tax_id: customer.tax_id || '',
        notes: customer.notes || '',
        is_active: customer.is_active,
      });
    } else {
      reset({
        name: '',
        customer_type: 'FARMER',
        code: '',
        phone: '',
        alternate_phone: '',
        email: '',
        address: '',
        village: '',
        taluka: '',
        district: '',
        state: '',
        pincode: '',
        tax_id: '',
        notes: '',
        is_active: true,
      });
    }
  }, [customer, reset, isOpen]);

  const onSubmit = async (data: CustomerFormData) => {
    const payload = {
      name: data.name.trim(),
      customer_type: data.customer_type,
      phone: data.phone.trim(),
      alternate_phone: data.alternate_phone?.trim() || null,
      email: data.email?.trim() || null,
      address: data.address?.trim() || null,
      village: data.village?.trim() || null,
      taluka: data.taluka?.trim() || null,
      district: data.district?.trim() || null,
      state: data.state?.trim() || null,
      pincode: data.pincode?.trim() || null,
      tax_id: data.tax_id?.trim() || null,
      notes: data.notes?.trim() || null,
      code: data.code?.trim() || undefined,
    };

    try {
      if (isEditing && customer) {
        const result = await updateMutation.mutateAsync({
          id: customer.id,
          data: {
            ...payload,
            is_active: data.is_active,
          },
        });
        onSuccess?.(result);
      } else {
        const result = await createMutation.mutateAsync(payload);
        onSuccess?.(result);
      }
      onClose();
    } catch {
      // Error handled by mutation state
    }
  };

  const mutationError = isEditing ? updateMutation.error : createMutation.error;
  const isPending = createMutation.isPending || updateMutation.isPending || isSubmitting;

  return (
    <Modal
      isOpen={isOpen}
      onClose={onClose}
      title={isEditing ? `Edit Customer: ${customer?.name}` : 'Register New Customer'}
      maxWidth="xl"
    >
      <form onSubmit={handleSubmit(onSubmit)} className="space-y-4">
        {mutationError && (
          <ErrorAlert
            title="Failed to save customer"
            message={
              mutationError instanceof Error
                ? mutationError.message
                : 'An unexpected error occurred while saving.'
            }
          />
        )}

        {/* Primary Identification */}
        <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
          <Input
            label="Customer Name *"
            placeholder="e.g. Ramesh Patil or Kisan Agro Ltd"
            {...register('name')}
            error={errors.name?.message}
          />

          <Select
            label="Customer Type *"
            options={customerTypeOptions}
            {...register('customer_type')}
            error={errors.customer_type?.message}
          />
        </div>

        <div className="grid grid-cols-1 md:grid-cols-3 gap-4">
          <Input
            label="Customer Code"
            placeholder="Auto-generated if left blank"
            {...register('code')}
            error={errors.code?.message}
          />

          <Input
            label="Primary Phone *"
            placeholder="e.g. 9876543210"
            {...register('phone')}
            error={errors.phone?.message}
          />

          <Input
            label="Alternate Phone"
            placeholder="Optional secondary contact"
            {...register('alternate_phone')}
            error={errors.alternate_phone?.message}
          />
        </div>

        <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
          <Input
            label="Email Address"
            type="email"
            placeholder="e.g. contact@kisanagro.com"
            {...register('email')}
            error={errors.email?.message}
          />

          <Input
            label="Tax ID / PAN / GSTIN / Aadhaar"
            placeholder="e.g. ABCDE1234F"
            {...register('tax_id')}
            error={errors.tax_id?.message}
          />
        </div>

        {/* Address & Location */}
        <div className="pt-2 border-t border-gray-100">
          <h4 className="text-xs font-semibold text-gray-500 uppercase tracking-wider mb-2">
            Address & Geography
          </h4>
          <div className="space-y-3">
            <div>
              <label className="block text-sm font-medium text-gray-700 mb-1">
                Street / Premises Address
              </label>
              <textarea
                className="w-full rounded-md border border-gray-300 shadow-sm px-3 py-2 text-sm focus:border-blue-500 focus:outline-none focus:ring-1 focus:ring-blue-500"
                rows={2}
                placeholder="Full physical address"
                {...register('address')}
              />
            </div>

            <div className="grid grid-cols-2 md:grid-cols-4 gap-3">
              <Input
                label="Village / Town"
                placeholder="Village"
                {...register('village')}
                error={errors.village?.message}
              />
              <Input
                label="Taluka / Tehsil"
                placeholder="Taluka"
                {...register('taluka')}
                error={errors.taluka?.message}
              />
              <Input
                label="District"
                placeholder="District"
                {...register('district')}
                error={errors.district?.message}
              />
              <Input
                label="State"
                placeholder="State"
                {...register('state')}
                error={errors.state?.message}
              />
            </div>

            <div className="w-1/2 md:w-1/4">
              <Input
                label="Postal / PIN Code"
                placeholder="e.g. 411001"
                {...register('pincode')}
                error={errors.pincode?.message}
              />
            </div>
          </div>
        </div>

        {/* Operational Notes */}
        <div>
          <label className="block text-sm font-medium text-gray-700 mb-1">
            Operational Notes / Preferences
          </label>
          <textarea
            className="w-full rounded-md border border-gray-300 shadow-sm px-3 py-2 text-sm focus:border-blue-500 focus:outline-none focus:ring-1 focus:ring-blue-500"
            rows={2}
            placeholder="Special billing, handling, or gate pass requirements"
            {...register('notes')}
          />
        </div>

        {/* Active status toggle when editing */}
        {isEditing && (
          <div className="flex items-center space-x-2 pt-1">
            <input
              type="checkbox"
              id="is_active"
              className="h-4 w-4 rounded border-gray-300 text-blue-600 focus:ring-blue-500"
              {...register('is_active')}
            />
            <label htmlFor="is_active" className="text-sm font-medium text-gray-700">
              Active Customer Account
            </label>
          </div>
        )}

        <div className="flex justify-end space-x-3 pt-4 border-t border-gray-200">
          <Button variant="secondary" onClick={onClose} type="button" disabled={isPending}>
            Cancel
          </Button>
          <Button type="submit" isLoading={isPending}>
            {isEditing ? 'Save Changes' : 'Register Customer'}
          </Button>
        </div>
      </form>
    </Modal>
  );
};
