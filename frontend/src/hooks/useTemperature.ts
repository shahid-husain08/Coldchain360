import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query';
import { temperatureApi } from '../api/temperatureApi';
import {
  MonitoringLocationCreate,
  MonitoringLocationUpdate,
  MonitoringLocationQueryParams,
  TemperatureReadingCreate,
  TemperatureReadingQueryParams,
  TemperatureAlertQueryParams,
  TemperatureAlertResolveRequest,
} from '../types/temperature';

export const temperatureKeys = {
  all: ['temperature'] as const,
  overview: (warehouseId?: string) => [...temperatureKeys.all, 'overview', warehouseId] as const,
  locations: (params?: MonitoringLocationQueryParams) => [...temperatureKeys.all, 'locations', params] as const,
  location: (id: string) => [...temperatureKeys.all, 'location', id] as const,
  readings: (params?: TemperatureReadingQueryParams) => [...temperatureKeys.all, 'readings', params] as const,
  alerts: (params?: TemperatureAlertQueryParams) => [...temperatureKeys.all, 'alerts', params] as const,
};

/**
 * Hook to retrieve overall temperature metrics & KPI indicators.
 */
export const useTemperatureOverview = (warehouseId?: string) => {
  return useQuery({
    queryKey: temperatureKeys.overview(warehouseId),
    queryFn: () => temperatureApi.getOverview(warehouseId),
    staleTime: 15 * 1000,
    refetchInterval: 30 * 1000,
  });
};

/**
 * Hook to retrieve monitoring locations.
 */
export const useMonitoringLocations = (params?: MonitoringLocationQueryParams) => {
  return useQuery({
    queryKey: temperatureKeys.locations(params),
    queryFn: () => temperatureApi.listLocations(params),
    staleTime: 30 * 1000,
  });
};

/**
 * Hook to retrieve single monitoring location details.
 */
export const useMonitoringLocation = (locationId: string) => {
  return useQuery({
    queryKey: temperatureKeys.location(locationId),
    queryFn: () => temperatureApi.getLocation(locationId),
    enabled: !!locationId,
  });
};

/**
 * Hook to create a monitoring location.
 */
export const useCreateMonitoringLocation = () => {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (data: MonitoringLocationCreate) => temperatureApi.createLocation(data),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: temperatureKeys.all });
    },
  });
};

/**
 * Hook to update a monitoring location.
 */
export const useUpdateMonitoringLocation = () => {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: ({ id, data }: { id: string; data: MonitoringLocationUpdate }) =>
      temperatureApi.updateLocation(id, data),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: temperatureKeys.all });
    },
  });
};

/**
 * Hook to list historical temperature readings.
 */
export const useTemperatureReadings = (params?: TemperatureReadingQueryParams) => {
  return useQuery({
    queryKey: temperatureKeys.readings(params),
    queryFn: () => temperatureApi.listReadings(params),
    staleTime: 15 * 1000,
  });
};

/**
 * Hook to record a manual temperature observation reading.
 */
export const useRecordTemperatureReading = () => {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (data: TemperatureReadingCreate) => temperatureApi.recordReading(data),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: temperatureKeys.all });
    },
  });
};

/**
 * Hook to list temperature alerts.
 */
export const useTemperatureAlerts = (params?: TemperatureAlertQueryParams) => {
  return useQuery({
    queryKey: temperatureKeys.alerts(params),
    queryFn: () => temperatureApi.listAlerts(params),
    staleTime: 15 * 1000,
    refetchInterval: 30 * 1000,
  });
};

/**
 * Hook to acknowledge an alert.
 */
export const useAcknowledgeTemperatureAlert = () => {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (alertId: string) => temperatureApi.acknowledgeAlert(alertId),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: temperatureKeys.all });
    },
  });
};

/**
 * Hook to resolve an alert with mandatory resolution notes.
 */
export const useResolveTemperatureAlert = () => {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: ({ alertId, data }: { alertId: string; data: TemperatureAlertResolveRequest }) =>
      temperatureApi.resolveAlert(alertId, data),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: temperatureKeys.all });
    },
  });
};

