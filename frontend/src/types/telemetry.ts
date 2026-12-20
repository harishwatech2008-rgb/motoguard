export type CommunicationMode = 'USB_SERIAL' | 'WIFI' | 'DISCONNECTED';
export type CommunicationSource = 'USB_SERIAL' | 'WIFI' | 'SIMULATION' | 'NONE';
export type DashboardStatus = 'HEALTHY' | 'WARNING' | 'CRITICAL' | 'OFFLINE';
export type FaultSeverity = 'WARNING' | 'CRITICAL';

export interface FaultEvent {
  id: string;
  device_id: string;
  communication_source: CommunicationSource;
  severity: FaultSeverity;
  fault_type: string;
  message: string;
  sensor_snapshot: {
    device_id?: string;
    temperature_c?: number | null;
    vibration_rms?: number | null;
    current_a?: number | null;
    rpm?: number | null;
    motor_status?: string;
    relay_status?: string;
    gsm_status?: string;
    timestamp?: string;
  };
  timestamp: string;
}

export interface FaultEvaluation {
  severity: 'NORMAL' | 'WARNING' | 'CRITICAL';
  fault_detected: boolean;
  faults: FaultEvent[];
}

export interface TelemetryRecord {
  device_id: string;
  temperature_c: number | null;
  vibration_rms: number | null;
  current_a: number | null;
  rpm: number;
  motor_status: string;
  relay_status: string;
  gsm_status: string;
  timestamp: string;
  communication_source: CommunicationSource;
  received_at: string;
  fault_evaluation: FaultEvaluation;
}

export interface SerialPortInfo {
  device: string;
  description: string;
  hwid: string;
}

export interface ConnectionErrorEntry {
  timestamp: string;
  source: string;
  message: string;
}

export interface ConnectionStatusResponse {
  active_mode: CommunicationMode;
  usb_status: string;
  usb_port: string | null;
  usb_baud_rate: number;
  usb_auto_reconnect: boolean;
  wifi_status: string;
  wifi_last_client_ip: string | null;
  device_id: string | null;
  communication_source: CommunicationSource;
  is_device_online: boolean;
  last_data_received: string | null;
  seconds_since_last_data: number | null;
  backend_ip: string;
  backend_port: number;
  wifi_ingest_url: string;
  available_ports: SerialPortInfo[];
  connection_errors: ConnectionErrorEntry[];
  simulation_running: boolean;
  duplicates_suppressed: number;
}

export interface SimulationStatusResponse {
  running: boolean;
  device_id: string;
  interval_sec: number;
  inject_faults: boolean;
  ticks: number;
}

export interface ChartPoint {
  timeLabel: string;
  timestamp: string;
  temperature_c: number | null;
  vibration_rms: number | null;
  current_a: number | null;
  rpm: number;
  condition_score: number;
  communication_source: CommunicationSource;
}

export type PageId =
  | 'dashboard'
  | 'live'
  | 'faults'
  | 'analysis'
  | 'history'
  | 'connection';

/** Backend threshold defaults documented in motorguard-backend/app/config.py */
export const BACKEND_THRESHOLDS = {
  temp_warning_c: 70.0,
  temp_critical_c: 85.0,
  vibration_warning_rms: 4.5,
  vibration_critical_rms: 7.5,
  current_warning_a: 12.0,
  current_critical_a: 18.0,
  rpm_nominal: 1500,
  rpm_warning_min: 1250,
  rpm_critical_min: 950,
} as const;
