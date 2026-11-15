import React from 'react';
import {
  Clock,
  User,
  ArrowDownCircle,
  ArrowUpCircle,
  CheckCircle2,
  Filter,
} from 'lucide-react';
import {
  TemperatureReadingResponse,
  TemperatureCondition,
  MonitoringLocationResponse,
} from '../../types/temperature';
import { Badge } from '../common/Badge';

interface TemperatureReadingsTableProps {
  readings: TemperatureReadingResponse[];
  locations: MonitoringLocationResponse[];
  isLoading: boolean;
  selectedLocationFilter: string;
  onLocationFilterChange: (id: string) => void;
  selectedConditionFilter: string;
  onConditionFilterChange: (cond: string) => void;
}

export const TemperatureReadingsTable: React.FC<TemperatureReadingsTableProps> = ({
  readings,
  locations,
  isLoading,
  selectedLocationFilter,
  onLocationFilterChange,
  selectedConditionFilter,
  onConditionFilterChange,
}) => {
  const renderConditionBadge = (condition: TemperatureCondition) => {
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
    }
  };

  return (
    <div className="bg-white rounded-2xl border border-slate-200/80 shadow-sm overflow-hidden">
      <div className="p-5 border-b border-slate-100 flex flex-col md:flex-row md:items-center justify-between gap-4">
        <div>
          <h2 className="text-base font-semibold text-slate-900">
            Observation Log & Readings Ledger
          </h2>
          <p className="text-xs text-slate-500 mt-0.5">
            Immutable chronological record of temperature checks with operator attribution
          </p>
        </div>

        {/* Filters */}
        <div className="flex flex-wrap items-center gap-2">
          <div className="flex items-center gap-1.5 text-xs text-slate-500 mr-1">
            <Filter className="w-3.5 h-3.5" />
            <span>Filters:</span>
          </div>

          <select
            value={selectedLocationFilter}
            onChange={(e) => onLocationFilterChange(e.target.value)}
            className="text-xs rounded-xl border border-slate-200 px-2.5 py-1.5 bg-white text-slate-700 focus:outline-none focus:ring-2 focus:ring-slate-900/10"
          >
            <option value="">All Monitoring Points</option>
            {locations.map((loc) => (
              <option key={loc.id} value={loc.id}>
                {loc.name} ({loc.code})
              </option>
            ))}
          </select>

          <select
            value={selectedConditionFilter}
            onChange={(e) => onConditionFilterChange(e.target.value)}
            className="text-xs rounded-xl border border-slate-200 px-2.5 py-1.5 bg-white text-slate-700 focus:outline-none focus:ring-2 focus:ring-slate-900/10"
          >
            <option value="">All Conditions</option>
            <option value="NORMAL">Normal Only</option>
            <option value="BELOW_MINIMUM">Below Minimum</option>
            <option value="ABOVE_MAXIMUM">Above Maximum</option>
          </select>
        </div>
      </div>

      <div className="overflow-x-auto">
        <table className="w-full text-left text-xs">
          <thead className="bg-slate-50/80 text-slate-600 uppercase tracking-wider font-semibold border-b border-slate-100">
            <tr>
              <th className="py-3 px-4">Observation Time</th>
              <th className="py-3 px-4">Monitoring Point</th>
              <th className="py-3 px-4">Facility / Chamber</th>
              <th className="py-3 px-4">Reading</th>
              <th className="py-3 px-4">Condition</th>
              <th className="py-3 px-4">Thresholds Snapshot</th>
              <th className="py-3 px-4">Recorded By</th>
              <th className="py-3 px-4">Remarks</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-slate-100 text-slate-700">
            {isLoading ? (
              <tr>
                <td colSpan={8} className="py-12 text-center text-slate-400">
                  <div className="inline-flex items-center gap-2">
                    <div className="w-4 h-4 border-2 border-slate-300 border-t-slate-600 rounded-full animate-spin" />
                    Loading temperature readings...
                  </div>
                </td>
              </tr>
            ) : readings.length === 0 ? (
              <tr>
                <td colSpan={8} className="py-12 text-center text-slate-400">
                  No temperature observations found matching the selected criteria.
                </td>
              </tr>
            ) : (
              readings.map((reading) => {
                const isAbnormal = reading.condition !== 'NORMAL';
                return (
                  <tr
                    key={reading.id}
                    className={`hover:bg-slate-50/50 transition-colors ${
                      isAbnormal ? 'bg-rose-50/20' : ''
                    }`}
                  >
                    <td className="py-3 px-4 whitespace-nowrap">
                      <div className="font-medium text-slate-900">
                        {new Date(reading.recorded_at).toLocaleDateString([], {
                          month: 'short',
                          day: 'numeric',
                          year: 'numeric',
                        })}
                      </div>
                      <div className="text-[11px] text-slate-400 flex items-center gap-1 mt-0.5">
                        <Clock className="w-3 h-3" />
                        {new Date(reading.recorded_at).toLocaleTimeString([], {
                          hour: '2-digit',
                          minute: '2-digit',
                        })}
                      </div>
                    </td>
                    <td className="py-3 px-4 font-medium text-slate-900">
                      <div>{reading.location_name || 'Point'}</div>
                      <div className="text-[11px] font-mono text-slate-400">
                        {reading.location_code}
                      </div>
                    </td>
                    <td className="py-3 px-4">
                      <div>{reading.warehouse_name || 'Warehouse'}</div>
                      <div className="text-[11px] text-slate-500">
                        {reading.chamber_name || 'Facility'}
                      </div>
                    </td>
                    <td className="py-3 px-4">
                      <span className="font-mono font-bold text-sm text-slate-900">
                        {Number(reading.temperature).toFixed(2)}°{' '}
                        {reading.unit === 'CELSIUS' ? 'C' : 'F'}
                      </span>
                    </td>
                    <td className="py-3 px-4">
                      {renderConditionBadge(reading.condition)}
                    </td>
                    <td className="py-3 px-4 font-mono text-slate-600">
                      [{reading.min_threshold_snapshot}° to {reading.max_threshold_snapshot}°]
                    </td>
                    <td className="py-3 px-4">
                      <div className="flex items-center gap-1.5 text-slate-700">
                        <User className="w-3.5 h-3.5 text-slate-400" />
                        <span className="font-medium">
                          {reading.recorded_by_user_name || 'Operator'}
                        </span>
                      </div>
                    </td>
                    <td className="py-3 px-4 max-w-xs truncate text-slate-500">
                      {reading.remarks || <span className="text-slate-300 italic">—</span>}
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
