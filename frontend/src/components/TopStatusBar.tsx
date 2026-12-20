import React from 'react';
import { FlaskConical, Radio, RefreshCw, Usb, Wifi, WifiOff } from 'lucide-react';
import type { ConnectionStatusResponse, TelemetryRecord } from '../types/telemetry';
import {
  deriveDashboardStatus,
  formatTimestamp,
  statusColors,
} from '../utils/format';

interface TopStatusBarProps {
  telemetry: TelemetryRecord | null;
  connection: ConnectionStatusResponse | null;
  wsConnected: boolean;
  onToggleSimulation: (enabled: boolean) => void;
  onNavigateConnection: () => void;
}

export const TopStatusBar: React.FC<TopStatusBarProps> = React.memo(
  ({ telemetry, connection, wsConnected, onToggleSimulation, onNavigateConnection }) => {
    const status = deriveDashboardStatus(telemetry, connection);
    const colors = statusColors(status);
    const simRunning = Boolean(connection?.simulation_running);
    const activeMode = connection?.active_mode ?? 'DISCONNECTED';

    return (
      <header className="sticky top-0 z-20 border-b border-cyan-500/15 bg-[#090e17]/90 backdrop-blur-xl px-4 sm:px-6 py-3">
        <div className="flex flex-wrap items-center justify-between gap-3">
          {/* Left: Asset ID & Status */}
          <div className="flex flex-wrap items-center gap-3">
            <div className="flex items-center gap-2 px-3 py-1.5 rounded-lg bg-slate-900/90 border border-slate-700/70">
              <span className="text-[11px] font-mono uppercase tracking-wider text-slate-400">
                Asset
              </span>
              <span className="text-sm font-mono font-bold text-cyan-300">
                {telemetry?.device_id ?? connection?.device_id ?? 'MOTOR_001'}
              </span>
            </div>

            <div
              className={`inline-flex items-center gap-2 px-3 py-1.5 rounded-lg border text-xs font-mono font-semibold ${colors.badge}`}
            >
              <span className={`h-2 w-2 rounded-full ${colors.dot}`} />
              <span>{status}</span>
            </div>

            {/* Source indicator (Simulation vs USB_SERIAL vs WIFI vs DISCONNECTED) */}
            {simRunning || telemetry?.communication_source === 'SIMULATION' ? (
              <div className="inline-flex items-center gap-2 px-3 py-1.5 rounded-lg border border-amber-500/40 bg-amber-500/15 text-amber-200 text-xs font-mono font-semibold">
                <FlaskConical className="h-3.5 w-3.5 text-amber-300" />
                <span>
                  {simRunning ? 'SIMULATED DATA ACTIVE' : 'LAST PACKET: SIMULATION (STOPPED)'}
                </span>
              </div>
            ) : activeMode === 'USB_SERIAL' ? (
              <button
                type="button"
                onClick={onNavigateConnection}
                className="inline-flex items-center gap-2 px-3 py-1.5 rounded-lg border border-cyan-500/35 bg-cyan-500/10 text-cyan-200 text-xs font-mono cursor-pointer"
              >
                <Usb className="h-3.5 w-3.5 text-cyan-400" />
                <span>
                  USB {connection?.usb_port ?? 'UNBOUND'} ({connection?.usb_status ?? 'DISCONNECTED'})
                </span>
              </button>
            ) : activeMode === 'WIFI' ? (
              <button
                type="button"
                onClick={onNavigateConnection}
                className="inline-flex items-center gap-2 px-3 py-1.5 rounded-lg border border-sky-500/35 bg-sky-500/10 text-sky-200 text-xs font-mono cursor-pointer"
              >
                <Wifi className="h-3.5 w-3.5 text-sky-400" />
                <span>WI-FI ({connection?.wifi_status ?? 'LISTENING'})</span>
              </button>
            ) : (
              <button
                type="button"
                onClick={onNavigateConnection}
                className="inline-flex items-center gap-2 px-3 py-1.5 rounded-lg border border-slate-700 bg-slate-800/70 hover:border-cyan-500/40 text-slate-300 text-xs font-mono transition cursor-pointer"
              >
                <WifiOff className="h-3.5 w-3.5 text-slate-400" />
                <span>DISCONNECTED — Select USB / Wi-Fi</span>
              </button>
            )}
          </div>

          {/* Right: Last timestamp, WS health, Quick Simulation Switch */}
          <div className="flex flex-wrap items-center gap-3">
            <div className="hidden sm:flex items-center gap-2 text-xs font-mono text-slate-400">
              <RefreshCw className="h-3.5 w-3.5 text-slate-500" />
              <span>Last Rx:</span>
              <span className="text-slate-200 tabular-nums">
                {formatTimestamp(connection?.last_data_received ?? telemetry?.received_at)}
              </span>
            </div>

            <div
              className={`inline-flex items-center gap-1.5 px-2.5 py-1 rounded-md text-[11px] font-mono border ${
                wsConnected
                  ? 'bg-sky-500/10 text-sky-300 border-sky-500/30'
                  : 'bg-red-500/10 text-red-300 border-red-500/30'
              }`}
            >
              <Radio className="h-3 w-3" />
              <span>{wsConnected ? 'WS /ws/live' : 'WS RECONNECTING'}</span>
            </div>

            <button
              type="button"
              onClick={() => onToggleSimulation(!simRunning)}
              className={`inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg text-xs font-semibold border transition cursor-pointer ${
                simRunning
                  ? 'bg-amber-500/20 text-amber-200 border-amber-400/50 hover:bg-amber-500/30'
                  : 'bg-slate-800/80 text-slate-300 border-slate-700 hover:border-cyan-500/40 hover:text-cyan-200'
              }`}
              title="Toggle standalone Simulation Mode without mixing into hardware telemetry"
            >
              <FlaskConical className="h-3.5 w-3.5" />
              <span>{simRunning ? 'Stop Simulation' : 'Simulation Mode'}</span>
            </button>
          </div>
        </div>
      </header>
    );
  }
);
