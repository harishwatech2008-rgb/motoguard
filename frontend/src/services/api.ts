import type {
  CommunicationMode,
  ConnectionStatusResponse,
  FaultEvent,
  SerialPortInfo,
  SimulationStatusResponse,
  TelemetryRecord,
} from '../types/telemetry';

const API_BASE = (import.meta.env.VITE_API_BASE_URL as string | undefined) || 'http://localhost:8000';

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(`${API_BASE}${path}`, {
    headers: {
      'Content-Type': 'application/json',
      ...(init?.headers ?? {}),
    },
    ...init,
  });
  if (!res.ok) {
    let detail = `HTTP ${res.status}`;
    try {
      const body = await res.json();
      if (typeof body?.detail === 'string') {
        detail = body.detail;
      } else if (Array.isArray(body?.detail) && body.detail[0]?.msg) {
        detail = String(body.detail[0].msg);
      }
    } catch {
      // ignore json parse error
    }
    throw new Error(detail);
  }
  return res.json() as Promise<T>;
}

export const api = {
  getHealth: () =>
    request<{ status: string; active_mode: CommunicationMode; ws_clients: number }>('/health'),

  getLatestTelemetry: () =>
    request<{ telemetry: TelemetryRecord | null }>('/api/telemetry/latest'),

  getTelemetryHistory: (limit = 100) =>
    request<{ history: TelemetryRecord[] }>(`/api/telemetry/history?limit=${limit}`),

  getFaults: (limit = 100) =>
    request<{ faults: FaultEvent[] }>(`/api/faults?limit=${limit}`),

  clearFaults: () =>
    request<{ cleared: number }>('/api/faults/clear', {
      method: 'POST',
    }),

  getConnectionStatus: () => request<ConnectionStatusResponse>('/api/connection/status'),

  getSerialPorts: () => request<{ ports: SerialPortInfo[] }>('/api/connection/ports'),

  selectMode: (mode: CommunicationMode, port?: string, baud_rate?: number) =>
    request<ConnectionStatusResponse>('/api/connection/mode', {
      method: 'POST',
      body: JSON.stringify({
        mode,
        ...(port ? { port } : {}),
        ...(baud_rate ? { baud_rate } : {}),
      }),
    }),

  connectUsb: (port: string, baud_rate = 115200, auto_reconnect = true) =>
    request<ConnectionStatusResponse>('/api/connection/usb/connect', {
      method: 'POST',
      body: JSON.stringify({ port, baud_rate, auto_reconnect }),
    }),

  disconnectUsb: () =>
    request<ConnectionStatusResponse>('/api/connection/usb/disconnect', {
      method: 'POST',
    }),

  getSimulationStatus: () => request<SimulationStatusResponse>('/api/simulation/status'),

  startSimulation: (params?: {
    device_id?: string;
    interval_sec?: number;
    inject_faults?: boolean;
  }) =>
    request<SimulationStatusResponse>('/api/simulation/start', {
      method: 'POST',
      body: JSON.stringify({
        device_id: params?.device_id ?? 'MOTOR_SIM_001',
        interval_sec: params?.interval_sec ?? 1.0,
        inject_faults: params?.inject_faults ?? false,
      }),
    }),

  stopSimulation: () =>
    request<SimulationStatusResponse>('/api/simulation/stop', {
      method: 'POST',
    }),
};

export function getWebSocketUrl(): string {
  const configured = import.meta.env.VITE_WS_URL as string | undefined;
  if (configured) return configured;
  return 'ws://localhost:8000/ws/live';
}
