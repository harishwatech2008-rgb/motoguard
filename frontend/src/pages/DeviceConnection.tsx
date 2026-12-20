import React, { useCallback, useEffect, useState } from 'react';
import {
  AlertCircle,
  CheckCircle2,
  Copy,
  FlaskConical,
  Plug,
  PowerOff,
  RefreshCw,
  Unplug,
  Usb,
  Wifi,
} from 'lucide-react';
import { RelaySafetyBanner } from '../components/RelaySafetyBanner';
import { api } from '../services/api';
import type {
  CommunicationMode,
  ConnectionStatusResponse,
  SerialPortInfo,
  SimulationStatusResponse,
} from '../types/telemetry';
import { formatDateTime } from '../utils/format';

interface DeviceConnectionProps {
  connection: ConnectionStatusResponse | null;
  simulation: SimulationStatusResponse;
  onRefreshConnection: () => Promise<ConnectionStatusResponse>;
  onSelectMode: (
    mode: CommunicationMode,
    port?: string,
    baud_rate?: number
  ) => Promise<ConnectionStatusResponse>;
  onConnectUsb: (
    port: string,
    baud_rate?: number,
    auto_reconnect?: boolean
  ) => Promise<ConnectionStatusResponse>;
  onDisconnectUsb: () => Promise<ConnectionStatusResponse>;
  onStartSimulation: (params?: {
    device_id?: string;
    interval_sec?: number;
    inject_faults?: boolean;
  }) => Promise<SimulationStatusResponse>;
  onStopSimulation: () => Promise<SimulationStatusResponse>;
}

const BAUD_RATES = [9600, 57600, 115200, 230400, 460800, 921600];

