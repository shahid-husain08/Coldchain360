import React, { useState, useEffect } from 'react';
import { Modal } from '../common/Modal';
import { Button } from '../common/Button';
import { Input } from '../common/Input';
import {
  MonitoringLocationResponse,
  TemperatureReadingCreate,
  TemperatureCondition,
} from '../../types/temperature';
import {
  CheckCircle2,
  ArrowDownCircle,
  ArrowUpCircle,
} from 'lucide-react';

interface RecordTemperatureModalProps {
  isOpen: boolean;
  onClose: () => void;
  location?: MonitoringLocationResponse | null;
  locations?: MonitoringLocationResponse[];
  onSubmitReading: (data: TemperatureReadingCreate) => Promise<void>;
}

export const RecordTemperatureModal: React.FC<RecordTemperatureModalProps> = ({
  isOpen,
  onClose,
  location,
  locations = [],
  onSubmitReading,
}) => {
  const [selectedLocationId, setSelectedLocationId] = useState<string>('');
  const [temperature, setTemperature] = useState<string>('');
  const [remarks, setRemarks] = useState<string>('');
  const [error, setError] = useState<string | null>(null);
  const [isSubmitting, setIsSubmitting] = useState<boolean>(false);

  useEffect(() => {
    if (isOpen) {
      if (location) {
        setSelectedLocationId(location.id);
      } else if (locations && locations.length > 0) {
        setSelectedLocationId((prev) => prev || locations[0].id);
      }
      setTemperature('');
      setRemarks('');
      setError(null);
    }
  }, [isOpen, location?.id]);

  const activeLocation =
    locations.find((l) => l.id === selectedLocationId) || location;

  // Live condition preview calculation
  const evaluatedCondition: TemperatureCondition | null = (() => {
    if (!activeLocation || !temperature.trim() || isNaN(Number(temperature))) {
      return null;
    }
    const val = Number(temperature);
    const min = Number(activeLocation.min_temperature);
    const max = Number(activeLocation.max_temperature);

    if (val < min) return 'BELOW_MINIMUM';
    if (val > max) return 'ABOVE_MAXIMUM';
    return 'NORMAL';
  })();

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);

    if (!selectedLocationId) {
      setError('Please select a monitoring location.');
      return;
    }

    const tempNum = parseFloat(temperature);
    if (isNaN(tempNum)) {
      setError('Please provide a valid temperature value.');
      return;
    }

    setIsSubmitting(true);
    try {
      await onSubmitReading({
        monitoring_location_id: selectedLocationId,
        temperature: tempNum,
        remarks: remarks.trim() || undefined,
      });
      onClose();
    } catch (err: any) {
      const msg = err.response?.data?.detail || err.message || 'Failed to record temperature reading.';
      setError(typeof msg === 'string' ? msg : JSON.stringify(msg));
    } finally {
      setIsSubmitting(false);
    }
  };

  return (
    <Modal
      isOpen={isOpen}
      onClose={onClose}
      title="Record Temperature Observation"
      description="Log manual physical thermometer / gauge readings taken by warehouse floor staff."
      maxWidth="md"
    >
      <form onSubmit={handleSubmit} className="space-y-4 pt-2">
        {error && (
          <div className="p-3 text-xs bg-rose-50 text-rose-700 rounded-xl border border-rose-200">
            {error}
          </div>
        )}

        {/* Location Selector (if not preselected) */}
        {!location && locations.length > 0 && (
          <div>
            <label className="block text-xs font-semibold text-slate-700 mb-1">
              Select Monitoring Zone <span className="text-rose-500">*</span>
            </label>
            <select
              value={selectedLocationId}
              onChange={(e) => setSelectedLocationId(e.target.value)}
              className="w-full text-xs rounded-xl border border-slate-200 px-3 py-2 bg-white focus:outline-none focus:ring-2 focus:ring-slate-900/10 focus:border-slate-900"
              required
            >
              {locations.map((loc) => (
                <option key={loc.id} value={loc.id}>
                  {loc.name} ({loc.code}) — [{loc.min_temperature}° to {loc.max_temperature}° {loc.unit === 'CELSIUS' ? 'C' : 'F'}]
                </option>
              ))}
            </select>
          </div>
        )}

        {/* Configured Thresholds Indicator Banner */}
        {activeLocation && (
          <div className="p-3.5 rounded-xl bg-slate-50 border border-slate-200/80">
            <div className="flex items-center justify-between text-xs">
              <span className="font-semibold text-slate-800">
                {activeLocation.name} ({activeLocation.code})
              </span>
              <span className="font-mono text-slate-600 bg-white px-2 py-0.5 rounded border border-slate-200">
                Target: {activeLocation.min_temperature}° to {activeLocation.max_temperature}°{' '}
                {activeLocation.unit === 'CELSIUS' ? 'C' : 'F'}
              </span>
            </div>
            {activeLocation.description && (
              <p className="text-[11px] text-slate-500 mt-1">
                {activeLocation.description}
              </p>
            )}
          </div>
        )}

        {/* Observed Temperature Input */}
        <div>
          <label className="block text-xs font-semibold text-slate-700 mb-1">
            Observed Temperature ({activeLocation?.unit === 'CELSIUS' ? '°C' : '°F'}){' '}
            <span className="text-rose-500">*</span>
          </label>
          <div className="relative">
            <Input
              type="number"
              step="0.01"
              value={temperature}
              onChange={(e) => setTemperature(e.target.value)}
              placeholder="e.g. 2.4"
              className="pr-12 text-base font-mono"
              required
              autoFocus
            />
            <span className="absolute right-3 top-2.5 text-xs font-semibold text-slate-400">
              {activeLocation?.unit === 'CELSIUS' ? '°C' : '°F'}
            </span>
          </div>
        </div>

        {/* Real-time Condition Evaluation Preview */}
        {evaluatedCondition && (
          <div
            className={`p-3 rounded-xl border text-xs flex items-center justify-between ${
              evaluatedCondition === 'NORMAL'
                ? 'bg-emerald-50 border-emerald-200 text-emerald-800'
                : evaluatedCondition === 'BELOW_MINIMUM'
                ? 'bg-sky-50 border-sky-200 text-sky-800'
                : 'bg-rose-50 border-rose-200 text-rose-800'
            }`}
          >
            <div className="flex items-center gap-2">
              {evaluatedCondition === 'NORMAL' ? (
                <CheckCircle2 className="w-4 h-4 text-emerald-600" />
              ) : evaluatedCondition === 'BELOW_MINIMUM' ? (
                <ArrowDownCircle className="w-4 h-4 text-sky-600" />
              ) : (
                <ArrowUpCircle className="w-4 h-4 text-rose-600" />
              )}
              <span className="font-semibold">
                Evaluation: {evaluatedCondition}
              </span>
            </div>
            <span className="text-[11px]">
              {evaluatedCondition === 'NORMAL'
                ? 'Within safe boundaries'
                : 'Will generate / escalate an operational alert'}
            </span>
          </div>
        )}

        {/* Remarks / Operator Notes */}
        <div>
          <label className="block text-xs font-semibold text-slate-700 mb-1">
            Operator Remarks (Optional)
          </label>
          <textarea
            value={remarks}
            onChange={(e) => setRemarks(e.target.value)}
            rows={2}
            className="w-full text-xs rounded-xl border border-slate-200 p-3 bg-white focus:outline-none focus:ring-2 focus:ring-slate-900/10 focus:border-slate-900"
            placeholder="e.g. Compressor defrost cycle active, doors opened for pallet staging"
          />
        </div>

        <div className="flex justify-end gap-2 pt-3 border-t border-slate-100">
          <Button type="button" variant="secondary" onClick={onClose} disabled={isSubmitting}>
            Cancel
          </Button>
          <Button type="submit" disabled={isSubmitting}>
            {isSubmitting ? 'Recording...' : 'Save Observation'}
          </Button>
        </div>
      </form>
    </Modal>
  );
};
