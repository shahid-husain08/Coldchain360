import React from 'react';
import {
  Thermometer,
  AlertTriangle,
  CheckCircle2,
  Clock,
  Activity,
  AlertCircle,
} from 'lucide-react';
import { TemperatureOverviewResponse } from '../../types/temperature';

interface TemperatureOverviewKPIsProps {
  overview?: TemperatureOverviewResponse;
  isLoading: boolean;
}

export const TemperatureOverviewKPIs: React.FC<TemperatureOverviewKPIsProps> = ({
  overview,
  isLoading,
}) => {
  if (isLoading) {
    return (
      <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-4 gap-4 animate-pulse">
        {[1, 2, 3, 4].map((i) => (
          <div key={i} className="h-28 bg-slate-100 rounded-2xl border border-slate-200" />
        ))}
      </div>
    );
  }

  if (!overview) return null;

  return (
    <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-4 gap-4">
      {/* Active Locations Card */}
      <div className="bg-white p-5 rounded-2xl border border-slate-200/80 shadow-sm flex items-center justify-between">
        <div>
          <p className="text-xs font-semibold text-slate-500 uppercase tracking-wider">
            Monitoring Points
          </p>
          <div className="flex items-baseline gap-2 mt-2">
            <span className="text-2xl font-bold text-slate-900">
              {overview.active_locations}
            </span>
            <span className="text-xs text-slate-500">
              / {overview.total_locations} active
            </span>
          </div>
          <p className="text-xs text-slate-500 mt-1">Configured facility points</p>
        </div>
        <div className="w-12 h-12 rounded-xl bg-sky-50 text-sky-600 flex items-center justify-center border border-sky-100">
          <Thermometer className="w-6 h-6" />
        </div>
      </div>

      {/* Condition Health Card */}
      <div className="bg-white p-5 rounded-2xl border border-slate-200/80 shadow-sm flex items-center justify-between">
        <div>
          <p className="text-xs font-semibold text-slate-500 uppercase tracking-wider">
            Normal Conditions
          </p>
          <div className="flex items-baseline gap-2 mt-2">
            <span className="text-2xl font-bold text-emerald-600">
              {overview.normal_locations}
            </span>
            {overview.abnormal_locations > 0 && (
              <span className="text-xs font-semibold text-rose-600 bg-rose-50 px-2 py-0.5 rounded-full border border-rose-200">
                {overview.abnormal_locations} abnormal
              </span>
            )}
          </div>
          <p className="text-xs text-slate-500 mt-1">Within target thresholds</p>
        </div>
        <div className="w-12 h-12 rounded-xl bg-emerald-50 text-emerald-600 flex items-center justify-center border border-emerald-100">
          <CheckCircle2 className="w-6 h-6" />
        </div>
      </div>

      {/* Active Alerts Card */}
      <div className="bg-white p-5 rounded-2xl border border-slate-200/80 shadow-sm flex items-center justify-between">
        <div>
          <p className="text-xs font-semibold text-slate-500 uppercase tracking-wider">
            Open Alerts
          </p>
          <div className="flex items-baseline gap-2 mt-2">
            <span
              className={`text-2xl font-bold ${
                overview.open_alerts_count > 0 ? 'text-rose-600' : 'text-slate-900'
              }`}
            >
              {overview.open_alerts_count}
            </span>
            {overview.acknowledged_alerts_count > 0 && (
              <span className="text-xs font-medium text-amber-700 bg-amber-50 px-2 py-0.5 rounded-full border border-amber-200">
                {overview.acknowledged_alerts_count} acknowledged
              </span>
            )}
          </div>
          <p className="text-xs text-slate-500 mt-1">Requiring operator action</p>
        </div>
        <div
          className={`w-12 h-12 rounded-xl flex items-center justify-center border ${
            overview.open_alerts_count > 0
              ? 'bg-rose-50 text-rose-600 border-rose-100'
              : 'bg-slate-50 text-slate-400 border-slate-100'
          }`}
        >
          {overview.open_alerts_count > 0 ? (
            <AlertCircle className="w-6 h-6 animate-pulse" />
          ) : (
            <AlertTriangle className="w-6 h-6" />
          )}
        </div>
      </div>

      {/* Observation Activity Card */}
      <div className="bg-white p-5 rounded-2xl border border-slate-200/80 shadow-sm flex items-center justify-between">
        <div>
          <p className="text-xs font-semibold text-slate-500 uppercase tracking-wider">
            Readings Recorded Today
          </p>
          <div className="flex items-baseline gap-2 mt-2">
            <span className="text-2xl font-bold text-slate-900">
              {overview.total_readings_today}
            </span>
            <span className="text-xs text-slate-500">entries</span>
          </div>
          <p className="text-xs text-slate-500 mt-1 flex items-center gap-1">
            <Clock className="w-3 h-3" />
            {overview.latest_reading_at
              ? `Latest: ${new Date(overview.latest_reading_at).toLocaleTimeString([], {
                  hour: '2-digit',
                  minute: '2-digit',
                })}`
              : 'No observations today'}
          </p>
        </div>
        <div className="w-12 h-12 rounded-xl bg-purple-50 text-purple-600 flex items-center justify-center border border-purple-100">
          <Activity className="w-6 h-6" />
        </div>
      </div>
    </div>
  );
};

