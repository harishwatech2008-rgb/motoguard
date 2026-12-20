import React from 'react';
import { Pause, Play, Trash2 } from 'lucide-react';
import {
  CartesianGrid,
  Line,
  LineChart,
  ReferenceLine,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts';
import {
  BACKEND_THRESHOLDS,
  type ChartPoint,
  type ConnectionStatusResponse,
  type TelemetryRecord,
} from '../types/telemetry';

interface LiveMonitoringProps {
  history: ChartPoint[];
  telemetry: TelemetryRecord | null;
  connection: ConnectionStatusResponse | null;
  paused: boolean;
  onTogglePause: () => void;
  onClearBuffer: () => void;
}

interface ChartPanelProps {
  title: string;
  unit: string;
  dataKey: keyof Pick<ChartPoint, 'temperature_c' | 'vibration_rms' | 'current_a' | 'rpm'>;
  color: string;
  data: ChartPoint[];
  warnLine?: number;
  critLine?: number;
  latestValue: number | null | undefined;
  decimals?: number;
}

const TelemetryChartPanel: React.FC<ChartPanelProps> = React.memo(
  ({
    title,
    unit,
    dataKey,
    color,
    data,
    warnLine,
    critLine,
    latestValue,
    decimals = 1,
  }) => {
    const displayVal =
      latestValue === null || latestValue === undefined ? 'NULL' : `${latestValue.toFixed(decimals)} ${unit}`;

    return (
      <div className="glass-panel rounded-2xl p-5 flex flex-col">
        <div className="flex items-center justify-between mb-4">
          <div>
            <h3 className="text-sm font-bold text-white">{title}</h3>
            <p className="text-[11px] font-mono text-slate-400">
              Null gaps preserved (no fabricated interpolation)
            </p>
          </div>
          <div className="text-right">
            <span className="text-lg font-mono font-bold tabular-nums" style={{ color }}>
              {displayVal}
            </span>
          </div>
        </div>

        <div className="h-64 w-full">
          {data.length > 0 ? (
            <ResponsiveContainer width="100%" height="100%" minWidth={0}>
              <LineChart data={data} margin={{ top: 8, right: 12, left: -12, bottom: 0 }}>
                <CartesianGrid strokeDasharray="3 3" stroke="rgba(148, 163, 184, 0.12)" />
                <XAxis
                  dataKey="timeLabel"
                  tick={{ fill: '#94a3b8', fontSize: 10 }}
                  minTickGap={24}
                />
                <YAxis tick={{ fill: '#94a3b8', fontSize: 11 }} width={52} />
                <Tooltip
                  contentStyle={{
                    backgroundColor: '#0b1220',
                    borderColor: 'rgba(56, 189, 248, 0.35)',
                    borderRadius: '10px',
                    fontSize: '12px',
                  }}
                />
                {warnLine !== undefined && (
                  <ReferenceLine
                    y={warnLine}
                    stroke="#f59e0b"
                    strokeDasharray="4 4"
                    label={{ value: 'WARN', fill: '#f59e0b', fontSize: 10, position: 'insideTopRight' }}
                  />
                )}
                {critLine !== undefined && (
                  <ReferenceLine
                    y={critLine}
                    stroke="#ef4444"
                    strokeDasharray="4 4"
                    label={{ value: 'CRIT', fill: '#ef4444', fontSize: 10, position: 'insideTopRight' }}
                  />
                )}
                <Line
                  type="monotone"
                  dataKey={dataKey}
                  stroke={color}
                  strokeWidth={2.2}
                  dot={false}
                  connectNulls={false}
                  isAnimationActive={false}
                />
              </LineChart>
            </ResponsiveContainer>
          ) : (
            <div className="h-full flex items-center justify-center rounded-xl border border-dashed border-slate-800 text-xs font-mono text-slate-500">
              Waiting for incoming WebSocket packets from /ws/live...
            </div>
          )}
        </div>
      </div>
    );
  }
);

export const LiveMonitoring: React.FC<LiveMonitoringProps> = React.memo(
  ({ history, telemetry, connection, paused, onTogglePause, onClearBuffer }) => {
    const sourceText = connection?.simulation_running
      ? 'SIMULATION'
      : telemetry?.communication_source ?? connection?.communication_source ?? 'NONE';

    return (
      <div className="space-y-5">
        <div className="glass-panel rounded-2xl p-4 flex flex-wrap items-center justify-between gap-3">
          <div>
            <h2 className="text-base font-bold text-white">Live Sensor Oscilloscope</h2>
            <p className="text-xs text-slate-400">
              Streaming {history.length} buffered points via /ws/live · Source:{' '}
              <span className="font-mono text-cyan-300">{sourceText}</span>
            </p>
          </div>
          <div className="flex items-center gap-2">
            <button
              type="button"
              onClick={onTogglePause}
              className={`inline-flex items-center gap-1.5 px-3.5 py-2 rounded-xl text-xs font-semibold border transition cursor-pointer ${
                paused
                  ? 'bg-emerald-500/20 text-emerald-200 border-emerald-500/40'
                  : 'bg-slate-800/80 text-slate-200 border-slate-700 hover:border-cyan-500/40'
              }`}
            >
              {paused ? <Play className="h-3.5 w-3.5" /> : <Pause className="h-3.5 w-3.5" />}
              <span>{paused ? 'Resume Charts' : 'Pause Charts'}</span>
            </button>
            <button
              type="button"
              onClick={onClearBuffer}
              className="inline-flex items-center gap-1.5 px-3.5 py-2 rounded-xl text-xs font-semibold bg-slate-800/80 text-slate-300 border border-slate-700 hover:border-red-500/40 hover:text-red-200 transition cursor-pointer"
            >
              <Trash2 className="h-3.5 w-3.5" />
              <span>Clear Buffer</span>
            </button>
          </div>
        </div>

        <div className="grid grid-cols-1 xl:grid-cols-2 gap-5">
          <TelemetryChartPanel
            title="Temperature (°C)"
            unit="°C"
            dataKey="temperature_c"
            color="#38bdf8"
            data={history}
            warnLine={BACKEND_THRESHOLDS.temp_warning_c}
            critLine={BACKEND_THRESHOLDS.temp_critical_c}
            latestValue={telemetry?.temperature_c}
            decimals={1}
          />
          <TelemetryChartPanel
            title="Vibration RMS (mm/s)"
            unit="mm/s"
            dataKey="vibration_rms"
            color="#22d3ee"
            data={history}
            warnLine={BACKEND_THRESHOLDS.vibration_warning_rms}
            critLine={BACKEND_THRESHOLDS.vibration_critical_rms}
            latestValue={telemetry?.vibration_rms}
            decimals={2}
          />
          <TelemetryChartPanel
            title="Current Draw (A)"
            unit="A"
            dataKey="current_a"
            color="#a78bfa"
            data={history}
            warnLine={BACKEND_THRESHOLDS.current_warning_a}
            critLine={BACKEND_THRESHOLDS.current_critical_a}
            latestValue={telemetry?.current_a}
            decimals={2}
          />
          <TelemetryChartPanel
            title="Motor Speed (RPM)"
            unit="RPM"
            dataKey="rpm"
            color="#34d399"
            data={history}
            warnLine={BACKEND_THRESHOLDS.rpm_warning_min}
            critLine={BACKEND_THRESHOLDS.rpm_critical_min}
            latestValue={telemetry ? telemetry.rpm : null}
            decimals={0}
          />
        </div>
      </div>
    );
  }
);
