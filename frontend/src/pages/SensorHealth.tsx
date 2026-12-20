import React from 'react';
import { Clock, Gauge, HeartPulse, Info, RefreshCw, Thermometer, Waves, Zap } from 'lucide-react';
import type { ConnectionStatusResponse, IndividualSensorDiagnostic } from '../types/telemetry';
import { formatDateTime, formatNumber, sensorHealthBadge } from '../utils/format';

interface SensorHealthProps {
  sensors: IndividualSensorDiagnostic[];
  connection: ConnectionStatusResponse | null;
  onRefresh: () => Promise<ConnectionStatusResponse>;
}

const SENSOR_ICONS: Record<string, React.ComponentType<{ className?: string }>> = {
  temperature: Thermometer,
  vibration: Waves,
  current: Zap,
  ir: Gauge,
};

export const SensorHealth: React.FC<SensorHealthProps> = React.memo(
  ({ sensors, connection, onRefresh }) => {
    return (
      <div className="space-y-6">
        <div className="rounded-xl border border-cyan-500/30 bg-cyan-950/20 px-4 py-3 flex flex-wrap items-center justify-between gap-3 text-xs text-slate-300">
          <div className="flex items-start gap-3">
            <Info className="h-4 w-4 text-cyan-400 shrink-0 mt-0.5" />
            <div>
              <span className="font-semibold text-cyan-300">
                ESP32-Reported Diagnostics & Freshness Tracking:{' '}
              </span>
              Individual sensor states combine ESP32 <code className="font-mono">sensor_health</code>{' '}
              diagnostics with backend signal freshness. If the ESP32 omits{' '}
              <code className="font-mono">sensor_health</code>, sensors display{' '}
              <strong>SENSOR STATUS UNKNOWN</strong>—never falsely marked connected.
            </div>
          </div>

          <button
            type="button"
            onClick={onRefresh}
            className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-slate-800 border border-slate-700 text-xs text-slate-200 hover:border-cyan-500/40 cursor-pointer"
          >
            <RefreshCw className="h-3.5 w-3.5" />
            <span>Refresh</span>
          </button>
        </div>

        <div className="glass-panel rounded-2xl p-5 flex flex-wrap items-center justify-between gap-3">
          <div className="flex items-center gap-2.5">
            <HeartPulse className="h-5 w-5 text-cyan-400" />
            <div>
              <h2 className="text-base font-bold text-white">Individual Sensor Health Cards</h2>
              <p className="text-xs text-slate-400">
                Device: <span className="font-mono text-slate-200">{connection?.device_id ?? 'MOTOR_001'}</span>{' '}
                · Link: <span className="font-mono text-cyan-300">{connection?.connection_state ?? 'NO_DEVICE_CONNECTED'}</span>
              </p>
            </div>
          </div>
          <div className="flex flex-wrap gap-2 text-[10px] font-mono">
            <span className="px-2 py-1 rounded border bg-emerald-500/15 text-emerald-300 border-emerald-500/40">
              CONNECTED
            </span>
            <span className="px-2 py-1 rounded border bg-red-500/15 text-red-300 border-red-500/45">
              DISCONNECTED
            </span>
            <span className="px-2 py-1 rounded border bg-red-500/20 text-orange-200 border-orange-500/50">
              FAULT
            </span>
            <span className="px-2 py-1 rounded border bg-amber-500/15 text-amber-300 border-amber-500/45">
              STALE DATA
            </span>
            <span className="px-2 py-1 rounded border bg-slate-700/45 text-slate-300 border-slate-600/55">
              UNKNOWN / UNAVAILABLE
            </span>
          </div>
        </div>

        <div className="grid grid-cols-1 md:grid-cols-2 gap-5">
          {sensors.map((s) => {
            const Icon = SENSOR_ICONS[s.sensor] ?? HeartPulse;
            const badge = sensorHealthBadge(s.status);
            const valFormatted =
              s.latest_value === null || s.latest_value === undefined
                ? 'N/A'
                : `${formatNumber(s.latest_value, s.sensor === 'ir' ? 0 : 2)} ${s.unit}`;

            return (
              <div
                key={s.sensor}
                className={`glass-panel rounded-2xl p-5 border space-y-4 ${badge.border}`}
              >
                <div className="flex items-start justify-between gap-3">
                  <div className="flex items-center gap-3">
                    <div className="h-10 w-10 rounded-xl bg-slate-900 border border-slate-700/70 flex items-center justify-center">
                      <Icon className="h-5 w-5 text-cyan-400" />
                    </div>
                    <div>
                      <h3 className="text-sm font-bold text-white">{s.name}</h3>
                      <p className="text-[11px] font-mono text-slate-400">
                        ESP32 Diagnostic: {s.reported_status}
                      </p>
                    </div>
                  </div>

                  <span
                    className={`inline-flex items-center gap-1.5 px-2.5 py-1 rounded-md border text-[10px] font-mono font-bold ${badge.badge}`}
                  >
                    <span className={`h-1.5 w-1.5 rounded-full ${badge.dot}`} />
                    {badge.label}
                  </span>
                </div>

                <div className="grid grid-cols-2 gap-3 text-xs">
                  <div className="rounded-xl bg-slate-900/80 border border-slate-800 p-3">
                    <div className="text-[10px] font-mono uppercase text-slate-400">
                      Latest Valid Reading
                    </div>
                    <div className="text-xl font-mono font-bold text-white mt-1 tabular-nums">
                      {valFormatted}
                    </div>
                  </div>

                  <div className="rounded-xl bg-slate-900/80 border border-slate-800 p-3">
                    <div className="text-[10px] font-mono uppercase text-slate-400">
                      Data Freshness
                    </div>
                    <div className="text-sm font-mono font-semibold text-slate-200 mt-1.5">
                      {s.seconds_since_measurement !== null && s.seconds_since_measurement !== undefined
                        ? `${s.seconds_since_measurement}s ago${s.is_stale ? ' (STALE)' : ''}`
                        : 'No reading yet'}
                    </div>
                  </div>
                </div>

                <div className="space-y-1.5 text-xs">
                  <div className="flex items-center justify-between text-slate-400 font-mono text-[11px]">
                    <span className="flex items-center gap-1.5">
                      <Clock className="h-3.5 w-3.5 text-cyan-400" />
                      Last Measurement:
                    </span>
                    <span className="text-slate-200">{formatDateTime(s.last_measurement_at)}</span>
                  </div>
                  <div className="rounded-lg bg-slate-950/70 border border-slate-800/80 px-3 py-2 text-[11px] text-slate-300">
                    {s.error_description ?? 'Nominal signal and ESP32 diagnostic health.'}
                  </div>
                </div>
              </div>
            );
          })}
        </div>
      </div>
    );
  }
);
