import React, { useState } from 'react';
import {
  Thermometer,
  AlertTriangle,
  ClipboardList,
  Plus,
} from 'lucide-react';
import { PageHeader } from '../../components/common/PageHeader';
import { Button } from '../../components/common/Button';
import { useToast } from '../../components/common/Toast';
import { useAuth } from '../../context/AuthContext';
import {
  useTemperatureOverview,
  useMonitoringLocations,
  useTemperatureReadings,
  useTemperatureAlerts,
  useCreateMonitoringLocation,
  useUpdateMonitoringLocation,
  useRecordTemperatureReading,
  useAcknowledgeTemperatureAlert,
  useResolveTemperatureAlert,
} from '../../hooks/useTemperature';
import {
  MonitoringLocationResponse,
  MonitoringLocationCreate,
  MonitoringLocationUpdate,
  TemperatureReadingCreate,
  TemperatureAlertStatus,
  TemperatureCondition,
} from '../../types/temperature';
import { TemperatureOverviewKPIs } from '../../components/temperature/TemperatureOverviewKPIs';
import { MonitoringLocationsTable } from '../../components/temperature/MonitoringLocationsTable';
import { MonitoringLocationModal } from '../../components/temperature/MonitoringLocationModal';
import { RecordTemperatureModal } from '../../components/temperature/RecordTemperatureModal';
import { TemperatureReadingsTable } from '../../components/temperature/TemperatureReadingsTable';
import { TemperatureAlertsTable } from '../../components/temperature/TemperatureAlertsTable';

