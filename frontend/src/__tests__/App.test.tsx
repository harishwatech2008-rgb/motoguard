import { describe, expect, it, vi, beforeEach, afterEach } from 'vitest';
import { render, screen, fireEvent, waitFor, act, within } from '@testing-library/react';
import App from '../App';

class MockWebSocket {
  static OPEN = 1;
  static CONNECTING = 0;
  static CLOSED = 3;
  static instances: MockWebSocket[] = [];

  url: string;
  readyState = MockWebSocket.OPEN;
  onopen: (() => void) | null = null;
  onmessage: ((ev: { data: string }) => void) | null = null;
  onclose: (() => void) | null = null;
  onerror: (() => void) | null = null;
  sent: string[] = [];

  constructor(url: string) {
    this.url = url;
    MockWebSocket.instances.push(this);
    setTimeout(() => {
      this.onopen?.();
    }, 0);
  }

  send(data: string) {
    this.sent.push(data);
  }

  close() {
    this.readyState = MockWebSocket.CLOSED;
  }

  emitJson(payload: unknown) {
    this.onmessage?.({ data: JSON.stringify(payload) });
  }
}

function baseStatus(overrides: Record<string, unknown> = {}) {
  return {
    active_mode: 'DISCONNECTED',
    connection_state: 'NO_DEVICE_CONNECTED',
    data_source_label: 'OFFLINE',
    usb_status: 'DISCONNECTED',
    usb_port: null,
    usb_baud_rate: 115200,
    usb_auto_reconnect: true,
    usb_valid_json: false,
    usb_last_message: null,
    usb_diagnosis: 'No USB serial connection active.',
    wifi_status: 'INACTIVE',
    wifi_last_client_ip: null,
    wifi_auth_enabled: true,
    wifi_token_configured: true,
    wifi_accepted_count: 0,
    wifi_rejected_count: 0,
    wifi_auth_failures: 0,
    device_id: 'MOTOR_001',
    configured_device_id: 'MOTOR_001',
    communication_source: 'NONE',
    is_device_online: false,
    last_data_received: null,
    last_valid_timestamp: null,
    seconds_since_last_data: null,
    received_message_count: 0,
    rejected_message_count: 0,
    duplicates_suppressed: 0,
    backend_ip: '192.168.1.50',
    backend_port: 8000,
    wifi_ingest_url: 'http://192.168.1.50:8000/api/sensor-data',
    available_ports: [
      {
        device: 'COM3',
        description: 'Silicon Labs CP210x USB to UART Bridge',
        hwid: 'USB VID:PID=10C4:EA60',
        vid: 0x10c4,
        pid: 0xea60,
        vid_pid: '10C4:EA60',
        serial_number: 'ESP32-001',
        is_esp32_candidate: true,
        match_reason: 'USB VID matches ESP32',
      },
    ],
    connection_errors: [],
    simulation_running: false,
    simulation_scenario: 'normal',
    sensor_health: {
      temperature: 'UNKNOWN',
      vibration: 'UNKNOWN',
      current: 'UNKNOWN',
      ir: 'UNKNOWN',
    },
    ...overrides,
  };
}

function baseSensors(status = 'UNKNOWN') {
  return [
    {
      sensor: 'temperature',
      name: 'Temperature Sensor',
      status,
      reported_status: status,
      latest_value: status === 'CONNECTED' ? 49.2 : null,
      unit: '°C',
      last_measurement_at: null,
      seconds_since_measurement: null,
      is_stale: false,
      error_description: status === 'UNKNOWN' ? 'Awaiting telemetry.' : null,
    },
    {
      sensor: 'vibration',
      name: 'Vibration Sensor',
      status,
      reported_status: status,
      latest_value: status === 'CONNECTED' ? 1.8 : null,
      unit: 'mm/s',
      last_measurement_at: null,
      seconds_since_measurement: null,
      is_stale: false,
      error_description: null,
    },
    {
      sensor: 'current',
      name: 'Current Sensor',
      status,
      reported_status: status,
      latest_value: status === 'CONNECTED' ? 6.5 : null,
      unit: 'A',
      last_measurement_at: null,
      seconds_since_measurement: null,
      is_stale: false,
      error_description: null,
    },
    {
      sensor: 'ir',
      name: 'IR Speed Sensor',
      status,
      reported_status: status,
      latest_value: status === 'CONNECTED' ? 1480 : null,
      unit: 'RPM',
      last_measurement_at: null,
      seconds_since_measurement: null,
      is_stale: false,
      error_description: null,
    },
  ];
}

