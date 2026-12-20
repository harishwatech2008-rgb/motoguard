import React from 'react';
import {
  Activity,
  AlertOctagon,
  CheckCircle2,
  Clock,
  Cpu,
  Gauge,
  Power,
  Thermometer,
  Usb,
  Waves,
  Wifi,
  Zap,
} from 'lucide-react';
import {
  Area,
  AreaChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts';
import { ConditionGauge } from '../components/ConditionGauge';
import { MetricCard } from '../components/MetricCard';
import { RelaySafetyBanner } from '../components/RelaySafetyBanner';
import {
  BACKEND_THRESHOLDS,
  type ChartPoint,
  type ConnectionStatusResponse,
  type PageId,
  type TelemetryRecord,
} from '../types/telemetry';
import {
  deriveConditionScore,
  deriveDashboardStatus,
  formatDateTime,
  severityBadgeClass,
  statusColors,
} from '../utils/format';

interface MainDashboardProps {
  telemetry: TelemetryRecord | null;
  history: ChartPoint[];
  connection: ConnectionStatusResponse | null;
  onNavigate: (page: PageId) => void;
}

export const MainDashboard: React.FC<MainDashboardProps> = React.memo(
  ({ telemetry, history, connection, onNavigate }) => {
    const status = deriveDashboardStatus(telemetry, connection);
    const colors = statusColors(status);
    const score = deriveConditionScore(telemetry, status);
    const activeFaults = telemetry?.fault_evaluation?.faults ?? [];
    const latestAlert =
      activeFaults.find((f) => f.severity === 'CRITICAL') ?? activeFaults[0] ?? null;

    const isSimulated =
      Boolean(connection?.simulation_running) ||
      telemetry?.communication_source === 'SIMULATION';

    const relayUpper = (telemetry?.relay_status ?? 'UNKNOWN').toUpperCase();
    const relayColor =
      relayUpper === 'ON'
        ? 'text-emerald-300 bg-emerald-500/15 border-emerald-500/40'
        : relayUpper === 'OFF'
        ? 'text-red-300 bg-red-500/15 border-red-500/40'
        : 'text-slate-300 bg-slate-800 border-slate-700';

    const activeMode = connection?.active_mode ?? 'DISCONNECTED';

    return (
      <div className="space-y-6">
        {/* Simulation warning banner if active */}
        {isSimulated && (
          <div className="rounded-xl border border-amber-500/40 bg-amber-500/10 px-4 py-3 flex flex-wrap items-center justify-between gap-3">
            <div className="text-xs text-amber-200">
              <span className="font-mono font-bold uppercase tracking-wider mr-2">
                {connection?.simulation_running
                  ? 'Simulation Stream Active'
                  : 'Last Reading Was Simulated (Stopped)'}
              </span>
              Synthetic telemetry from backend simulator (
              <span className="font-mono font-semibold">{telemetry?.device_id ?? 'MOTOR_SIM_001'}</span>
              ) is strictly separated from physical ESP32 hardware readings.
            </div>
            <button
              type="button"
              onClick={() => onNavigate('connection')}
              className="text-xs font-mono font-semibold px-3 py-1 rounded-lg bg-amber-500/20 border border-amber-400/40 text-amber-100 hover:bg-amber-500/30 cursor-pointer"
            >
              Manage Source
            </button>
          </div>
        )}

        {/* Top Summary Grid: Condition Score + Motor Overview + Latest Alert */}
        <div className="grid grid-cols-1 xl:grid-cols-12 gap-5">
          {/* Condition Score & Asset Status Card */}
          <div className="xl:col-span-4 glass-panel rounded-2xl p-6 flex flex-col items-center justify-between">
            <div className="w-full flex items-center justify-between mb-2">
              <div>
                <span className="text-[11px] font-mono uppercase tracking-widest text-cyan-400">
                  Monitored Asset
                </span>
                <h2 className="text-xl font-mono font-bold text-white">
                  {telemetry?.device_id ?? connection?.device_id ?? 'MOTOR_001'}
                </h2>
              </div>
              <span
                className={`inline-flex items-center gap-2 px-3 py-1 rounded-full border text-xs font-mono font-bold ${colors.badge}`}
              >
                <span className={`h-2 w-2 rounded-full ${colors.dot}`} />
                {status}
              </span>
            </div>

            <div className="my-2">
              <ConditionGauge score={score} status={status} />
            </div>

            <div className="w-full pt-3 border-t border-slate-800/80 flex items-center justify-between text-xs text-slate-400">
              <span>Backend Faults (Latest Frame)</span>
              <span className="font-mono font-bold text-white">{activeFaults.length}</span>
            </div>
          </div>

          {/* Hardware / Relay / Timestamp Telemetry Summary */}
          <div className="xl:col-span-8 grid grid-cols-1 md:grid-cols-2 gap-5">
            {/* ESP32 & Relay Status */}
            <div className="glass-panel rounded-2xl p-5 flex flex-col justify-between space-y-4">
              <div className="flex items-center justify-between">
                <span className="text-xs font-semibold uppercase tracking-wider text-slate-400">
                  Hardware & Relay Telemetry
                </span>
                <Cpu className="h-4 w-4 text-cyan-400" />
              </div>

              <div className="grid grid-cols-2 gap-3">
                <div className="rounded-xl bg-slate-900/80 border border-slate-800 p-3.5">
                  <div className="flex items-center gap-2 text-[11px] text-slate-400 mb-1.5">
                    {activeMode === 'WIFI' ? (
                      <Wifi className="h-3.5 w-3.5 text-sky-400" />
                    ) : (
                      <Usb className="h-3.5 w-3.5 text-cyan-400" />
                    )}
                    <span>ESP32 Link ({activeMode})</span>
                  </div>
                  <div className="text-sm font-mono font-bold text-white">
                    {connection?.simulation_running
                      ? 'SIMULATED'
                      : activeMode === 'USB_SERIAL'
                      ? `${connection?.usb_status ?? 'DISCONNECTED'}${
                          connection?.usb_port ? ` (${connection.usb_port})` : ''
                        }`
                      : activeMode === 'WIFI'
                      ? connection?.wifi_status ?? 'LISTENING'
                      : 'DISCONNECTED'}
                  </div>
                  <div className="text-[11px] font-mono text-slate-500 mt-1">
                    {connection?.is_device_online
                      ? `Online · Source: ${connection.communication_source}`
                      : activeMode === 'USB_SERIAL'
                      ? `${connection?.usb_baud_rate ?? 115200} baud`
                      : activeMode === 'WIFI'
                      ? `POST ${connection?.wifi_ingest_url ?? '/api/sensor-data'}`
                      : 'Configure on Device Connection'}
                  </div>
                </div>

                <div className="rounded-xl bg-slate-900/80 border border-slate-800 p-3.5">
                  <div className="flex items-center gap-2 text-[11px] text-slate-400 mb-1.5">
                    <Power className="h-3.5 w-3.5 text-sky-400" />
                    <span>Relay Status</span>
                  </div>
                  <span
                    className={`inline-flex px-2.5 py-0.5 rounded-md border text-xs font-mono font-bold ${relayColor}`}
                  >
                    {relayUpper}
                  </span>
                  <div className="text-[11px] text-slate-500 mt-1.5">
                    Local ESP32 autonomous control
                  </div>
                </div>
              </div>

              <div className="flex flex-wrap items-center justify-between gap-2 pt-2 border-t border-slate-800/80 text-xs">
                <div className="flex items-center gap-2 text-slate-400">
                  <Clock className="h-3.5 w-3.5 text-cyan-400" />
                  <span>Last Data Received:</span>
                </div>
                <span className="font-mono text-slate-200 tabular-nums">
                  {formatDateTime(connection?.last_data_received ?? telemetry?.received_at)}
                </span>
              </div>
            </div>

            {/* Latest Fault Alert Card */}
            <div className="glass-panel rounded-2xl p-5 flex flex-col justify-between space-y-4">
              <div className="flex items-center justify-between">
                <span className="text-xs font-semibold uppercase tracking-wider text-slate-400">
                  Latest Fault Alert
                </span>
                <AlertOctagon
                  className={`h-4 w-4 ${latestAlert ? 'text-red-400' : 'text-emerald-400'}`}
                />
              </div>

              {latestAlert ? (
                <div className="rounded-xl bg-slate-900/85 border border-slate-800 p-4 space-y-2">
                  <div className="flex items-center justify-between gap-2">
                    <span className="text-sm font-bold text-white">{latestAlert.fault_type}</span>
                    <span
                      className={`px-2 py-0.5 rounded border text-[10px] font-mono font-bold ${severityBadgeClass(
                        latestAlert.severity
                      )}`}
                    >
                      {latestAlert.severity}
                    </span>
                  </div>
                  <p className="text-xs text-slate-300 leading-relaxed">{latestAlert.message}</p>
                </div>
              ) : (
                <div className="rounded-xl bg-emerald-950/20 border border-emerald-500/25 p-4 flex items-center gap-3">
                  <CheckCircle2 className="h-5 w-5 text-emerald-400 shrink-0" />
                  <div>
                    <div className="text-sm font-semibold text-emerald-200">
                      No Active Fault Alerts
                    </div>
                    <div className="text-xs text-slate-400">
                      {connection?.is_device_online
                        ? 'Backend FaultEngine reports nominal motor parameters.'
                        : 'Awaiting live telemetry from ESP32 or Simulator.'}
                    </div>
                  </div>
                </div>
              )}

              <div className="flex items-center justify-between text-xs pt-2 border-t border-slate-800/80">
                <span className="font-mono text-slate-400">
                  Reported Status:{' '}
                  <strong className="text-slate-200">{telemetry?.motor_status ?? 'OFFLINE'}</strong>
                </span>
                <button
                  type="button"
                  onClick={() => onNavigate('faults')}
                  className="text-cyan-400 hover:text-cyan-300 font-semibold cursor-pointer"
                >
                  Inspect Backend Faults →
                </button>
              </div>
            </div>

            {/* Mini Live Condition Sparkline */}
            <div className="md:col-span-2 glass-panel rounded-2xl p-5">
              <div className="flex items-center justify-between mb-3">
                <div className="flex items-center gap-2">
                  <Activity className="h-4 w-4 text-cyan-400" />
                  <h3 className="text-xs font-semibold uppercase tracking-wider text-slate-300">
                    Indicative Condition Score Trend (Live WebSocket Stream)
                  </h3>
                </div>
                <button
                  type="button"
                  onClick={() => onNavigate('live')}
                  className="text-xs text-cyan-400 hover:text-cyan-300 font-semibold cursor-pointer"
                >
                  Open Live Charts →
                </button>
              </div>
              <div className="h-36 w-full">
                {history.length > 0 ? (
                  <ResponsiveContainer width="100%" height="100%" minWidth={0}>
                    <AreaChart data={history}>
                      <defs>
                        <linearGradient id="scoreGrad" x1="0" y1="0" x2="0" y2="1">
                          <stop offset="5%" stopColor="#22d3ee" stopOpacity={0.38} />
                          <stop offset="95%" stopColor="#22d3ee" stopOpacity={0.02} />
                        </linearGradient>
                      </defs>
                      <XAxis dataKey="timeLabel" hide />
                      <YAxis domain={[0, 100]} hide />
                      <Tooltip
                        contentStyle={{
                          backgroundColor: '#0f172a',
                          borderColor: 'rgba(56,189,248,0.35)',
                          borderRadius: '10px',
                          fontSize: '12px',
                        }}
                      />
                      <Area
                        type="monotone"
                        dataKey="condition_score"
                        name="Condition Score"
                        stroke="#22d3ee"
                        strokeWidth={2}
                        fill="url(#scoreGrad)"
                        isAnimationActive={false}
                      />
                    </AreaChart>
                  </ResponsiveContainer>
                ) : (
                  <div className="h-full flex items-center justify-center text-xs font-mono text-slate-500 border border-dashed border-slate-800 rounded-xl">
                    Connect ESP32 (USB Serial / Wi-Fi) or start Simulation Mode to stream live telemetry
                  </div>
                )}
              </div>
            </div>
          </div>
        </div>

        {/* Four Primary Sensor Metric Cards */}
        <div className="grid grid-cols-1 sm:grid-cols-2 xl:grid-cols-4 gap-5">
          <MetricCard
            title="Temperature"
            subtitle="Stator / Housing"
            value={telemetry?.temperature_c}
            unit="°C"
            decimals={1}
            icon={Thermometer}
            warnThreshold={BACKEND_THRESHOLDS.temp_warning_c}
            critThreshold={BACKEND_THRESHOLDS.temp_critical_c}
            nominalMax={110}
          />
          <MetricCard
            title="Vibration RMS"
            subtitle="Bearing / Frame"
            value={telemetry?.vibration_rms}
            unit="mm/s"
            decimals={2}
            icon={Waves}
            warnThreshold={BACKEND_THRESHOLDS.vibration_warning_rms}
            critThreshold={BACKEND_THRESHOLDS.vibration_critical_rms}
            nominalMax={12}
          />
          <MetricCard
            title="Motor Current"
            subtitle="Phase Load"
            value={telemetry?.current_a}
            unit="A"
            decimals={2}
            icon={Zap}
            warnThreshold={BACKEND_THRESHOLDS.current_warning_a}
            critThreshold={BACKEND_THRESHOLDS.current_critical_a}
            nominalMax={24}
          />
          <MetricCard
            title="Shaft Speed"
            subtitle="Optical / Hall Tach"
            value={telemetry ? telemetry.rpm : null}
            unit="RPM"
            decimals={0}
            icon={Gauge}
            warnThreshold={BACKEND_THRESHOLDS.rpm_warning_min}
            critThreshold={BACKEND_THRESHOLDS.rpm_critical_min}
            inverseThreshold
            nominalMax={1800}
          />
        </div>

        <RelaySafetyBanner />
      </div>
    );
  }
);
