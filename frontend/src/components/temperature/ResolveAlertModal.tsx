import React, { useState } from 'react';
import { Modal } from '../common/Modal';
import { Button } from '../common/Button';
import { TemperatureAlertResponse } from '../../types/temperature';
import { CheckCircle } from 'lucide-react';

interface ResolveAlertModalProps {
  isOpen: boolean;
  onClose: () => void;
  alert: TemperatureAlertResponse | null;
  onResolve: (alertId: string, notes: string) => Promise<void>;
}

export const ResolveAlertModal: React.FC<ResolveAlertModalProps> = ({
  isOpen,
  onClose,
  alert,
  onResolve,
}) => {
  const [notes, setNotes] = useState<string>('');
  const [error, setError] = useState<string | null>(null);
  const [isSubmitting, setIsSubmitting] = useState<boolean>(false);

  if (!alert) return null;

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);

    if (notes.trim().length < 3) {
      setError('Resolution notes are mandatory and must be at least 3 characters.');
      return;
    }

    setIsSubmitting(true);
    try {
      await onResolve(alert.id, notes.trim());
      setNotes('');
      onClose();
    } catch (err: any) {
      const msg = err.response?.data?.detail || err.message || 'Failed to resolve temperature alert.';
      setError(typeof msg === 'string' ? msg : JSON.stringify(msg));
    } finally {
      setIsSubmitting(false);
    }
  };

  return (
    <Modal
      isOpen={isOpen}
      onClose={onClose}
      title="Resolve Temperature Alert"
      description="Record managerial sign-off and corrective actions taken to bring chamber conditions back to nominal."
      maxWidth="md"
    >
      <form onSubmit={handleSubmit} className="space-y-4 pt-2">
        {error && (
          <div className="p-3 text-xs bg-rose-50 text-rose-700 rounded-xl border border-rose-200">
            {error}
          </div>
        )}

        {/* Alert Details Summary */}
        <div className="p-3.5 rounded-xl bg-slate-50 border border-slate-200/80 space-y-1.5 text-xs">
          <div className="flex items-center justify-between font-semibold text-slate-900">
            <span>{alert.location_name} ({alert.location_code})</span>
            <span className="text-rose-600 font-mono font-bold">
              {Number(alert.latest_temperature).toFixed(2)}° {alert.unit === 'CELSIUS' ? 'C' : 'F'} ({alert.condition})
            </span>
          </div>
          <div className="text-slate-500 flex justify-between">
            <span>Warehouse: {alert.warehouse_name || 'Warehouse'}</span>
            <span>Target: {alert.min_threshold}° to {alert.max_threshold}°</span>
          </div>
          <div className="text-[11px] text-slate-400">
            Triggered at: {new Date(alert.triggered_at).toLocaleString()} • Repeated {alert.occurrences_count} times
          </div>
        </div>

        {/* Mandatory Resolution Notes */}
        <div>
          <label className="block text-xs font-semibold text-slate-700 mb-1">
            Corrective Action & Resolution Notes <span className="text-rose-500">*</span>
          </label>
          <textarea
            value={notes}
            onChange={(e) => setNotes(e.target.value)}
            rows={3}
            className="w-full text-xs rounded-xl border border-slate-200 p-3 bg-white focus:outline-none focus:ring-2 focus:ring-slate-900/10 focus:border-slate-900"
            placeholder="e.g. Evaporator fan replaced, sensor verified, nominal 2.2°C achieved."
            required
            autoFocus
          />
          <p className="text-[11px] text-slate-400 mt-1">
            Minimum 3 characters required. Notes are stored permanently for cold-chain compliance audits.
          </p>
        </div>

        <div className="flex justify-end gap-2 pt-3 border-t border-slate-100">
          <Button type="button" variant="secondary" onClick={onClose} disabled={isSubmitting}>
            Cancel
          </Button>
          <Button type="submit" disabled={isSubmitting} className="inline-flex items-center gap-1.5">
            <CheckCircle className="w-4 h-4" />
            {isSubmitting ? 'Resolving...' : 'Confirm Resolution'}
          </Button>
        </div>
      </form>
    </Modal>
  );
};
