import React, { useState } from 'react';
import { useForm } from 'react-hook-form';
import { zodResolver } from '@hookform/resolvers/zod';
import { z } from 'zod';
import { Truck, Scale } from 'lucide-react';
import { Modal } from '../common/Modal';
import { Input } from '../common/Input';
import { Button } from '../common/Button';
import { ErrorAlert } from '../common/ErrorAlert';
import { OutwardDispatchResponse, DispatchLogisticsUpdate } from '../../types/outward';
import { useUpdateDispatchLogistics } from '../../hooks/useOutward';
import {
  isValidDecimal,
  compareDecimals,
  subtractDecimals,
  formatDecimal,
} from '../../utils/decimal';

const logisticsSchema = z.object({
  vehicle_number: z.string().min(1, 'Vehicle registration number is required').max(50),
  driver_name: z.string().min(1, 'Driver full name is required').max(100),
  driver_phone: z.string().max(20).optional().or(z.literal('')),
  transporter_name: z.string().max(100).optional().or(z.literal('')),
  weighbridge_slip_number: z.string().max(50).optional().or(z.literal('')),
  gross_weight: z
    .string()
    .optional()
    .or(z.literal(''))
    .refine((val) => !val || (isValidDecimal(val) && compareDecimals(val, '0') >= 0), 'Must be >= 0'),
  tare_weight: z
    .string()
    .optional()
    .or(z.literal(''))
    .refine((val) => !val || (isValidDecimal(val) && compareDecimals(val, '0') >= 0), 'Must be >= 0'),
  weight_unit: z.string().min(1).default('KG'),
  remarks: z.string().optional().or(z.literal('')),
});

type LogisticsFormData = z.infer<typeof logisticsSchema>;

interface DispatchLogisticsModalProps {
  isOpen: boolean;
  onClose: () => void;
  dispatch: OutwardDispatchResponse;
  onSuccess?: () => void;
}