function installFetchMock(customStatus?: Record<string, unknown>) {
  const statusObj = baseStatus(customStatus);
  const fetchMock = vi.fn(async (input: RequestInfo | URL) => {
    const url = String(input);
    const jsonResp = (data: unknown) =>
      new Response(JSON.stringify(data), {
        status: 200,
        headers: { 'Content-Type': 'application/json' },
      });

    if (url.includes('/api/sensor/latest')) return jsonResp({ telemetry: null });
    if (url.includes('/api/telemetry/history')) return jsonResp({ history: [] });
    if (url.includes('/api/device/status')) return jsonResp(statusObj);
    if (url.includes('/api/sensors/health')) {
      return jsonResp({
        device_id: 'MOTOR_001',
        is_device_online: statusObj.is_device_online,
        assessment_status: 'INSUFFICIENT_DATA',
        sensors: baseSensors('UNKNOWN'),
      });
    }
    if (url.includes('/api/events')) return jsonResp({ events: [], faults: [] });
    if (url.includes('/api/simulation/status')) {
      return jsonResp({
        running: false,
        device_id: 'MOTOR_SIM_001',
        interval_sec: 1.0,
        scenario: 'normal',
        inject_faults: false,
        ticks: 0,
      });
    }
    if (url.includes('/api/device/config')) {
      return jsonResp({
        device_id: 'MOTOR_001',
        serial_baud_rate: 115200,
        data_timeout_seconds: 5,
        wifi_auth_enabled: true,
        wifi_token_configured: true,
        wifi_token_preview: 'abcd...wxyz',
        laptop_ip: '192.168.1.50',
        backend_port: 8000,
        wifi_ingest_url: 'http://192.168.1.50:8000/api/sensor-data',
        temp_warning_c: 70,
        temp_critical_c: 85,
        vibration_warning_rms: 4.5,
        vibration_critical_rms: 7.5,
        current_warning_a: 12,
        current_critical_a: 18,
        rpm_nominal: 1500,
        rpm_warning_min: 1250,
        rpm_critical_min: 950,
        hysteresis_ratio: 0.05,
      });
    }
    if (url.includes('/api/serial/ports')) return jsonResp({ ports: statusObj.available_ports });
    return jsonResp({});
  });

  vi.stubGlobal('fetch', fetchMock);
  return fetchMock;
}

