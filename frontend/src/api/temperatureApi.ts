import { apiClient } from './client';
import {
  MonitoringLocationCreate,
  MonitoringLocationUpdate,
  MonitoringLocationResponse,
  MonitoringLocationListResponse,
  MonitoringLocationQueryParams,
  TemperatureReadingCreate,
  TemperatureReadingResponse,
  TemperatureReadingListResponse,
  TemperatureReadingQueryParams,
  TemperatureAlertResponse,
  TemperatureAlertListResponse,
  TemperatureAlertQueryParams,
  TemperatureAlertResolveRequest,
  TemperatureOverviewResponse,
} from '../types/temperature';

export const temperatureApi = {
  /**
   * Get overall temperature monitoring metrics and alert counts.
   */
  async getOverview(warehouseId?: string): Promise<TemperatureOverviewResponse> {
    const res = await apiClient.get<TemperatureOverviewResponse>('/temperature/overview', {
      params: warehouseId ? { warehouse_id: warehouseId } : undefined,
    });
    return res.data;
  },

  /**
   * List configured temperature monitoring locations.
   */
  async listLocations(params?: MonitoringLocationQueryParams): Promise<MonitoringLocationListResponse> {
    const res = await apiClient.get<MonitoringLocationListResponse>('/temperature/locations', { params });
    return res.data;
  },

  /**
   * Get single monitoring location detail.
   */
  async getLocation(locationId: string): Promise<MonitoringLocationResponse> {
    const res = await apiClient.get<MonitoringLocationResponse>(`/temperature/locations/${locationId}`);
    return res.data;
  },

  /**
   * Create a new monitoring location (Manager/Owner only).
   */
  async createLocation(data: MonitoringLocationCreate): Promise<MonitoringLocationResponse> {
    const res = await apiClient.post<MonitoringLocationResponse>('/temperature/locations', data);
    return res.data;
  },

  /**
   * Update an existing monitoring location (Manager/Owner only).
   */
  async updateLocation(locationId: string, data: MonitoringLocationUpdate): Promise<MonitoringLocationResponse> {
    const res = await apiClient.patch<MonitoringLocationResponse>(`/temperature/locations/${locationId}`, data);
    return res.data;
  },

  /**
   * List historical temperature readings.
   */
  async listReadings(params?: TemperatureReadingQueryParams): Promise<TemperatureReadingListResponse> {
    const res = await apiClient.get<TemperatureReadingListResponse>('/temperature/readings', { params });
    return res.data;
  },

  /**
   * Record a new manual temperature reading (Staff/Manager/Owner).
   */
  async recordReading(data: TemperatureReadingCreate): Promise<TemperatureReadingResponse> {
    const res = await apiClient.post<TemperatureReadingResponse>('/temperature/readings', data);
    return res.data;
  },

  /**
   * List temperature alerts by status and severity.
   */
  async listAlerts(params?: TemperatureAlertQueryParams): Promise<TemperatureAlertListResponse> {
    const res = await apiClient.get<TemperatureAlertListResponse>('/temperature/alerts', { params });
    return res.data;
  },

  /**
   * Acknowledge an open temperature alert (Staff/Manager/Owner).
   */
  async acknowledgeAlert(alertId: string): Promise<TemperatureAlertResponse> {
    const res = await apiClient.post<TemperatureAlertResponse>(`/temperature/alerts/${alertId}/acknowledge`);
    return res.data;
  },

  /**
   * Resolve an alert with mandatory resolution notes (Manager/Owner only).
   */
  async resolveAlert(alertId: string, data: TemperatureAlertResolveRequest): Promise<TemperatureAlertResponse> {
    const res = await apiClient.post<TemperatureAlertResponse>(`/temperature/alerts/${alertId}/resolve`, data);
    return res.data;
  },
};

