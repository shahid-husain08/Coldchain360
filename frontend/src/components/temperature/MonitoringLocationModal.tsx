import React, { useState, useEffect } from 'react';
import { Modal } from '../common/Modal';
import { Button } from '../common/Button';
import { Input } from '../common/Input';
import {
  MonitoringLocationResponse,
  MonitoringLocationCreate,
  MonitoringLocationUpdate,
  TemperatureUnit,
} from '../../types/temperature';
import { useWarehouses, useWarehouseTree } from '../../hooks/useWarehouses';
import { ChamberTree } from '../../types/warehouse';

interface MonitoringLocationModalProps {
  isOpen: boolean;
  onClose: () => void;
  location?: MonitoringLocationResponse | null;
  onSubmitCreate: (data: MonitoringLocationCreate) => Promise<void>;
  onSubmitUpdate: (id: string, data: MonitoringLocationUpdate) => Promise<void>;
}

export const MonitoringLocationModal: React.FC<MonitoringLocationModalProps> = ({
  isOpen,
  onClose,
  location,
  onSubmitCreate,
  onSubmitUpdate,
}) => {
  const isEditing = !!location;
  const { data: warehouses = [] } = useWarehouses(true);

  const [warehouseId, setWarehouseId] = useState<string>('');
  const [chamberId, setChamberId] = useState<string>('');
  const [name, setName] = useState<string>('');
  const [code, setCode] = useState<string>('');
  const [minTemp, setMinTemp] = useState<string>('0.00');
  const [maxTemp, setMaxTemp] = useState<string>('4.00');
  const [unit, setUnit] = useState<TemperatureUnit>('CELSIUS');
  const [description, setDescription] = useState<string>('');
  const [isActive, setIsActive] = useState<boolean>(true);
  const [error, setError] = useState<string | null>(null);
  const [isSubmitting, setIsSubmitting] = useState<boolean>(false);

  // Fetch chambers for selected warehouse
  const { data: selectedWarehouse } = useWarehouseTree(warehouseId);

  useEffect(() => {
    if (isOpen) {
      if (location) {
        setWarehouseId(location.warehouse_id);
        setChamberId(location.chamber_id || '');
        setName(location.name);
        setCode(location.code);
        setMinTemp(String(location.min_temperature));
        setMaxTemp(String(location.max_temperature));
        setUnit(location.unit);
        setDescription(location.description || '');
        setIsActive(location.is_active);
      } else {
        setWarehouseId((prev) => prev || warehouses[0]?.id || '');
        setChamberId('');
        setName('');
        setCode('');
        setMinTemp('0.00');
        setMaxTemp('4.00');
        setUnit('CELSIUS');
        setDescription('');
        setIsActive(true);
      }
      setError(null);
    }
  }, [isOpen, location?.id, warehouses]);

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);

    const min = parseFloat(minTemp);
    const max = parseFloat(maxTemp);

    if (isNaN(min) || isNaN(max)) {
      setError('Please provide valid numbers for minimum and maximum temperatures.');
      return;
    }

    if (min > max) {
      setError('Minimum temperature threshold cannot exceed maximum temperature threshold.');
      return;
    }

    if (!name.trim()) {
      setError('Monitoring point name is required.');
      return;
    }

    if (!isEditing && !code.trim()) {
      setError('Monitoring point code is required.');
      return;
    }

    if (!isEditing && !warehouseId) {
      setError('Warehouse selection is required.');
      return;
    }

    setIsSubmitting(true);
    try {
      if (isEditing && location) {
        await onSubmitUpdate(location.id, {
          name: name.trim(),
          min_temperature: min,
          max_temperature: max,
          unit,
          is_active: isActive,
          description: description.trim() || undefined,
        });
      } else {
        await onSubmitCreate({
          warehouse_id: warehouseId,
          chamber_id: chamberId || undefined,
          name: name.trim(),
          code: code.trim().toUpperCase(),
          min_temperature: min,
          max_temperature: max,
          unit,
          description: description.trim() || undefined,
        });
      }
      onClose();
    } catch (err: any) {
      const msg = err.response?.data?.detail || err.message || 'Failed to save monitoring location.';
      setError(typeof msg === 'string' ? msg : JSON.stringify(msg));
    } finally {
      setIsSubmitting(false);
    }
  };

  return (
    <Modal
      isOpen={isOpen}
      onClose={onClose}
      title={isEditing ? 'Edit Monitoring Point' : 'Configure New Monitoring Point'}
      description="Define cold zones, assign to physical chambers, and configure allowable temperature limits."
      maxWidth="md"
    >
      <form onSubmit={handleSubmit} className="space-y-4 pt-2">
        {error && (
          <div className="p-3 text-xs bg-rose-50 text-rose-700 rounded-xl border border-rose-200">
            {error}
          </div>
        )}

        {/* Facility selection (disabled on edit) */}
        {!isEditing && (
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
            <div>
              <label className="block text-xs font-semibold text-slate-700 mb-1">
                Warehouse <span className="text-rose-500">*</span>
              </label>
              <select
                value={warehouseId}
                onChange={(e) => {
                  setWarehouseId(e.target.value);
                  setChamberId('');
                }}
                className="w-full text-xs rounded-xl border border-slate-200 px-3 py-2 bg-white focus:outline-none focus:ring-2 focus:ring-slate-900/10 focus:border-slate-900"
                required
              >
                <option value="">Select Warehouse</option>
                {warehouses.map((wh) => (
                  <option key={wh.id} value={wh.id}>
                    {wh.name} ({wh.code})
                  </option>
                ))}
              </select>
            </div>

            <div>
              <label className="block text-xs font-semibold text-slate-700 mb-1">
                Chamber (Optional)
              </label>
              <select
                value={chamberId}
                onChange={(e) => setChamberId(e.target.value)}
                className="w-full text-xs rounded-xl border border-slate-200 px-3 py-2 bg-white focus:outline-none focus:ring-2 focus:ring-slate-900/10 focus:border-slate-900"
              >
                <option value="">Entire Facility / Dock</option>
                {selectedWarehouse?.chambers?.map((ch: ChamberTree) => (
                  <option key={ch.id} value={ch.id}>
                    {ch.name} ({ch.code})
                  </option>
                ))}
              </select>
            </div>
          </div>
        )}

        {/* Name and Code */}
        <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
          <div>
            <label className="block text-xs font-semibold text-slate-700 mb-1">
              Point Name <span className="text-rose-500">*</span>
            </label>
            <Input
              value={name}
              onChange={(e) => setName(e.target.value)}
              placeholder="e.g. Chamber 1 Central Zone"
              required
            />
          </div>

          <div>
            <label className="block text-xs font-semibold text-slate-700 mb-1">
              Point Code {!isEditing && <span className="text-rose-500">*</span>}
            </label>
            <Input
              value={code}
              onChange={(e) => setCode(e.target.value)}
              placeholder="e.g. CH1-S01"
              disabled={isEditing}
              required={!isEditing}
            />
          </div>
        </div>

        {/* Temperature Thresholds */}
        <div className="grid grid-cols-1 sm:grid-cols-3 gap-3">
          <div>
            <label className="block text-xs font-semibold text-slate-700 mb-1">
              Min Temp <span className="text-rose-500">*</span>
            </label>
            <Input
              type="number"
              step="0.01"
              value={minTemp}
              onChange={(e) => setMinTemp(e.target.value)}
              required
            />
          </div>

          <div>
            <label className="block text-xs font-semibold text-slate-700 mb-1">
              Max Temp <span className="text-rose-500">*</span>
            </label>
            <Input
              type="number"
              step="0.01"
              value={maxTemp}
              onChange={(e) => setMaxTemp(e.target.value)}
              required
            />
          </div>

          <div>
            <label className="block text-xs font-semibold text-slate-700 mb-1">
              Unit
            </label>
            <select
              value={unit}
              onChange={(e) => setUnit(e.target.value as TemperatureUnit)}
              className="w-full text-xs rounded-xl border border-slate-200 px-3 py-2 bg-white focus:outline-none focus:ring-2 focus:ring-slate-900/10 focus:border-slate-900"
            >
              <option value="CELSIUS">°Celsius (°C)</option>
              <option value="FAHRENHEIT">°Fahrenheit (°F)</option>
            </select>
          </div>
        </div>

        {/* Description */}
        <div>
          <label className="block text-xs font-semibold text-slate-700 mb-1">
            Description & Placement Notes
          </label>
          <textarea
            value={description}
            onChange={(e) => setDescription(e.target.value)}
            rows={2}
            className="w-full text-xs rounded-xl border border-slate-200 p-3 bg-white focus:outline-none focus:ring-2 focus:ring-slate-900/10 focus:border-slate-900"
            placeholder="e.g. Wall mount at 1.8m height near south evaporator airflow"
          />
        </div>

        {/* Active Toggle (Edit only) */}
        {isEditing && (
          <div className="flex items-center gap-2 pt-1">
            <input
              type="checkbox"
              id="is_active_toggle"
              checked={isActive}
              onChange={(e) => setIsActive(e.target.checked)}
              className="rounded border-slate-300 text-slate-900 focus:ring-slate-900"
            />
            <label htmlFor="is_active_toggle" className="text-xs font-medium text-slate-700 cursor-pointer">
              Active monitoring point
            </label>
          </div>
        )}

        <div className="flex justify-end gap-2 pt-3 border-t border-slate-100">
          <Button type="button" variant="secondary" onClick={onClose} disabled={isSubmitting}>
            Cancel
          </Button>
          <Button type="submit" disabled={isSubmitting}>
            {isSubmitting ? 'Saving...' : isEditing ? 'Update Point' : 'Create Point'}
          </Button>
        </div>
      </form>
    </Modal>
  );
};