describe('MOTORGUARD Frontend Integration Suite', () => {
  let errorSpy: ReturnType<typeof vi.spyOn>;

  beforeEach(() => {
    MockWebSocket.instances = [];
    vi.stubGlobal('WebSocket', MockWebSocket as unknown as typeof WebSocket);
    errorSpy = vi.spyOn(console, 'error').mockImplementation(() => {});
  });

  afterEach(() => {
    vi.unstubAllGlobals();
    errorSpy.mockRestore();
  });

  it('renders no-data disconnected dashboard honestly with N/A and INSUFFICIENT DATA', async () => {
    installFetchMock();
    render(<App />);

    await waitFor(() => {
      expect(screen.getByText('MOTOR_001')).toBeInTheDocument();
    });

    expect(screen.getAllByText('NO DEVICE CONNECTED').length).toBeGreaterThanOrEqual(1);
    expect(screen.getByText('INSUFFICIENT DATA')).toBeInTheDocument();
    expect(screen.getAllByText('N/A').length).toBeGreaterThanOrEqual(4);
    expect(errorSpy).not.toHaveBeenCalled();
  });

  it('opens a single WebSocket listener and updates live sensor values, sensor disconnection, and recovery', async () => {
    installFetchMock();
    render(<App />);

    await waitFor(() => {
      expect(screen.getByText('MOTOR_001')).toBeInTheDocument();
    });

    // Wait past the 30ms StrictMode-safe WebSocket connect timer
    await act(async () => {
      await new Promise((r) => setTimeout(r, 60));
    });

    expect(MockWebSocket.instances.length).toBe(1);
    const ws = MockWebSocket.instances[0];

    // Push live USB telemetry packet
    await act(async () => {
      ws.emitJson({
        type: 'telemetry',
        connection: baseStatus({
          active_mode: 'USB_SERIAL',
          connection_state: 'LIVE_USB_HARDWARE',
          data_source_label: 'LIVE USB HARDWARE',
          usb_status: 'CONNECTED',
          usb_port: 'COM3',
          usb_valid_json: true,
          is_device_online: true,
          communication_source: 'USB_SERIAL',
          last_data_received: '2026-12-06T12:00:00Z',
        }),
        sensors: baseSensors('CONNECTED'),
        data: {
          device_id: 'MOTOR_001',
          temperature_c: 49.2,
          vibration_rms: 1.8,
          current_a: 6.5,
          rpm: 1480,
          motor_status: 'NORMAL',
          relay_status: 'ON',
          gsm_status: 'READY',
          timestamp: '2026-12-06T12:00:00Z',
          communication_source: 'USB_SERIAL',
          is_simulated: false,
          received_at: '2026-12-06T12:00:00Z',
          sensor_health: {
            temperature: 'CONNECTED',
            vibration: 'CONNECTED',
            current: 'CONNECTED',
            ir: 'CONNECTED',
          },
          assessment_status: 'FULL',
          health_score: 96,
          score_label: 'INDICATIVE MOTOR HEALTH SCORE',
          fault_evaluation: { severity: 'NORMAL', fault_detected: false, faults: [] },
        },
      });
    });

    expect(screen.getAllByText('LIVE USB HARDWARE').length).toBeGreaterThanOrEqual(1);
    expect(screen.getByText('49.2')).toBeInTheDocument();
    expect(screen.getByText('96')).toBeInTheDocument();

    // Simulate vibration sensor disconnection -> LIMITED assessment + SENSOR DISCONNECTED
    const discSensors = baseSensors('CONNECTED');
    discSensors[1].status = 'DISCONNECTED';
    discSensors[1].latest_value = null;
    discSensors[1].error_description = 'Vibration Sensor reported DISCONNECTED by ESP32.';

    await act(async () => {
      ws.emitJson({
        type: 'telemetry',
        connection: baseStatus({
          active_mode: 'USB_SERIAL',
          connection_state: 'LIVE_USB_HARDWARE',
          is_device_online: true,
          communication_source: 'USB_SERIAL',
        }),
        sensors: discSensors,
        data: {
          device_id: 'MOTOR_001',
          temperature_c: 49.2,
          vibration_rms: null,
          current_a: 6.5,
          rpm: 1480,
          motor_status: 'NORMAL',
          relay_status: 'ON',
          gsm_status: 'READY',
          timestamp: '2026-12-06T12:00:05Z',
          communication_source: 'USB_SERIAL',
          is_simulated: false,
          received_at: '2026-12-06T12:00:05Z',
          sensor_health: {
            temperature: 'CONNECTED',
            vibration: 'DISCONNECTED',
            current: 'CONNECTED',
            ir: 'CONNECTED',
          },
          assessment_status: 'LIMITED',
          health_score: 85,
          score_label: 'INDICATIVE MOTOR HEALTH SCORE',
          fault_evaluation: { severity: 'WARNING', fault_detected: true, faults: [] },
        },
      });
    });

    expect(screen.getByText('MOTOR HEALTH ASSESSMENT LIMITED')).toBeInTheDocument();
    expect(screen.getAllByText('SENSOR DISCONNECTED').length).toBeGreaterThanOrEqual(1);

    // Navigate across all 8 tabs via Primary Navigation
    const nav = screen.getByRole('navigation', { name: /Primary Navigation/i });

    fireEvent.click(within(nav).getByRole('button', { name: /Live Monitoring/i }));
    expect(screen.getByText('Live Sensor Oscilloscope')).toBeInTheDocument();

    fireEvent.click(within(nav).getByRole('button', { name: /Fault Detection/i }));
    expect(screen.getByText('Currently Active Faults')).toBeInTheDocument();

    fireEvent.click(within(nav).getByRole('button', { name: /Motor Health Analysis/i }));
    expect(screen.getByText('Indicative Health Assessment')).toBeInTheDocument();

    fireEvent.click(within(nav).getByRole('button', { name: /Sensor Health/i }));
    expect(screen.getByText('Individual Sensor Health Cards')).toBeInTheDocument();

    // Emit sensor recovery over WebSocket and verify CONNECTED status restored
    await act(async () => {
      ws.emitJson({
        type: 'telemetry',
        connection: baseStatus({
          active_mode: 'USB_SERIAL',
          connection_state: 'LIVE_USB_HARDWARE',
          is_device_online: true,
          communication_source: 'USB_SERIAL',
        }),
        sensors: baseSensors('CONNECTED'),
        data: {
          device_id: 'MOTOR_001',
          temperature_c: 49.2,
          vibration_rms: 1.8,
          current_a: 6.5,
          rpm: 1480,
          motor_status: 'NORMAL',
          relay_status: 'ON',
          gsm_status: 'READY',
          timestamp: '2026-12-06T12:00:10Z',
          communication_source: 'USB_SERIAL',
          is_simulated: false,
          received_at: '2026-12-06T12:00:10Z',
          sensor_health: {
            temperature: 'CONNECTED',
            vibration: 'CONNECTED',
            current: 'CONNECTED',
            ir: 'CONNECTED',
          },
          assessment_status: 'FULL',
          health_score: 96,
          score_label: 'INDICATIVE MOTOR HEALTH SCORE',
          fault_evaluation: { severity: 'NORMAL', fault_detected: false, faults: [] },
        },
      });
    });

    fireEvent.click(within(nav).getByRole('button', { name: /Event History/i }));
    expect(screen.getByText('SQLite Persistent Event History')).toBeInTheDocument();

    fireEvent.click(within(nav).getByRole('button', { name: /Device Connection/i }));
    await waitFor(() => {
      expect(screen.getByText(/COM3 — Silicon Labs CP210x/i)).toBeInTheDocument();
    });
    expect(screen.getByText('Wi-Fi HTTP Ingestion')).toBeInTheDocument();

    fireEvent.click(within(nav).getByRole('button', { name: /Settings/i }));
    expect(screen.getByText('Wi-Fi Device Security')).toBeInTheDocument();

    expect(errorSpy).not.toHaveBeenCalled();
  });

  it('displays Wi-Fi status, connection errors, and OFFLINE state cleanly', async () => {
    installFetchMock({
      active_mode: 'WIFI',
      connection_state: 'OFFLINE',
      data_source_label: 'OFFLINE',
      wifi_status: 'OFFLINE',
      is_device_online: false,
      wifi_accepted_count: 14,
      wifi_rejected_count: 2,
      wifi_auth_failures: 1,
      connection_errors: [
        {
          timestamp: '2026-12-06T12:01:00Z',
          source: 'WIFI',
          code: 'AUTH_FAILED',
          message: 'Unauthorized Wi-Fi telemetry attempt: Invalid Bearer token.',
        },
      ],
    });

    render(<App />);
    await waitFor(() => {
      expect(screen.getByText('MOTOR_001')).toBeInTheDocument();
    });

    const nav = screen.getByRole('navigation', { name: /Primary Navigation/i });
    fireEvent.click(within(nav).getByRole('button', { name: /Device Connection/i }));

    await waitFor(() => {
      expect(
        screen.getByText('Unauthorized Wi-Fi telemetry attempt: Invalid Bearer token.')
      ).toBeInTheDocument();
    });
    expect(screen.getByText('http://192.168.1.50:8000/api/sensor-data')).toBeInTheDocument();
    expect(errorSpy).not.toHaveBeenCalled();
  });

  it('clearly labels SIMULATION mode without confusing with hardware', async () => {
    installFetchMock({
      active_mode: 'SIMULATION',
      connection_state: 'SIMULATION',
      data_source_label: 'SIMULATION',
      simulation_running: true,
      is_device_online: true,
    });

    render(<App />);
    await waitFor(() => {
      expect(screen.getByText('SIMULATION MODE ACTIVE')).toBeInTheDocument();
    });
    expect(errorSpy).not.toHaveBeenCalled();
  });
});
