import React, { useState } from 'react';
import {
  AlertTriangle,
  AlertCircle,
  CheckCircle,
  Eye,
  ArrowDownCircle,
  ArrowUpCircle,
  Filter,
} from 'lucide-react';
import {
  TemperatureAlertResponse,
  TemperatureAlertStatus,
  TemperatureAlertSeverity,
} from '../../types/temperature';
import { Badge } from '../common/Badge';
import { Button } from '../common/Button';
import { ResolveAlertModal } from './ResolveAlertModal';

interface TemperatureAlertsTableProps {
  alerts: TemperatureAlertResponse[];
  isLoading: boolean;
  canManage: boolean;
  canAcknowledge: boolean;
  onAcknowledge: (alertId: string) => Promise<void>;
  onResolve: (alertId: string, notes: string) => Promise<void>;
  selectedStatusFilter: string;
  onStatusFilterChange: (status: string) => void;
}

export const TemperatureAlertsTable: React.FC<TemperatureAlertsTableProps> = ({
  alerts,
  isLoading,
  canManage,
  canAcknowledge,
  onAcknowledge,
  onResolve,
  selectedStatusFilter,
  onStatusFilterChange,
}) => {
  const [selectedAlertToResolve, setSelectedAlertToResolve] =
    useState<TemperatureAlertResponse | null>(null);
  const [acknowledgingId, setAcknowledgingId] = useState<string | null>(null);

  const handleAcknowledge = async (alertId: string) => {
    setAcknowledgingId(alertId);
    try {
      await onAcknowledge(alertId);
    } finally {
      setAcknowledgingId(null);
    }
  };

  const renderSeverityBadge = (severity: TemperatureAlertSeverity) => {
    switch (severity) {
      case 'CRITICAL':
        return (
          <Badge variant="danger" size="sm" className="inline-flex items-center gap-1 font-bold">
            <AlertCircle className="w-3 h-3" />
            Critical
          </Badge>
        );
      case 'WARNING':
        return (
          <Badge variant="warning" size="sm" className="inline-flex items-center gap-1">
            <AlertTriangle className="w-3 h-3" />
            Warning
          </Badge>
        );
      case 'INFO':
        return (
          <Badge variant="info" size="sm">
            Info
          </Badge>
        );
    }
  };

  const renderStatusBadge = (status: TemperatureAlertStatus) => {
    switch (status) {
      case 'OPEN':
        return (
          <Badge variant="danger" size="sm" dot>
            Open
          </Badge>
        );
      case 'ACKNOWLEDGED':
        return (
          <Badge variant="warning" size="sm" dot>
            Acknowledged
          </Badge>
        );
      case 'RESOLVED':
        return (
          <Badge variant="success" size="sm" dot>
            Resolved
          </Badge>
        );
    }
  };

  return (
    <>
      <div className="bg-white rounded-2xl border border-slate-200/80 shadow-sm overflow-hidden">
        <div className="p-5 border-b border-slate-100 flex flex-col sm:flex-row sm:items-center justify-between gap-4">
          <div>
            <h2 className="text-base font-semibold text-slate-900">
              Condition & Threshold Alerts
            </h2>
            <p className="text-xs text-slate-500 mt-0.5">
              Escalation incidents generated when physical readings breach safe temperature thresholds
            </p>
          </div>

          <div className="flex items-center gap-2">
            <div className="flex items-center gap-1.5 text-xs text-slate-500 mr-1">
              <Filter className="w-3.5 h-3.5" />
              <span>Status:</span>
            </div>
            <select
              value={selectedStatusFilter}
              onChange={(e) => onStatusFilterChange(e.target.value)}
              className="text-xs rounded-xl border border-slate-200 px-2.5 py-1.5 bg-white text-slate-700 focus:outline-none focus:ring-2 focus:ring-slate-900/10"
            >
              <option value="">All Statuses</option>
              <option value="OPEN">Open Incidents</option>
              <option value="ACKNOWLEDGED">Acknowledged</option>
              <option value="RESOLVED">Resolved Only</option>
            </select>
          </div>
        </div>

        <div className="overflow-x-auto">
          <table className="w-full text-left text-xs">
            <thead className="bg-slate-50/80 text-slate-600 uppercase tracking-wider font-semibold border-b border-slate-100">
              <tr>
                <th className="py-3 px-4">Severity & Status</th>
                <th className="py-3 px-4">Location / Zone</th>
                <th className="py-3 px-4">Breach & Safe Limits</th>
                <th className="py-3 px-4">Occurrences</th>
                <th className="py-3 px-4">Triggered / Last Observed</th>
                <th className="py-3 px-4">Attribution / Resolution</th>
                <th className="py-3 px-4 text-right">Actions</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100 text-slate-700">
              {isLoading ? (
                <tr>
                  <td colSpan={7} className="py-12 text-center text-slate-400">
                    <div className="inline-flex items-center gap-2">
                      <div className="w-4 h-4 border-2 border-slate-300 border-t-slate-600 rounded-full animate-spin" />
                      Loading temperature alerts...
                    </div>
                  </td>
                </tr>
              ) : alerts.length === 0 ? (
                <tr>
                  <td colSpan={7} className="py-12 text-center">
                    <div className="flex flex-col items-center justify-center text-slate-400">
                      <CheckCircle className="w-10 h-10 mb-2 text-emerald-400 stroke-1" />
                      <p className="text-sm font-medium text-slate-700">
                        No active temperature alerts
                      </p>
                      <p className="text-xs text-slate-400 mt-1">
                        All monitored facilities are operating within nominal thresholds.
                      </p>
                    </div>
                  </td>
                </tr>
              ) : (
                alerts.map((alert) => {
                  const isOpen = alert.status === 'OPEN';
                  const isAcknowledged = alert.status === 'ACKNOWLEDGED';
                  const isResolved = alert.status === 'RESOLVED';

                  return (
                    <tr
                      key={alert.id}
                      className={`hover:bg-slate-50/50 transition-colors ${
                        isOpen
                          ? 'bg-rose-50/30'
                          : isAcknowledged
                          ? 'bg-amber-50/20'
                          : ''
                      }`}
                    >
                      <td className="py-3.5 px-4">
                        <div className="flex flex-col gap-1 items-start">
                          {renderSeverityBadge(alert.severity)}
                          {renderStatusBadge(alert.status)}
                        </div>
                      </td>
                      <td className="py-3.5 px-4 font-medium text-slate-900">
                        <div>{alert.location_name || 'Location'}</div>
                        <div className="text-[11px] font-mono text-slate-400">
                          {alert.location_code}
                        </div>
                        <div className="text-[11px] text-slate-500 mt-0.5">
                          {alert.warehouse_name || 'Warehouse'}
                        </div>
                      </td>
                      <td className="py-3.5 px-4">
                        <div className="flex items-center gap-1.5 font-bold text-sm text-slate-900">
                          {alert.condition === 'ABOVE_MAXIMUM' ? (
                            <ArrowUpCircle className="w-4 h-4 text-rose-600" />
                          ) : (
                            <ArrowDownCircle className="w-4 h-4 text-sky-600" />
                          )}
                          <span>
                            {Number(alert.latest_temperature).toFixed(2)}°{' '}
                            {alert.unit === 'CELSIUS' ? 'C' : 'F'}
                          </span>
                        </div>
                        <div className="text-[11px] text-slate-500 mt-0.5">
                          Threshold: [{alert.min_threshold}° to {alert.max_threshold}°]
                        </div>
                      </td>
                      <td className="py-3.5 px-4">
                        <span className="inline-flex items-center justify-center font-semibold px-2.5 py-0.5 rounded-full bg-slate-100 text-slate-800">
                          {alert.occurrences_count} reading{alert.occurrences_count > 1 ? 's' : ''}
                        </span>
                      </td>
                      <td className="py-3.5 px-4">
                        <div className="text-slate-800 font-medium">
                          Last: {new Date(alert.last_observed_at).toLocaleTimeString([], {
                            hour: '2-digit',
                            minute: '2-digit',
                          })}
                        </div>
                        <div className="text-[11px] text-slate-400 mt-0.5">
                          First: {new Date(alert.triggered_at).toLocaleTimeString([], {
                            hour: '2-digit',
                            minute: '2-digit',
                          })}
                        </div>
                      </td>
                      <td className="py-3.5 px-4 max-w-xs">
                        {isResolved ? (
                          <div>
                            <div className="text-emerald-700 font-medium flex items-center gap-1">
                              <CheckCircle className="w-3.5 h-3.5" />
                              Resolved by {alert.resolved_by_user_name || 'Manager'}
                            </div>
                            {alert.resolution_notes && (
                              <p className="text-[11px] text-slate-600 mt-0.5 italic line-clamp-2">
                                "{alert.resolution_notes}"
                              </p>
                            )}
                          </div>
                        ) : isAcknowledged ? (
                          <div className="text-amber-700 font-medium flex items-center gap-1">
                            <Eye className="w-3.5 h-3.5" />
                            Ack by {alert.acknowledged_by_user_name || 'Operator'}
                          </div>
                        ) : (
                          <span className="text-rose-600 font-medium">Unacknowledged</span>
                        )}
                      </td>
                      <td className="py-3.5 px-4 text-right">
                        <div className="flex items-center justify-end gap-2">
                          {isOpen && canAcknowledge && (
                            <Button
                              variant="secondary"
                              size="sm"
                              onClick={() => handleAcknowledge(alert.id)}
                              disabled={acknowledgingId === alert.id}
                              className="text-xs h-7 px-2.5"
                            >
                              {acknowledgingId === alert.id ? 'Saving...' : 'Acknowledge'}
                            </Button>
                          )}
                          {!isResolved && canManage && (
                            <Button
                              variant="primary"
                              size="sm"
                              onClick={() => setSelectedAlertToResolve(alert)}
                              className="text-xs h-7 px-2.5"
                            >
                              Resolve
                            </Button>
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

      {selectedAlertToResolve && (
        <ResolveAlertModal
          isOpen={!!selectedAlertToResolve}
          onClose={() => setSelectedAlertToResolve(null)}
          alert={selectedAlertToResolve}
          onResolve={onResolve}
        />
      )}
    </>
  );
};