export const DispatchLogisticsModal: React.FC<DispatchLogisticsModalProps> = ({
  isOpen,
  onClose,
  dispatch,
  onSuccess,
}) => {
  const [backendError, setBackendError] = useState<string | null>(null);
  const updateLogisticsMutation = useUpdateDispatchLogistics();

  const {
    register,
    handleSubmit,
    reset,
    watch,
    formState: { errors },
  } = useForm<LogisticsFormData>({
    resolver: zodResolver(logisticsSchema),
    defaultValues: {
      vehicle_number: dispatch.vehicle_number || '',
      driver_name: dispatch.driver_name || '',
      driver_phone: dispatch.driver_phone || '',
      transporter_name: dispatch.transporter_name || '',
      weighbridge_slip_number: dispatch.weighbridge_slip_number || '',
      gross_weight: dispatch.gross_weight ? String(dispatch.gross_weight) : '',
      tare_weight: dispatch.tare_weight ? String(dispatch.tare_weight) : '',
      weight_unit: dispatch.weight_unit || 'KG',
      remarks: dispatch.remarks || '',
    },
  });

  React.useEffect(() => {
    if (isOpen) {
      setBackendError(null);
      reset({
        vehicle_number: dispatch.vehicle_number || '',
        driver_name: dispatch.driver_name || '',
        driver_phone: dispatch.driver_phone || '',
        transporter_name: dispatch.transporter_name || '',
        weighbridge_slip_number: dispatch.weighbridge_slip_number || '',
        gross_weight: dispatch.gross_weight ? String(dispatch.gross_weight) : '',
        tare_weight: dispatch.tare_weight ? String(dispatch.tare_weight) : '',
        weight_unit: dispatch.weight_unit || 'KG',
        remarks: dispatch.remarks || '',
      });
    }
  }, [isOpen, dispatch, reset]);

  const watchedGross = watch('gross_weight');
  const watchedTare = watch('tare_weight');

  const hasBothWeights = Boolean(watchedGross && watchedTare && isValidDecimal(watchedGross) && isValidDecimal(watchedTare));
  const isGrossGteTare = hasBothWeights ? compareDecimals(watchedGross, watchedTare) >= 0 : true;
  const derivedNet = hasBothWeights && isGrossGteTare ? subtractDecimals(watchedGross, watchedTare) : '0';

  const onSubmit = async (data: LogisticsFormData) => {
    setBackendError(null);
    if (data.gross_weight && data.tare_weight && !isGrossGteTare) {
      setBackendError('Gross weight must be greater than or equal to Tare weight.');
      return;
    }

    try {
      const payload: DispatchLogisticsUpdate = {
        vehicle_number: data.vehicle_number.trim(),
        driver_name: data.driver_name.trim(),
        driver_phone: data.driver_phone?.trim() || null,
        transporter_name: data.transporter_name?.trim() || null,
        weighbridge_slip_number: data.weighbridge_slip_number?.trim() || null,
        gross_weight: data.gross_weight || null,
        tare_weight: data.tare_weight || null,
        weight_unit: data.weight_unit,
        remarks: data.remarks?.trim() || null,
      };

      await updateLogisticsMutation.mutateAsync({
        id: dispatch.id,
        data: payload,
      });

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
      setBackendError('Failed to update dispatch logistics.');
    }
  };

  return (
    <Modal
      isOpen={isOpen}
      onClose={onClose}
      title={`Update Logistics & Weighbridge for ${dispatch.dispatch_number}`}
      description="Record vehicle registration, driver details, and dock weighbridge scale readings."
      maxWidth="lg"
    >
      <form onSubmit={handleSubmit(onSubmit)} className="space-y-5">
        {backendError && <ErrorAlert title="Logistics Update Error" message={backendError} />}

        {/* Transport Vehicle & Driver */}
        <div className="bg-slate-50 p-4 rounded-lg border border-slate-200 space-y-3">
          <h3 className="text-xs font-semibold uppercase tracking-wider text-slate-700">
            Transport Carrier & Driver
          </h3>
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
            <Input
              label="Vehicle Registration #"
              required
              placeholder="e.g. MH-15-EG-4521"
              error={errors.vehicle_number?.message}
              {...register('vehicle_number')}
            />
            <Input
              label="Driver Name"
              required
              placeholder="e.g. Ramesh Patil"
              error={errors.driver_name?.message}
              {...register('driver_name')}
            />
            <Input
              label="Driver Phone"
              placeholder="e.g. +91 98220 12345"
              error={errors.driver_phone?.message}
              {...register('driver_phone')}
            />
            <Input
              label="Transport Company"
              placeholder="e.g. Maharashtra Cold Logistics"
              error={errors.transporter_name?.message}
              {...register('transporter_name')}
            />
          </div>
        </div>

        {/* Weighbridge Scale Readings */}
        <div className="bg-slate-50 p-4 rounded-lg border border-slate-200 space-y-3">
          <div className="flex items-center gap-2">
            <Scale className="h-4 w-4 text-indigo-600" />
            <h3 className="text-xs font-semibold uppercase tracking-wider text-slate-700">
              Dock Scale Weighbridge Figures
            </h3>
          </div>

          <div className="grid grid-cols-1 sm:grid-cols-3 gap-3">
            <Input
              label="Gross Weight (Loaded)"
              placeholder="e.g. 14500.00"
              error={errors.gross_weight?.message}
              {...register('gross_weight')}
            />
            <Input
              label="Tare Weight (Empty)"
              placeholder="e.g. 4500.00"
              error={errors.tare_weight?.message}
              {...register('tare_weight')}
            />
            <div className="p-3 bg-indigo-50 border border-indigo-200 rounded-lg flex flex-col justify-center text-center">
              <span className="text-[10px] font-semibold text-indigo-900 uppercase tracking-wider block">
                Derived Net Weight
              </span>
              <span className="text-sm font-bold text-indigo-700 font-mono mt-0.5">
                {formatDecimal(derivedNet)} KG
              </span>
              {!isGrossGteTare && (
                <span className="text-[10px] text-rose-600 font-medium mt-0.5">
                  Gross must be &ge; Tare
                </span>
              )}
            </div>
          </div>

          <Input
            label="Weighbridge Slip #"
            placeholder="e.g. WB-OUT-9921"
            error={errors.weighbridge_slip_number?.message}
            {...register('weighbridge_slip_number')}
          />
        </div>

        <Input
          label="Operational Remarks"
          placeholder="e.g. Outward gate clearance requested"
          error={errors.remarks?.message}
          {...register('remarks')}
        />

        {/* Actions */}
        <div className="flex items-center justify-end gap-3 pt-3 border-t border-slate-200">
          <Button type="button" variant="outline" onClick={onClose} disabled={updateLogisticsMutation.isPending}>
            Cancel
          </Button>
          <Button type="submit" isLoading={updateLogisticsMutation.isPending}>
            <Truck className="h-4 w-4 mr-2" />
            Save Logistics & Weights
          </Button>
        </div>
      </form>
    </Modal>
  );
};