export const TemperatureMonitoringPage: React.FC = () => {
  const { user } = useAuth();
  const toast = useToast();

  const [activeTab, setActiveTab] = useState<'points' | 'alerts' | 'readings'>('points');

  // Filters state
  const [selectedLocationFilter, setSelectedLocationFilter] = useState<string>('');
  const [selectedConditionFilter, setSelectedConditionFilter] = useState<string>('');
  const [selectedStatusFilter, setSelectedStatusFilter] = useState<string>('');

  // Modals state
  const [isRecordModalOpen, setIsRecordModalOpen] = useState(false);
  const [selectedLocationForRecord, setSelectedLocationForRecord] =
    useState<MonitoringLocationResponse | null>(null);

  const [isLocationModalOpen, setIsLocationModalOpen] = useState(false);
  const [selectedLocationForEdit, setSelectedLocationForEdit] =
    useState<MonitoringLocationResponse | null>(null);

  // Queries
  const { data: overview, isLoading: loadingOverview } = useTemperatureOverview();
  const { data: locationsData, isLoading: loadingLocations } = useMonitoringLocations();
  const locations = locationsData?.items || [];

  const { data: readingsData, isLoading: loadingReadings } = useTemperatureReadings({
    monitoring_location_id: selectedLocationFilter || undefined,
    condition: (selectedConditionFilter as TemperatureCondition) || undefined,
  });
  const readings = readingsData?.items || [];

  const { data: alertsData, isLoading: loadingAlerts } = useTemperatureAlerts({
    status: (selectedStatusFilter as TemperatureAlertStatus) || undefined,
  });
  const alerts = alertsData?.items || [];

  // Mutations
  const createLocationMutation = useCreateMonitoringLocation();
  const updateLocationMutation = useUpdateMonitoringLocation();
  const recordReadingMutation = useRecordTemperatureReading();
  const acknowledgeAlertMutation = useAcknowledgeTemperatureAlert();
  const resolveAlertMutation = useResolveTemperatureAlert();

  // Role permissions
  const canManage = user?.role === 'OWNER' || user?.role === 'WAREHOUSE_MANAGER';
  const canOperate = canManage || user?.role === 'STAFF';

  // Handlers
  const handleOpenRecordModal = (loc?: MonitoringLocationResponse) => {
    setSelectedLocationForRecord(loc || null);
    setIsRecordModalOpen(true);
  };

  const handleOpenLocationModal = (loc?: MonitoringLocationResponse) => {
    setSelectedLocationForEdit(loc || null);
    setIsLocationModalOpen(true);
  };

  const handleCreateLocation = async (data: MonitoringLocationCreate) => {
    await createLocationMutation.mutateAsync(data);
    toast.success('Monitoring location created successfully.');
  };

  const handleUpdateLocation = async (id: string, data: MonitoringLocationUpdate) => {
    await updateLocationMutation.mutateAsync({ id, data });
    toast.success('Monitoring location updated successfully.');
  };

  const handleRecordReading = async (data: TemperatureReadingCreate) => {
    const res = await recordReadingMutation.mutateAsync(data);
    if (res.condition === 'NORMAL') {
      toast.success(`Temperature ${res.temperature}° recorded. Condition is NORMAL.`);
    } else {
      toast.warning(
        `Temperature ${res.temperature}° recorded. Alert triggered: ${res.condition}!`
      );
    }
  };

  const handleAcknowledgeAlert = async (alertId: string) => {
    await acknowledgeAlertMutation.mutateAsync(alertId);
    toast.success('Temperature alert acknowledged.');
  };

  const handleResolveAlert = async (alertId: string, notes: string) => {
    await resolveAlertMutation.mutateAsync({
      alertId,
      data: { resolution_notes: notes },
    });
    toast.success('Temperature alert resolved.');
  };

  return (
    <div className="space-y-6">
      {/* Page Header */}
      <PageHeader
        title="Warehouse Condition & Temperature Monitoring"
        subtitle="Facility temperature logs, safe cold-storage thresholds, automated threshold alert lifecycle, and multi-tenant compliance auditing."
        breadcrumbs={[{ label: 'Operations' }, { label: 'Temperature' }]}
        actionSlot={
          canOperate ? (
            <div className="flex items-center gap-2">
              {canManage && (
                <Button
                  variant="outline"
                  size="sm"
                  leftIcon={<Plus className="h-4 w-4 text-slate-600" />}
                  onClick={() => handleOpenLocationModal()}
                >
                  Add Zone
                </Button>
              )}
              <Button
                variant="primary"
                size="sm"
                leftIcon={<Thermometer className="h-4 w-4 text-emerald-400" />}
                onClick={() => handleOpenRecordModal()}
              >
                Record Observation
              </Button>
            </div>
          ) : undefined
        }
      />

      {/* KPI Overview Cards */}
      <TemperatureOverviewKPIs overview={overview} isLoading={loadingOverview} />

      {/* Tab Navigation */}
      <div className="flex border-b border-slate-200">
        <button
          type="button"
          onClick={() => setActiveTab('points')}
          className={`flex items-center gap-2 py-3 px-4 border-b-2 font-medium text-xs transition-colors ${
            activeTab === 'points'
              ? 'border-emerald-600 text-emerald-800 font-semibold'
              : 'border-transparent text-slate-500 hover:text-slate-700 hover:border-slate-300'
          }`}
        >
          <Thermometer className="h-4 w-4" />
          <span>Monitoring Points</span>
          {locations.length > 0 && (
            <span className="ml-1.5 px-2 py-0.5 rounded-full text-[10px] bg-slate-100 text-slate-600 font-mono">
              {locations.length}
            </span>
          )}
        </button>

        <button
          type="button"
          onClick={() => setActiveTab('alerts')}
          className={`flex items-center gap-2 py-3 px-4 border-b-2 font-medium text-xs transition-colors ${
            activeTab === 'alerts'
              ? 'border-emerald-600 text-emerald-800 font-semibold'
              : 'border-transparent text-slate-500 hover:text-slate-700 hover:border-slate-300'
          }`}
        >
          <AlertTriangle className="h-4 w-4" />
          <span>Condition Alerts</span>
          {overview && overview.open_alerts_count > 0 && (
            <span className="ml-1.5 px-2 py-0.5 rounded-full text-[10px] bg-rose-100 text-rose-700 font-semibold animate-pulse">
              {overview.open_alerts_count}
            </span>
          )}
        </button>

        <button
          type="button"
          onClick={() => setActiveTab('readings')}
          className={`flex items-center gap-2 py-3 px-4 border-b-2 font-medium text-xs transition-colors ${
            activeTab === 'readings'
              ? 'border-emerald-600 text-emerald-800 font-semibold'
              : 'border-transparent text-slate-500 hover:text-slate-700 hover:border-slate-300'
          }`}
        >
          <ClipboardList className="h-4 w-4" />
          <span>Observation Ledger</span>
        </button>
      </div>

      {/* Tab Panels */}
      <div className="mt-4">
        {activeTab === 'points' && (
          <MonitoringLocationsTable
            locations={locations}
            isLoading={loadingLocations}
            canManage={canManage}
            onRecordReading={handleOpenRecordModal}
            onEditLocation={handleOpenLocationModal}
            onAddLocation={() => handleOpenLocationModal()}
          />
        )}

        {activeTab === 'alerts' && (
          <TemperatureAlertsTable
            alerts={alerts}
            isLoading={loadingAlerts}
            canManage={canManage}
            canAcknowledge={canOperate}
            onAcknowledge={handleAcknowledgeAlert}
            onResolve={handleResolveAlert}
            selectedStatusFilter={selectedStatusFilter}
            onStatusFilterChange={setSelectedStatusFilter}
          />
        )}

        {activeTab === 'readings' && (
          <TemperatureReadingsTable
            readings={readings}
            locations={locations}
            isLoading={loadingReadings}
            selectedLocationFilter={selectedLocationFilter}
            onLocationFilterChange={setSelectedLocationFilter}
            selectedConditionFilter={selectedConditionFilter}
            onConditionFilterChange={setSelectedConditionFilter}
          />
        )}
      </div>

      {/* Modals */}
      {isLocationModalOpen && (
        <MonitoringLocationModal
          isOpen={isLocationModalOpen}
          onClose={() => {
            setIsLocationModalOpen(false);
            setSelectedLocationForEdit(null);
          }}
          location={selectedLocationForEdit}
          onSubmitCreate={handleCreateLocation}
          onSubmitUpdate={handleUpdateLocation}
        />
      )}

      {isRecordModalOpen && (
        <RecordTemperatureModal
          isOpen={isRecordModalOpen}
          onClose={() => {
            setIsRecordModalOpen(false);
            setSelectedLocationForRecord(null);
          }}
          location={selectedLocationForRecord}
          locations={locations}
          onSubmitReading={handleRecordReading}
        />
      )}
    </div>
  );
};
