export type TemperatureUnit = 'CELSIUS' | 'FAHRENHEIT';

export type TemperatureCondition = 'NORMAL' | 'BELOW_MINIMUM' | 'ABOVE_MAXIMUM';

export type TemperatureAlertStatus = 'OPEN' | 'ACKNOWLEDGED' | 'RESOLVED';

export type TemperatureAlertSeverity = 'INFO' | 'WARNING' | 'CRITICAL';

export interface MonitoringLocationResponse {
  id: string;
  organization_id: string;
  warehouse_id: string;
  warehouse_name?: string | null;
  warehouse_code?: string | null;
  chamber_id?: string | null;
  chamber_name?: string | null;
  name: string;
  code: string;
  min_temperature: number | string;
  max_temperature: number | string;
  unit: TemperatureUnit;
  is_active: boolean;
  description?: string | null;
  last_reading_value?: number | string | null;
  last_reading_at?: string | null;
  last_condition?: TemperatureCondition | null;
  created_at: string;
  updated_at: string;
}

export interface MonitoringLocationListResponse {
  items: MonitoringLocationResponse[];
  total: number;
  limit: number;
  offset: number;
}

export interface MonitoringLocationCreate {
  warehouse_id: string;
  chamber_id?: string | null;
  name: string;
  code: string;
  min_temperature: number | string;
  max_temperature: number | string;
  unit?: TemperatureUnit;
  description?: string | null;
}

export interface MonitoringLocationUpdate {
  name?: string;
  min_temperature?: number | string;
  max_temperature?: number | string;
  unit?: TemperatureUnit;
  is_active?: boolean;
  description?: string | null;
}

export interface TemperatureReadingResponse {
  id: string;
  organization_id: string;
  monitoring_location_id: string;
  location_name?: string | null;
  location_code?: string | null;
  warehouse_id: string;
  warehouse_name?: string | null;
  chamber_id?: string | null;
  chamber_name?: string | null;
  temperature: number | string;
  unit: TemperatureUnit;
  condition: TemperatureCondition;
  min_threshold_snapshot: number | string;
  max_threshold_snapshot: number | string;
  recorded_at: string;
  recorded_by_user_id: string;
  recorded_by_user_name?: string | null;
  remarks?: string | null;
  created_at: string;
}

export interface TemperatureReadingListResponse {
  items: TemperatureReadingResponse[];
  total: number;
  limit: number;
  offset: number;
}

export interface TemperatureReadingCreate {
  monitoring_location_id: string;
  temperature: number | string;
  recorded_at?: string | null;
  remarks?: string | null;
}

export interface TemperatureAlertResponse {
  id: string;
  organization_id: string;
  monitoring_location_id: string;
  location_name?: string | null;
  location_code?: string | null;
  warehouse_id: string;
  warehouse_name?: string | null;
  chamber_id?: string | null;
  chamber_name?: string | null;
  condition: TemperatureCondition;
  severity: TemperatureAlertSeverity;
  status: TemperatureAlertStatus;
  initial_reading_id: string;
  latest_reading_id: string;
  trigger_temperature: number | string;
  latest_temperature: number | string;
  min_threshold: number | string;
  max_threshold: number | string;
  unit: TemperatureUnit;
  occurrences_count: number;
  triggered_at: string;
  last_observed_at: string;
  acknowledged_at?: string | null;
  acknowledged_by_user_id?: string | null;
  acknowledged_by_user_name?: string | null;
  resolved_at?: string | null;
  resolved_by_user_id?: string | null;
  resolved_by_user_name?: string | null;
  resolution_notes?: string | null;
  created_at: string;
  updated_at: string;
}

export interface TemperatureAlertListResponse {
  items: TemperatureAlertResponse[];
  total: number;
  limit: number;
  offset: number;
}

export interface TemperatureAlertResolveRequest {
  resolution_notes: string;
}

export interface TemperatureOverviewResponse {
  total_locations: number;
  active_locations: number;
  normal_locations: number;
  abnormal_locations: number;
  open_alerts_count: number;
  acknowledged_alerts_count: number;
  total_readings_today: number;
  latest_reading_at?: string | null;
}

export interface MonitoringLocationQueryParams {
  warehouse_id?: string;
  is_active?: boolean;
  limit?: number;
  offset?: number;
}

export interface TemperatureReadingQueryParams {
  warehouse_id?: string;
  monitoring_location_id?: string;
  condition?: TemperatureCondition;
  limit?: number;
  offset?: number;
}

export interface TemperatureAlertQueryParams {
  warehouse_id?: string;
  status?: TemperatureAlertStatus;
  severity?: TemperatureAlertSeverity;
  limit?: number;
  offset?: number;
}

