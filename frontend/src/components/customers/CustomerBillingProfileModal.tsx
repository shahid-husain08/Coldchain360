import React, { useEffect } from 'react';
import { useForm } from 'react-hook-form';
import { zodResolver } from '@hookform/resolvers/zod';
import { z } from 'zod';
import { Modal } from '../common/Modal';
import { Input } from '../common/Input';
import { Button } from '../common/Button';
import { ErrorAlert } from '../common/ErrorAlert';
import { CustomerBillingProfile } from '../../types/customer';
import { useUpdateCustomerBillingProfile } from '../../hooks/useCustomers';

const billingProfileSchema = z.object({
  legal_name: z.string().max(255).optional().or(z.literal('')),
  trade_name: z.string().max(255).optional().or(z.literal('')),
  gstin: z
    .string()
    .max(15, 'GSTIN cannot exceed 15 characters')
    .regex(/^[0-9]{2}[A-Z]{5}[0-9]{4}[A-Z]{1}[1-9A-Z]{1}Z[0-9A-Z]{1}$|^$/, 'Invalid GSTIN format (e.g. 27ABCDE1234F1Z5)')
    .optional()
    .or(z.literal('')),
  pan: z
    .string()
    .max(10, 'PAN cannot exceed 10 characters')
    .regex(/^[A-Z]{5}[0-9]{4}[A-Z]{1}$|^$/, 'Invalid PAN format (e.g. ABCDE1234F)')
    .optional()
    .or(z.literal('')),
  state_code: z
    .string()
    .max(2, 'State code must be 2 digits')
    .regex(/^[0-9]{2}$|^$/, 'Must be 2-digit GST state code (e.g. 27)')
    .optional()
    .or(z.literal('')),
  billing_address: z.string().optional().or(z.literal('')),
  billing_contact_name: z.string().max(255).optional().or(z.literal('')),
  billing_contact_phone: z.string().max(50).optional().or(z.literal('')),
  billing_contact_email: z.string().email('Invalid email address').optional().or(z.literal('')),
  credit_period_days: z
    .number({ invalid_type_error: 'Credit period must be a number' })
    .min(0, 'Credit period cannot be negative')
    .max(365, 'Credit period cannot exceed 365 days')
    .default(0),
});

type BillingProfileFormData = z.infer<typeof billingProfileSchema>;

interface CustomerBillingProfileModalProps {
  isOpen: boolean;
  onClose: () => void;
  customerId: string;
  customerName: string;
  profile?: CustomerBillingProfile | null;
  onSuccess?: (updated: CustomerBillingProfile) => void;
}

