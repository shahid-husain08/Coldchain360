import React from 'react';
import {
  Thermometer,
  Plus,
  Edit2,
  CheckCircle2,
  ArrowDownCircle,
  ArrowUpCircle,
  Clock,
} from 'lucide-react';
import {
  MonitoringLocationResponse,
  TemperatureCondition,
} from '../../types/temperature';
import { Badge } from '../common/Badge';
import { Button } from '../common/Button';

interface MonitoringLocationsTableProps {
  locations: MonitoringLocationResponse[];
  isLoading: boolean;
  canManage: boolean;
  onRecordReading: (location: MonitoringLocationResponse) => void;
  onEditLocation: (location: MonitoringLocationResponse) => void;
  onAddLocation: () => void;
}

export const MonitoringLocationsTable: React.FC<MonitoringLocationsTableProps> = ({
  locations,
  isLoading,
  canManage,
  onRecordReading,
  onEditLocation,
  onAddLocation,
}) => {
  const renderConditionBadge = (condition?: TemperatureCondition | null) => {
    switch (condition) {
      case 'NORMAL':
        return (
          <Badge variant="success" size="sm" className="inline-flex items-center gap-1">
            <CheckCircle2 className="w-3 h-3" />
            Normal
          </Badge>
        );
      case 'BELOW_MINIMUM':
        return (
          <Badge variant="info" size="sm" className="inline-flex items-center gap-1">
            <ArrowDownCircle className="w-3 h-3" />
            Below Min
          </Badge>
        );
      case 'ABOVE_MAXIMUM':
        return (
          <Badge variant="danger" size="sm" className="inline-flex items-center gap-1">
            <ArrowUpCircle className="w-3 h-3" />
            Above Max
          </Badge>
        );
      default:
        return (
          <Badge variant="neutral" size="sm">
            Not Monitored
          </Badge>
        );
    }
  };

  return (
    <div className="bg-white rounded-2xl border border-slate-200/80 shadow-sm overflow-hidden">
      <div className="p-5 border-b border-slate-100 flex flex-col sm:flex-row sm:items-center justify-between gap-4">
        <div>
          <h2 className="text-base font-semibold text-slate-900">
            Monitoring Points & Thresholds
          </h2>
          <p className="text-xs text-slate-500 mt-0.5">
            Configured cold zones and temperature ranges for this facility
          </p>
        </div>
        {canManage && (
          <Button
            size="sm"
            onClick={onAddLocation}
            className="inline-flex items-center gap-1.5"
          >
            <Plus className="w-4 h-4" />
            Add Monitoring Point
          </Button>
        )}
      </div>

      <div className="overflow-x-auto">
        <table className="w-full text-left text-xs">
          <thead className="bg-slate-50/80 text-slate-600 uppercase tracking-wider font-semibold border-b border-slate-100">
            <tr>
              <th className="py-3 px-4">Code / Zone</th>
              <th className="py-3 px-4">Facility / Chamber</th>
              <th className="py-3 px-4">Acceptable Range</th>
              <th className="py-3 px-4">Latest Observation</th>
              <th className="py-3 px-4">Condition</th>
              <th className="py-3 px-4">Status</th>
              <th className="py-3 px-4 text-right">Actions</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-slate-100 text-slate-700">
            {isLoading ? (
              <tr>
                <td colSpan={7} className="py-12 text-center text-slate-400">
                  <div className="inline-flex items-center gap-2">
                    <div className="w-4 h-4 border-2 border-slate-300 border-t-slate-600 rounded-full animate-spin" />
                    Loading monitoring locations...
                  </div>
                </td>
              </tr>
            ) : locations.length === 0 ? (
              <tr>
                <td colSpan={7} className="py-12 text-center">
                  <div className="flex flex-col items-center justify-center text-slate-400">
                    <Thermometer className="w-10 h-10 mb-2 stroke-1 text-slate-300" />
                    <p className="text-sm font-medium text-slate-600">
                      No monitoring locations configured
                    </p>
                    <p className="text-xs text-slate-400 mt-1">
                      {canManage
                        ? 'Click "Add Monitoring Point" to establish temperature zones.'
                        : 'Contact your warehouse manager to configure monitoring zones.'}
                    </p>
                  </div>
                </td>
              </tr>
            ) : (
              locations.map((loc) => {
                const isOutOfRange =
                  loc.last_condition === 'BELOW_MINIMUM' ||
                  loc.last_condition === 'ABOVE_MAXIMUM';
                return (
                  <tr
                    key={loc.id}
                    className={`hover:bg-slate-50/50 transition-colors ${
                      isOutOfRange ? 'bg-rose-50/20' : ''
                    }`}
                  >
                    <td className="py-3.5 px-4 font-medium text-slate-900">
                      <div>
                        <span className="font-semibold">{loc.name}</span>
                        <div className="text-[11px] font-mono text-slate-400 mt-0.5">
                          {loc.code}
                        </div>
                      </div>
                    </td>
                    <td className="py-3.5 px-4">
                      <div className="text-slate-800 font-medium">
                        {loc.warehouse_name || 'Warehouse'}
                      </div>
                      <div className="text-[11px] text-slate-500">
                        {loc.chamber_name ? `Chamber: ${loc.chamber_name}` : 'Facility Zone'}
                      </div>
                    </td>
                    <td className="py-3.5 px-4">
                      <span className="inline-flex items-center px-2 py-0.5 rounded-md bg-slate-100 font-mono text-slate-800 font-medium">
                        {loc.min_temperature}° to {loc.max_temperature}° {loc.unit === 'CELSIUS' ? 'C' : 'F'}
                      </span>
                    </td>
                    <td className="py-3.5 px-4">
                      {loc.last_reading_value !== null && loc.last_reading_value !== undefined ? (
                        <div>
                          <span className="font-mono font-semibold text-slate-900">
                            {Number(loc.last_reading_value).toFixed(2)}°{' '}
                            {loc.unit === 'CELSIUS' ? 'C' : 'F'}
                          </span>
                          <div className="text-[11px] text-slate-400 flex items-center gap-1 mt-0.5">
                            <Clock className="w-3 h-3" />
                            {loc.last_reading_at
                              ? new Date(loc.last_reading_at).toLocaleTimeString([], {
                                  hour: '2-digit',
                                  minute: '2-digit',
                                })
                              : ''}
                          </div>
                        </div>
                      ) : (
                        <span className="text-slate-400 italic">None</span>
                      )}
                    </td>
                    <td className="py-3.5 px-4">
                      {renderConditionBadge(loc.last_condition)}
                    </td>
                    <td className="py-3.5 px-4">
                      {loc.is_active ? (
                        <Badge variant="neutral" size="sm">Active</Badge>
                      ) : (
                        <Badge variant="neutral" size="sm" className="opacity-60">Disabled</Badge>
                      )}
                    </td>
                    <td className="py-3.5 px-4 text-right">
                      <div className="flex items-center justify-end gap-2">
                        {loc.is_active && (
                          <Button
                            variant="secondary"
                            size="sm"
                            onClick={() => onRecordReading(loc)}
                            className="text-xs h-7 px-2.5"
                          >
                            Log Temp
                          </Button>
                        )}
                        {canManage && (
                          <button
                            onClick={() => onEditLocation(loc)}
                            className="p-1.5 text-slate-400 hover:text-slate-700 rounded-lg hover:bg-slate-100 transition-colors"
                            title="Edit Location Settings"
                          >
                            <Edit2 className="w-3.5 h-3.5" />
                          </button>
                        )}
                      </div>
                    </td>
                  </tr>
                );
              })
            )}
          </tbody>
        </table>
      </div>
    </div>
  );
};
