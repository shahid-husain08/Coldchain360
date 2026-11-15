import React from 'react';
import { useNavigate } from 'react-router-dom';
import { Thermometer, AlertTriangle, CheckCircle, ShieldAlert, ArrowRight } from 'lucide-react';
import { Button } from '../common/Button';

interface TemperatureConditionSectionProps {
  openTemperatureAlertsCount: number;
  acknowledgedTemperatureAlertsCount: number;
}

export const TemperatureConditionSection: React.FC<TemperatureConditionSectionProps> = ({
  openTemperatureAlertsCount,
  acknowledgedTemperatureAlertsCount,
}) => {
  const navigate = useNavigate();

  const isAllNormal = openTemperatureAlertsCount === 0 && acknowledgedTemperatureAlertsCount === 0;

  return (
    <div className="bg-white rounded-xl border border-slate-200 p-5 shadow-sm space-y-4">
      <div className="flex flex-col sm:flex-row sm:items-center justify-between pb-3 border-b border-slate-100 gap-2">
        <div className="flex items-center gap-2">
          <Thermometer className="w-5 h-5 text-cyan-600" />
          <div>
            <h2 className="text-base font-semibold text-slate-900">
              Chamber Temperature & Condition Monitoring
            </h2>
            <p className="text-xs text-slate-500">
              Cold room environmental thresholds and segregated excursion alert queues
            </p>
          </div>
        </div>
        <Button
          variant="secondary"
          size="sm"
          className="text-xs"
          rightIcon={<ArrowRight className="w-3.5 h-3.5" />}
          onClick={() => navigate('/temperature')}
        >
          Temperature Log
        </Button>
      </div>

      {/* Condition Status Banner */}
      {isAllNormal ? (
        <div className="flex items-center gap-2.5 p-3 rounded-lg bg-emerald-50 border border-emerald-200 text-emerald-900 text-xs">
          <CheckCircle className="w-4 h-4 text-emerald-600 shrink-0" />
          <span className="font-medium">
            All Monitored Cold Chambers Operating Within Target Temperature Specifications
          </span>
        </div>
      ) : openTemperatureAlertsCount > 0 ? (
        <div className="flex items-center gap-2.5 p-3 rounded-lg bg-rose-50 border border-rose-200 text-rose-900 text-xs">
          <ShieldAlert className="w-4 h-4 text-rose-600 shrink-0" />
          <span className="font-semibold">
            Critical Temperature Excursion: Immediate inspection and acknowledgment required.
          </span>
        </div>
      ) : (
        <div className="flex items-center gap-2.5 p-3 rounded-lg bg-amber-50 border border-amber-200 text-amber-900 text-xs">
          <AlertTriangle className="w-4 h-4 text-amber-600 shrink-0" />
          <span className="font-medium">
            Temperature Alerts Acknowledged: Corrective containment measures in progress.
          </span>
        </div>
      )}

      {/* Segregated Alert Counters */}
      <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
        {/* Open Alerts */}
        <div
          data-testid="temp-open-alerts-card"
          className={`p-4 rounded-xl border transition-colors cursor-pointer ${
            openTemperatureAlertsCount > 0
              ? 'bg-rose-50/60 border-rose-200 hover:bg-rose-50'
              : 'bg-slate-50 border-slate-200 hover:bg-slate-100/70'
          }`}
          onClick={() => navigate('/temperature')}
        >
          <div className="flex items-center justify-between">
            <span
              className={`text-xs font-semibold uppercase tracking-wider ${
                openTemperatureAlertsCount > 0 ? 'text-rose-900' : 'text-slate-600'
              }`}
            >
              Open Alerts (Critical)
            </span>
            <ShieldAlert
              className={`w-4 h-4 ${
                openTemperatureAlertsCount > 0 ? 'text-rose-600' : 'text-slate-400'
              }`}
            />
          </div>
          <div
            className={`text-2xl font-bold mt-2 ${
              openTemperatureAlertsCount > 0 ? 'text-rose-950' : 'text-slate-800'
            }`}
          >
            {openTemperatureAlertsCount}
          </div>
          <p
            className={`text-xs mt-1 ${
              openTemperatureAlertsCount > 0 ? 'text-rose-800/80' : 'text-slate-500'
            }`}
          >
            Unresolved breaches outside configured safe temperature bounds.
          </p>
        </div>

        {/* Acknowledged Alerts */}
        <div
          data-testid="temp-ack-alerts-card"
          className={`p-4 rounded-xl border transition-colors cursor-pointer ${
            acknowledgedTemperatureAlertsCount > 0
              ? 'bg-amber-50/60 border-amber-200 hover:bg-amber-50'
              : 'bg-slate-50 border-slate-200 hover:bg-slate-100/70'
          }`}
          onClick={() => navigate('/temperature')}
        >
          <div className="flex items-center justify-between">
            <span
              className={`text-xs font-semibold uppercase tracking-wider ${
                acknowledgedTemperatureAlertsCount > 0 ? 'text-amber-900' : 'text-slate-600'
              }`}
            >
              Acknowledged Alerts
            </span>
            <AlertTriangle
              className={`w-4 h-4 ${
                acknowledgedTemperatureAlertsCount > 0 ? 'text-amber-600' : 'text-slate-400'
              }`}
            />
          </div>
          <div
            className={`text-2xl font-bold mt-2 ${
              acknowledgedTemperatureAlertsCount > 0 ? 'text-amber-950' : 'text-slate-800'
            }`}
          >
            {acknowledgedTemperatureAlertsCount}
          </div>
          <p
            className={`text-xs mt-1 ${
              acknowledgedTemperatureAlertsCount > 0 ? 'text-amber-800/80' : 'text-slate-500'
            }`}
          >
            Breaches acknowledged by staff, awaiting final resolution and verification.
          </p>
        </div>
      </div>
    </div>
  );
};