export const CustomerBillingProfileModal: React.FC<CustomerBillingProfileModalProps> = ({
  isOpen,
  onClose,
  customerId,
  customerName,
  profile,
  onSuccess,
}) => {
  const updateMutation = useUpdateCustomerBillingProfile();

  const {
    register,
    handleSubmit,
    reset,
    formState: { errors, isSubmitting },
  } = useForm<BillingProfileFormData>({
    resolver: zodResolver(billingProfileSchema),
    defaultValues: {
      legal_name: '',
      trade_name: '',
      gstin: '',
      pan: '',
      state_code: '',
      billing_address: '',
      billing_contact_name: '',
      billing_contact_phone: '',
      billing_contact_email: '',
      credit_period_days: 0,
    },
  });

  useEffect(() => {
    if (profile) {
      reset({
        legal_name: profile.legal_name || '',
        trade_name: profile.trade_name || '',
        gstin: profile.gstin || '',
        pan: profile.pan || '',
        state_code: profile.state_code || '',
        billing_address: profile.billing_address || '',
        billing_contact_name: profile.billing_contact_name || '',
        billing_contact_phone: profile.billing_contact_phone || '',
        billing_contact_email: profile.billing_contact_email || '',
        credit_period_days: profile.credit_period_days ?? 0,
      });
    } else {
      reset({
        legal_name: '',
        trade_name: '',
        gstin: '',
        pan: '',
        state_code: '',
        billing_address: '',
        billing_contact_name: '',
        billing_contact_phone: '',
        billing_contact_email: '',
        credit_period_days: 0,
      });
    }
  }, [profile, reset, isOpen]);

  const onSubmit = async (data: BillingProfileFormData) => {
    const payload = {
      legal_name: data.legal_name?.trim() || null,
      trade_name: data.trade_name?.trim() || null,
      gstin: data.gstin?.trim().toUpperCase() || null,
      pan: data.pan?.trim().toUpperCase() || null,
      state_code: data.state_code?.trim() || null,
      billing_address: data.billing_address?.trim() || null,
      billing_contact_name: data.billing_contact_name?.trim() || null,
      billing_contact_phone: data.billing_contact_phone?.trim() || null,
      billing_contact_email: data.billing_contact_email?.trim().toLowerCase() || null,
      credit_period_days: Number(data.credit_period_days) || 0,
    };

    try {
      const result = await updateMutation.mutateAsync({
        customerId,
        data: payload,
      });
      onSuccess?.(result);
      onClose();
    } catch {
      // Error handled by mutation state
    }
  };

  const isPending = updateMutation.isPending || isSubmitting;

  return (
    <Modal
      isOpen={isOpen}
      onClose={onClose}
      title={`Billing Profile: ${customerName}`}
      maxWidth="lg"
    >
      <form onSubmit={handleSubmit(onSubmit)} className="space-y-4">
        {updateMutation.error && (
          <ErrorAlert
            title="Failed to update billing profile"
            message={
              updateMutation.error instanceof Error
                ? updateMutation.error.message
                : 'An unexpected error occurred while saving.'
            }
          />
        )}

        {/* GST & Tax Identity */}
        <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
          <Input
            label="Legal Name"
            placeholder="As registered in GST / PAN"
            {...register('legal_name')}
            error={errors.legal_name?.message}
          />

          <Input
            label="Trade Name"
            placeholder="Doing business as..."
            {...register('trade_name')}
            error={errors.trade_name?.message}
          />
        </div>

        <div className="grid grid-cols-1 md:grid-cols-3 gap-4">
          <Input
            label="GSTIN"
            placeholder="27ABCDE1234F1Z5"
            {...register('gstin')}
            error={errors.gstin?.message}
          />

          <Input
            label="PAN"
            placeholder="ABCDE1234F"
            {...register('pan')}
            error={errors.pan?.message}
          />

          <Input
            label="2-digit State Code"
            placeholder="e.g. 27"
            {...register('state_code')}
            error={errors.state_code?.message}
          />
        </div>

        {/* Billing Address */}
        <div>
          <label className="block text-sm font-medium text-gray-700 mb-1">
            Registered Billing Address
          </label>
          <textarea
            className="w-full rounded-md border border-gray-300 shadow-sm px-3 py-2 text-sm focus:border-blue-500 focus:outline-none focus:ring-1 focus:ring-blue-500"
            rows={2}
            placeholder="Official address for tax invoices and statutory reporting"
            {...register('billing_address')}
          />
          {errors.billing_address?.message && (
            <p className="mt-1 text-xs text-red-600">{errors.billing_address.message}</p>
          )}
        </div>

        {/* Accounts / Finance Contact */}
        <div className="pt-2 border-t border-gray-100">
          <h4 className="text-xs font-semibold text-gray-500 uppercase tracking-wider mb-2">
            Accounts & Payment Contact
          </h4>
          <div className="grid grid-cols-1 md:grid-cols-3 gap-4">
            <Input
              label="Contact Person"
              placeholder="Finance officer"
              {...register('billing_contact_name')}
              error={errors.billing_contact_name?.message}
            />

            <Input
              label="Contact Phone"
              placeholder="e.g. 9876543210"
              {...register('billing_contact_phone')}
              error={errors.billing_contact_phone?.message}
            />

            <Input
              label="Billing Email"
              type="email"
              placeholder="invoices@customer.com"
              {...register('billing_contact_email')}
              error={errors.billing_contact_email?.message}
            />
          </div>
        </div>

        {/* Credit Terms */}
        <div className="w-1/2 md:w-1/3">
          <Input
            label="Credit Period (Days)"
            type="number"
            min={0}
            max={365}
            {...register('credit_period_days', { valueAsNumber: true })}
            error={errors.credit_period_days?.message}
          />
          <p className="text-xs text-gray-400 mt-1">Payment grace window after invoice generation</p>
        </div>

        <div className="flex justify-end space-x-3 pt-4 border-t border-gray-200">
          <Button variant="secondary" onClick={onClose} type="button" disabled={isPending}>
            Cancel
          </Button>
          <Button type="submit" isLoading={isPending}>
            Update Billing Profile
          </Button>
        </div>
      </form>
    </Modal>
  );
};