export const DeviceConnection: React.FC<DeviceConnectionProps> = React.memo(
  ({
    connection,
    simulation,
    onRefreshConnection,
    onSelectMode,
    onConnectUsb,
    onDisconnectUsb,
    onStartSimulation,
    onStopSimulation,
  }) => {
    const [ports, setPorts] = useState<SerialPortInfo[]>(connection?.available_ports ?? []);
    const [selectedPort, setSelectedPort] = useState<string>(connection?.usb_port ?? '');
    const [baudRate, setBaudRate] = useState<number>(connection?.usb_baud_rate ?? 115200);
    const [autoReconnect, setAutoReconnect] = useState<boolean>(
      connection?.usb_auto_reconnect ?? true
    );
    const [scanning, setScanning] = useState(false);
    const [busy, setBusy] = useState(false);
    const [actionError, setActionError] = useState<string | null>(null);
    const [actionSuccess, setActionSuccess] = useState<string | null>(null);
    const [simDeviceId, setSimDeviceId] = useState(simulation.device_id || 'MOTOR_SIM_001');
    const [simInterval, setSimInterval] = useState(simulation.interval_sec || 1.0);
    const [simInjectFaults, setSimInjectFaults] = useState(simulation.inject_faults);

    const scanPorts = useCallback(async () => {
      setScanning(true);
      try {
        const res = await api.getSerialPorts();
        setPorts(res.ports);
        if (res.ports.length > 0) {
          setSelectedPort((prev) => prev || res.ports[0].device);
        }
        await onRefreshConnection();
        setActionError(null);
      } catch (err) {
        setActionError(err instanceof Error ? err.message : 'Failed to discover COM ports');
      } finally {
        setScanning(false);
      }
    }, [onRefreshConnection]);

    useEffect(() => {
      scanPorts();
    }, [scanPorts]);

    async function handleModeSwitch(mode: CommunicationMode) {
      setBusy(true);
      setActionError(null);
      setActionSuccess(null);
      try {
        await onSelectMode(
          mode,
          mode === 'USB_SERIAL' && selectedPort ? selectedPort : undefined,
          mode === 'USB_SERIAL' ? baudRate : undefined
        );
        setActionSuccess(`Active communication mode switched to ${mode}.`);
      } catch (err) {
        setActionError(err instanceof Error ? err.message : `Failed to switch mode to ${mode}`);
      } finally {
        setBusy(false);
      }
    }

    async function handleConnectUsb() {
      if (!selectedPort) {
        setActionError('Select or enter a COM port before connecting.');
        return;
      }
      setBusy(true);
      setActionError(null);
      setActionSuccess(null);
      try {
        await onConnectUsb(selectedPort, baudRate, autoReconnect);
        setActionSuccess(`Connected USB_SERIAL on ${selectedPort} at ${baudRate} baud.`);
      } catch (err) {
        setActionError(err instanceof Error ? err.message : 'USB serial connection failed');
      } finally {
        setBusy(false);
      }
    }

    async function handleDisconnectUsb() {
      setBusy(true);
      setActionError(null);
      setActionSuccess(null);
      try {
        await onDisconnectUsb();
        setActionSuccess('USB serial disconnected.');
      } catch (err) {
        setActionError(err instanceof Error ? err.message : 'USB disconnect failed');
      } finally {
        setBusy(false);
      }
    }

    async function handleStartSim() {
      setBusy(true);
      setActionError(null);
      try {
        await onStartSimulation({
          device_id: simDeviceId.trim() || 'MOTOR_SIM_001',
          interval_sec: simInterval,
          inject_faults: simInjectFaults,
        });
        setActionSuccess('Simulation generator started.');
      } catch (err) {
        setActionError(err instanceof Error ? err.message : 'Failed to start simulation');
      } finally {
        setBusy(false);
      }
    }

    async function handleStopSim() {
      setBusy(true);
      setActionError(null);
      try {
        await onStopSimulation();
        setActionSuccess('Simulation generator stopped.');
      } catch (err) {
        setActionError(err instanceof Error ? err.message : 'Failed to stop simulation');
      } finally {
        setBusy(false);
      }
    }

    function copyWifiUrl() {
      if (!connection?.wifi_ingest_url) return;
      navigator.clipboard?.writeText(connection.wifi_ingest_url);
      setActionSuccess(`Copied Wi-Fi ingest URL: ${connection.wifi_ingest_url}`);
    }

    const activeMode = connection?.active_mode ?? 'DISCONNECTED';
    const usbConnected = connection?.usb_status === 'CONNECTED';

    return (
      <div className="space-y-6">
        {/* Communication Mode Selector Card */}
        <div className="glass-panel rounded-2xl p-5 space-y-4">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <div>
              <h2 className="text-base font-bold text-white">Communication Mode Selection</h2>
              <p className="text-xs text-slate-400">
                Select how <code className="font-mono">motorguard-backend</code> accepts ESP32
                telemetry (<code className="font-mono">/api/connection/mode</code>)
              </p>
            </div>
            <button
              type="button"
              onClick={scanPorts}
              disabled={scanning}
              className="inline-flex items-center gap-1.5 px-3 py-2 rounded-xl bg-slate-800 border border-slate-700 hover:border-cyan-500/40 text-xs font-semibold text-slate-200 cursor-pointer"
            >
              <RefreshCw className={`h-3.5 w-3.5 ${scanning ? 'animate-spin' : ''}`} />
              <span>{scanning ? 'Refreshing...' : 'Refresh Status & Ports'}</span>
            </button>
          </div>

          <div className="grid grid-cols-1 md:grid-cols-3 gap-3">
            <button
              type="button"
              disabled={busy}
              onClick={() => handleModeSwitch('USB_SERIAL')}
              className={`p-4 rounded-xl border text-left transition cursor-pointer ${
                activeMode === 'USB_SERIAL'
                  ? 'bg-cyan-500/15 border-cyan-400/60 text-white'
                  : 'bg-slate-900/75 border-slate-800 text-slate-300 hover:border-cyan-500/40'
              }`}
            >
              <div className="flex items-center justify-between">
                <span className="flex items-center gap-2 font-mono font-bold text-sm">
                  <Usb className="h-4 w-4 text-cyan-400" />
                  USB_SERIAL
                </span>
                {activeMode === 'USB_SERIAL' && (
                  <span className="text-[10px] font-mono px-2 py-0.5 rounded bg-cyan-500/20 text-cyan-200">
                    ACTIVE
                  </span>
                )}
              </div>
              <p className="mt-1.5 text-xs text-slate-400">
                Direct ESP32 USB cable serial stream (115200 baud NDJSON).
              </p>
            </button>

            <button
              type="button"
              disabled={busy}
              onClick={() => handleModeSwitch('WIFI')}
              className={`p-4 rounded-xl border text-left transition cursor-pointer ${
                activeMode === 'WIFI'
                  ? 'bg-sky-500/15 border-sky-400/60 text-white'
                  : 'bg-slate-900/75 border-slate-800 text-slate-300 hover:border-sky-500/40'
              }`}
            >
              <div className="flex items-center justify-between">
                <span className="flex items-center gap-2 font-mono font-bold text-sm">
                  <Wifi className="h-4 w-4 text-sky-400" />
                  WIFI
                </span>
                {activeMode === 'WIFI' && (
                  <span className="text-[10px] font-mono px-2 py-0.5 rounded bg-sky-500/20 text-sky-200">
                    ACTIVE
                  </span>
                )}
              </div>
              <p className="mt-1.5 text-xs text-slate-400">
                HTTP POST telemetry to backend <code className="font-mono">/api/sensor-data</code>.
              </p>
            </button>

            <button
              type="button"
              disabled={busy}
              onClick={() => handleModeSwitch('DISCONNECTED')}
              className={`p-4 rounded-xl border text-left transition cursor-pointer ${
                activeMode === 'DISCONNECTED'
                  ? 'bg-slate-700/35 border-slate-500/70 text-white'
                  : 'bg-slate-900/75 border-slate-800 text-slate-300 hover:border-slate-600'
              }`}
            >
              <div className="flex items-center justify-between">
                <span className="flex items-center gap-2 font-mono font-bold text-sm">
                  <PowerOff className="h-4 w-4 text-slate-400" />
                  DISCONNECTED
                </span>
                {activeMode === 'DISCONNECTED' && (
                  <span className="text-[10px] font-mono px-2 py-0.5 rounded bg-slate-700 text-slate-200">
                    ACTIVE
                  </span>
                )}
              </div>
              <p className="mt-1.5 text-xs text-slate-400">
                Close serial port and ignore hardware ingestion.
              </p>
            </button>
          </div>

          {actionError && (
            <div className="rounded-xl bg-red-500/15 border border-red-500/40 px-4 py-2.5 text-xs text-red-200 flex items-center gap-2">
              <AlertCircle className="h-4 w-4 shrink-0" />
              <span>{actionError}</span>
            </div>
          )}
          {actionSuccess && (
            <div className="rounded-xl bg-emerald-500/15 border border-emerald-500/40 px-4 py-2.5 text-xs text-emerald-200 flex items-center gap-2">
              <CheckCircle2 className="h-4 w-4 shrink-0" />
              <span>{actionSuccess}</span>
            </div>
          )}
        </div>

        <div className="grid grid-cols-1 xl:grid-cols-12 gap-6">
          {/* Left: USB Serial + Wi-Fi Endpoint + Live Backend Status */}
          <div className="xl:col-span-7 glass-panel rounded-2xl p-6 space-y-5">
            <div className="flex items-center gap-2.5">
              <div className="h-10 w-10 rounded-xl bg-cyan-500/15 border border-cyan-500/35 flex items-center justify-center">
                <Usb className="h-5 w-5 text-cyan-400" />
              </div>
              <div>
                <h2 className="text-base font-bold text-white">USB Serial Port Controls</h2>
                <p className="text-xs text-slate-400">
                  Discover COM ports and connect/disconnect via backend PySerial manager
                </p>
              </div>
            </div>

            {/* Port & Baud Selection */}
            <div className="grid grid-cols-1 sm:grid-cols-3 gap-4">
              <label className="sm:col-span-2 space-y-1.5 text-xs">
                <span className="text-slate-400 font-medium block">Discovered COM Ports</span>
                <select
                  value={selectedPort}
                  onChange={(e) => setSelectedPort(e.target.value)}
                  disabled={usbConnected || busy}
                  className="w-full rounded-xl bg-slate-900 border border-slate-700 px-3 py-2.5 font-mono text-sm text-white focus:outline-none focus:border-cyan-400 disabled:opacity-60"
                >
                  {ports.length === 0 ? (
                    <option value="">No COM ports detected</option>
                  ) : (
                    ports.map((p) => (
                      <option key={p.device} value={p.device}>
                        {p.device} — {p.description}
                      </option>
                    ))
                  )}
                </select>
              </label>

              <label className="space-y-1.5 text-xs">
                <span className="text-slate-400 font-medium block">Baud Rate</span>
                <select
                  value={baudRate}
                  onChange={(e) => setBaudRate(Number(e.target.value))}
                  disabled={usbConnected || busy}
                  className="w-full rounded-xl bg-slate-900 border border-slate-700 px-3 py-2.5 font-mono text-sm text-white focus:outline-none focus:border-cyan-400 disabled:opacity-60"
                >
                  {BAUD_RATES.map((rate) => (
                    <option key={rate} value={rate}>
                      {rate} {rate === 115200 ? '(Default)' : ''}
                    </option>
                  ))}
                </select>
              </label>
            </div>

            <div className="grid grid-cols-1 sm:grid-cols-2 gap-4 items-center">
              <label className="block space-y-1.5 text-xs">
                <span className="text-slate-400">Manual Port Name (e.g., COM3)</span>
                <input
                  type="text"
                  value={selectedPort}
                  onChange={(e) => setSelectedPort(e.target.value)}
                  disabled={usbConnected || busy}
                  placeholder="COM3"
                  className="w-full rounded-xl bg-slate-900/90 border border-slate-700 px-3 py-2 font-mono text-xs text-slate-200 focus:outline-none focus:border-cyan-400 disabled:opacity-60"
                />
              </label>

              <label className="flex items-center gap-2.5 text-xs text-slate-300 pt-5 cursor-pointer">
                <input
                  type="checkbox"
                  checked={autoReconnect}
                  onChange={(e) => setAutoReconnect(e.target.checked)}
                  disabled={usbConnected || busy}
                  className="h-4 w-4 rounded accent-cyan-400"
                />
                <span>Enable backend USB auto-reconnect</span>
              </label>
            </div>

            {/* Connect / Disconnect Action Buttons */}
            <div className="flex flex-wrap gap-3">
              <button
                type="button"
                onClick={handleConnectUsb}
                disabled={usbConnected || busy || !selectedPort}
                className="flex-1 min-w-[160px] inline-flex items-center justify-center gap-2 px-4 py-2.5 rounded-xl bg-gradient-to-r from-cyan-500 to-sky-600 hover:from-cyan-400 hover:to-sky-500 text-slate-950 font-bold text-sm transition disabled:opacity-40 cursor-pointer"
              >
                <Plug className="h-4 w-4" />
                <span>CONNECT USB</span>
              </button>

              <button
                type="button"
                onClick={handleDisconnectUsb}
                disabled={(!usbConnected && activeMode !== 'USB_SERIAL') || busy}
                className="flex-1 min-w-[160px] inline-flex items-center justify-center gap-2 px-4 py-2.5 rounded-xl bg-red-500/20 border border-red-500/45 hover:bg-red-500/30 text-red-200 font-bold text-sm transition disabled:opacity-40 cursor-pointer"
              >
                <Unplug className="h-4 w-4" />
                <span>DISCONNECT USB</span>
              </button>
            </div>

            {/* Live Backend Status Grid (/api/connection/status) */}
            <div className="grid grid-cols-2 sm:grid-cols-4 gap-3 pt-2">
              <div className="rounded-xl bg-slate-900/80 border border-slate-800 p-3">
                <div className="text-[10px] font-mono uppercase text-slate-400">USB Status</div>
                <div
                  className={`text-sm font-mono font-bold mt-1 ${
                    usbConnected ? 'text-emerald-400' : 'text-slate-300'
                  }`}
                >
                  {connection?.usb_status ?? 'DISCONNECTED'}
                </div>
              </div>

              <div className="rounded-xl bg-slate-900/80 border border-slate-800 p-3">
                <div className="text-[10px] font-mono uppercase text-slate-400">Wi-Fi Status</div>
                <div className="text-sm font-mono font-bold text-sky-300 mt-1">
                  {connection?.wifi_status ?? 'INACTIVE'}
                </div>
              </div>

              <div className="rounded-xl bg-slate-900/80 border border-slate-800 p-3">
                <div className="text-[10px] font-mono uppercase text-slate-400">Device Online</div>
                <div
                  className={`text-sm font-mono font-bold mt-1 ${
                    connection?.is_device_online ? 'text-emerald-400' : 'text-slate-400'
                  }`}
                >
                  {connection?.is_device_online ? 'ONLINE' : 'OFFLINE'}
                </div>
              </div>

              <div className="rounded-xl bg-slate-900/80 border border-slate-800 p-3">
                <div className="text-[10px] font-mono uppercase text-slate-400">Dedup Drops</div>
                <div className="text-sm font-mono font-bold text-white mt-1 tabular-nums">
                  {connection?.duplicates_suppressed ?? 0}
                </div>
              </div>
            </div>

            {/* Wi-Fi Endpoint & Last Data Metadata */}
            <div className="rounded-xl bg-slate-950/75 border border-slate-800 p-4 space-y-2.5 text-xs">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <span className="font-mono text-slate-400">Wi-Fi HTTP Ingest URL:</span>
                <button
                  type="button"
                  onClick={copyWifiUrl}
                  className="inline-flex items-center gap-1.5 font-mono text-cyan-300 hover:text-cyan-200 cursor-pointer"
                >
                  <span>{connection?.wifi_ingest_url ?? 'http://localhost:8000/api/sensor-data'}</span>
                  <Copy className="h-3.5 w-3.5" />
                </button>
              </div>
              <div className="flex flex-wrap items-center justify-between gap-2 text-slate-400 font-mono">
                <span>Last Data Received:</span>
                <span className="text-slate-200">
                  {formatDateTime(connection?.last_data_received)}
                  {connection?.seconds_since_last_data !== null &&
                  connection?.seconds_since_last_data !== undefined
                    ? ` (${connection.seconds_since_last_data}s ago)`
                    : ''}
                </span>
              </div>
              {connection?.wifi_last_client_ip && (
                <div className="flex items-center justify-between text-slate-400 font-mono">
                  <span>Last Wi-Fi Client IP:</span>
                  <span className="text-slate-200">{connection.wifi_last_client_ip}</span>
                </div>
              )}
            </div>
          </div>

          {/* Right: Separate Simulation Mode & Backend Connection Errors */}
          <div className="xl:col-span-5 space-y-6">
            {/* Simulation Mode Card */}
            <div className="glass-panel rounded-2xl p-6 space-y-4 border border-amber-500/25">
              <div className="flex items-center justify-between">
                <div className="flex items-center gap-2.5">
                  <div className="h-9 w-9 rounded-xl bg-amber-500/15 border border-amber-500/35 flex items-center justify-center">
                    <FlaskConical className="h-4 w-4 text-amber-300" />
                  </div>
                  <div>
                    <h2 className="text-base font-bold text-white">Simulation Mode</h2>
                    <p className="text-xs text-slate-400">
                      Backend generator (<code className="font-mono">/api/simulation/*</code>)
                    </p>
                  </div>
                </div>
                <span
                  className={`px-2.5 py-1 rounded-md text-[10px] font-mono font-bold border ${
                    simulation.running
                      ? 'bg-amber-500/20 text-amber-200 border-amber-400/50'
                      : 'bg-slate-800 text-slate-400 border-slate-700'
                  }`}
                >
                  {simulation.running ? `RUNNING (${simulation.ticks})` : 'STOPPED'}
                </span>
              </div>

              <div className="grid grid-cols-2 gap-3 text-xs">
                <label className="space-y-1">
                  <span className="text-slate-400 block">Simulated Device ID</span>
                  <input
                    type="text"
                    value={simDeviceId}
                    onChange={(e) => setSimDeviceId(e.target.value)}
                    disabled={simulation.running}
                    className="w-full rounded-xl bg-slate-900 border border-slate-700 px-3 py-2 font-mono text-white focus:outline-none focus:border-amber-400 disabled:opacity-60"
                  />
                </label>
                <label className="space-y-1">
                  <span className="text-slate-400 block">Interval (seconds)</span>
                  <input
                    type="number"
                    step="0.2"
                    min="0.2"
                    max="60"
                    value={simInterval}
                    onChange={(e) => setSimInterval(Number(e.target.value) || 1.0)}
                    disabled={simulation.running}
                    className="w-full rounded-xl bg-slate-900 border border-slate-700 px-3 py-2 font-mono text-white focus:outline-none focus:border-amber-400 disabled:opacity-60"
                  />
                </label>
              </div>

              <label className="flex items-center gap-2.5 text-xs text-slate-200 cursor-pointer">
                <input
                  type="checkbox"
                  checked={simInjectFaults}
                  onChange={(e) => setSimInjectFaults(e.target.checked)}
                  disabled={simulation.running}
                  className="h-4 w-4 rounded accent-amber-400"
                />
                <span>Inject periodic critical fault + relay trip (every 5th tick)</span>
              </label>

              <div className="flex gap-3">
                <button
                  type="button"
                  onClick={handleStartSim}
                  disabled={simulation.running || busy}
                  className="flex-1 py-2.5 rounded-xl bg-amber-500/20 border border-amber-400/50 text-xs font-bold text-amber-100 hover:bg-amber-500/30 disabled:opacity-40 cursor-pointer"
                >
                  Start Simulation
                </button>
                <button
                  type="button"
                  onClick={handleStopSim}
                  disabled={!simulation.running || busy}
                  className="flex-1 py-2.5 rounded-xl border border-slate-700 bg-slate-900 text-xs font-semibold text-slate-300 hover:border-cyan-500/40 disabled:opacity-40 cursor-pointer"
                >
                  Stop Simulation
                </button>
              </div>
            </div>

            {/* Backend Connection Errors Log */}
            <div className="glass-panel rounded-2xl p-5 space-y-3">
              <div className="flex items-center justify-between">
                <h3 className="text-sm font-bold text-white">Backend Connection Errors</h3>
                <span className="text-[11px] font-mono text-slate-400">
                  {connection?.connection_errors.length ?? 0} entries
                </span>
              </div>

              {connection && connection.connection_errors.length > 0 ? (
                <div className="space-y-2 max-h-64 overflow-y-auto pr-1">
                  {connection.connection_errors.map((err, idx) => (
                    <div
                      key={`${err.timestamp}-${idx}`}
                      className="rounded-xl bg-red-950/20 border border-red-500/30 p-3 text-xs space-y-1"
                    >
                      <div className="flex items-center justify-between font-mono text-[10px] text-red-300">
                        <span>{err.source}</span>
                        <span>{formatDateTime(err.timestamp)}</span>
                      </div>
                      <div className="text-red-100">{err.message}</div>
                    </div>
                  ))}
                </div>
              ) : (
                <div className="rounded-xl border border-dashed border-slate-800 py-8 text-center text-xs font-mono text-slate-500">
                  No backend connection or JSON framing errors logged.
                </div>
              )}
            </div>
          </div>
        </div>

        <RelaySafetyBanner />
      </div>
    );
  }
);
