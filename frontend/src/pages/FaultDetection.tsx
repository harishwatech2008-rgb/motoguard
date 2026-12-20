import React from 'react';
import { AlertTriangle, CheckCircle2, Info, RefreshCw, Sliders, WifiOff } from 'lucide-react';
import {
  BACKEND_THRESHOLDS,
  type ConnectionStatusResponse,
  type FaultEvent,
  type TelemetryRecord,
} from '../types/telemetry';
import { formatDateTime, severityBadgeClass } from '../utils/format';

interface FaultDetectionProps {
  telemetry: TelemetryRecord | null;
  connection: ConnectionStatusResponse | null;
  faults: FaultEvent[];
  onRefreshFaults: () => Promise<FaultEvent[]>;
}

export const FaultDetection: React.FC<FaultDetectionProps> = React.memo(
  ({ telemetry, connection, faults, onRefreshFaults }) => {
    const activeFaults = telemetry?.fault_evaluation?.faults ?? [];
    const latestErrors = connection?.connection_errors ?? [];

    return (
      <div className="space-y-6">
        {/* Honest methodology banner */}
        <div className="rounded-xl border border-cyan-500/30 bg-cyan-950/20 px-4 py-3 flex flex-wrap items-center justify-between gap-3 text-xs text-slate-300">
          <div className="flex items-start gap-3">
            <Info className="h-4 w-4 text-cyan-400 shrink-0 mt-0.5" />
            <div>
              <span className="font-semibold text-cyan-300">
                Backend FaultEngine Diagnostics:{' '}
              </span>
              All fault states below come directly from{' '}
              <code className="font-mono text-cyan-200">motorguard-backend</code>{' '}
              deterministic threshold evaluation (not ML prediction).
            </div>
          </div>

          <button
            type="button"
            onClick={onRefreshFaults}
            className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-slate-800 border border-slate-700 text-xs text-slate-200 hover:border-cyan-500/40 cursor-pointer"
          >
            <RefreshCw className="h-3.5 w-3.5" />
            <span>Sync Faults</span>
          </button>
        </div>

        <div className="grid grid-cols-1 xl:grid-cols-12 gap-6">
          {/* Live Backend Fault Evaluation + Connection Diagnostics */}
          <div className="xl:col-span-7 glass-panel rounded-2xl p-5 space-y-4">
            <div className="flex items-center justify-between">
              <div>
                <h2 className="text-base font-bold text-white">Active Backend Fault Evaluation</h2>
                <p className="text-xs text-slate-400">
                  Evaluated by FastAPI FaultEngine on the latest incoming packet
                </p>
              </div>
              <span className="text-xs font-mono px-2.5 py-1 rounded-lg bg-slate-900 border border-slate-700 text-slate-300">
                Severity: {telemetry?.fault_evaluation?.severity ?? 'OFFLINE'}
              </span>
            </div>

            {/* Connection / Offline Health Row */}
            <div
              className={`rounded-xl p-4 border ${
                !connection?.is_device_online
                  ? 'bg-amber-950/20 border-amber-500/40'
                  : 'bg-slate-900/65 border-slate-800/90'
              }`}
            >
              <div className="flex items-center justify-between gap-2">
                <div className="flex items-center gap-2.5">
                  {connection?.is_device_online ? (
                    <CheckCircle2 className="h-4 w-4 text-emerald-400" />
                  ) : (
                    <WifiOff className="h-4 w-4 text-amber-400" />
                  )}
                  <span className="text-sm font-semibold text-white">
                    Device Link ({connection?.active_mode ?? 'DISCONNECTED'})
                  </span>
                </div>
                <span
                  className={`px-2 py-0.5 rounded text-[10px] font-mono font-bold border ${
                    connection?.is_device_online
                      ? 'bg-emerald-500/10 text-emerald-300 border-emerald-500/25'
                      : 'bg-amber-500/15 text-amber-300 border-amber-500/40'
                  }`}
                >
                  {connection?.is_device_online ? 'ONLINE' : 'OFFLINE / IDLE'}
                </span>
              </div>
              <p className="mt-1.5 text-xs text-slate-300">
                {connection?.is_device_online
                  ? `Receiving live telemetry via ${connection.communication_source}.`
                  : latestErrors[0]?.message ??
                    'No active telemetry stream within backend timeout window.'}
              </p>
            </div>

            {/* Active Faults on Latest Telemetry Packet */}
            {activeFaults.length > 0 ? (
              <div className="space-y-3">
                {activeFaults.map((fault) => (
                  <div
                    key={fault.id}
                    className={`rounded-xl p-4 border ${
                      fault.severity === 'CRITICAL'
                        ? 'bg-red-950/25 border-red-500/45'
                        : 'bg-amber-950/20 border-amber-500/40'
                    }`}
                  >
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <div className="flex items-center gap-2.5">
                        <AlertTriangle
                          className={`h-4 w-4 ${
                            fault.severity === 'CRITICAL' ? 'text-red-400' : 'text-amber-400'
                          }`}
                        />
                        <span className="text-sm font-semibold text-white">{fault.fault_type}</span>
                      </div>
                      <span
                        className={`px-2 py-0.5 rounded text-[10px] font-mono font-bold border ${severityBadgeClass(
                          fault.severity
                        )}`}
                      >
                        {fault.severity}
                      </span>
                    </div>
                    <p className="mt-1.5 text-xs text-slate-300">{fault.message}</p>
                    <div className="mt-1 text-[10px] font-mono text-slate-500">
                      {formatDateTime(fault.timestamp)} · Source: {fault.communication_source}
                    </div>
                  </div>
                ))}
              </div>
            ) : (
              <div className="rounded-xl bg-emerald-950/20 border border-emerald-500/25 p-5 flex items-center gap-3">
                <CheckCircle2 className="h-5 w-5 text-emerald-400 shrink-0" />
                <div>
                  <div className="text-sm font-semibold text-emerald-200">
                    No Faults Triggered on Latest Packet
                  </div>
                  <div className="text-xs text-slate-400">
                    Total historical events stored on backend: {faults.length}
                  </div>
                </div>
              </div>
            )}

            {/* Recent Backend Recorded Faults Preview */}
            {faults.length > 0 && (
              <div className="pt-2 border-t border-slate-800/80 space-y-2">
                <div className="text-xs font-semibold uppercase tracking-wider text-slate-400">
                  Recent Backend Fault Feed (/api/faults)
                </div>
                <div className="space-y-2 max-h-60 overflow-y-auto pr-1">
                  {faults.slice(0, 8).map((f) => (
                    <div
                      key={f.id}
                      className="rounded-lg bg-slate-900/70 border border-slate-800 px-3 py-2 flex items-center justify-between gap-2 text-xs"
                    >
                      <div className="min-w-0">
                        <span className="font-mono font-bold text-white mr-2">{f.fault_type}</span>
                        <span className="text-slate-300 truncate">{f.message}</span>
                      </div>
                      <span
                        className={`shrink-0 px-2 py-0.5 rounded border text-[10px] font-mono font-bold ${severityBadgeClass(
                          f.severity
                        )}`}
                      >
                        {f.severity}
                      </span>
                    </div>
                  ))}
                </div>
              </div>
            )}
          </div>

          {/* Backend Configured Threshold Reference */}
          <div className="xl:col-span-5 glass-panel rounded-2xl p-5 space-y-4 self-start">
            <div className="flex items-center gap-2">
              <Sliders className="h-4 w-4 text-cyan-400" />
              <h2 className="text-base font-bold text-white">Backend Safety Thresholds</h2>
            </div>
            <p className="text-xs text-slate-400">
              Configured in <code className="font-mono text-slate-300">motorguard-backend/app/config.py</code>{' '}
              (evaluated server-side by <code className="font-mono text-slate-300">FaultEngine</code>).
            </p>

            <div className="space-y-2.5 text-xs font-mono">
              <div className="rounded-xl bg-slate-900/80 border border-slate-800 p-3.5 flex justify-between">
                <span className="text-slate-400">Temperature Warning / Critical</span>
                <span className="text-white">
                  {BACKEND_THRESHOLDS.temp_warning_c}°C /{' '}
                  <span className="text-red-300">{BACKEND_THRESHOLDS.temp_critical_c}°C</span>
                </span>
              </div>
              <div className="rounded-xl bg-slate-900/80 border border-slate-800 p-3.5 flex justify-between">
                <span className="text-slate-400">Vibration Warning / Critical</span>
                <span className="text-white">
                  {BACKEND_THRESHOLDS.vibration_warning_rms} /{' '}
                  <span className="text-red-300">{BACKEND_THRESHOLDS.vibration_critical_rms} RMS</span>
                </span>
              </div>
              <div className="rounded-xl bg-slate-900/80 border border-slate-800 p-3.5 flex justify-between">
                <span className="text-slate-400">Current Warning / Critical</span>
                <span className="text-white">
                  {BACKEND_THRESHOLDS.current_warning_a}A /{' '}
                  <span className="text-red-300">{BACKEND_THRESHOLDS.current_critical_a}A</span>
                </span>
              </div>
              <div className="rounded-xl bg-slate-900/80 border border-slate-800 p-3.5 flex justify-between">
                <span className="text-slate-400">ESP32 Local Fault / Relay Trip</span>
                <span className="text-red-300">motor_status != NORMAL or relay == OFF</span>
              </div>
            </div>
          </div>
        </div>
      </div>
    );
  }
);
