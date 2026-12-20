import React, { useMemo } from 'react';
import { Activity, AlertCircle, ShieldCheck } from 'lucide-react';
import {
  Area,
  AreaChart,
  Bar,
  BarChart,
  CartesianGrid,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts';
import { ConditionGauge } from '../components/ConditionGauge';
import type {
  ConnectionStatusResponse,
  FaultEvent,
  TelemetryRecord,
} from '../types/telemetry';
import {
  deriveConditionScore,
  deriveDashboardStatus,
  formatDateTime,
  formatNumber,
  formatTimestamp,
  severityBadgeClass,
} from '../utils/format';

interface MotorHealthAnalysisProps {
  telemetry: TelemetryRecord | null;
  connection: ConnectionStatusResponse | null;
  rawHistory: TelemetryRecord[];
  faults: FaultEvent[];
}

export const MotorHealthAnalysis: React.FC<MotorHealthAnalysisProps> = React.memo(
  ({ telemetry, connection, rawHistory, faults }) => {
    const status = deriveDashboardStatus(telemetry, connection);
    const score = deriveConditionScore(telemetry, status);

    const historyData = useMemo(() => {
      return [...rawHistory].reverse().map((item) => {
        const s = item.fault_evaluation?.severity === 'CRITICAL'
          ? 'CRITICAL'
          : item.fault_evaluation?.severity === 'WARNING'
          ? 'WARNING'
          : 'HEALTHY';
        const ptScore = deriveConditionScore(item, s);
        return {
          timeLabel: formatTimestamp(item.timestamp),
          condition_score: ptScore,
          temperature_c: item.temperature_c,
          vibration_rms: item.vibration_rms,
          current_a: item.current_a,
          rpm: item.rpm,
        };
      });
    }, [rawHistory]);

    const faultFrequency = useMemo(() => {
      const counts = new Map<string, { fault_type: string; count: number }>();
      for (const f of faults) {
        const existing = counts.get(f.fault_type);
        if (existing) existing.count += 1;
        else counts.set(f.fault_type, { fault_type: f.fault_type, count: 1 });
      }
      return Array.from(counts.values()).sort((a, b) => b.count - a.count);
    }, [faults]);

    const abnormalReadings = useMemo(
      () => rawHistory.filter((r) => r.fault_evaluation?.fault_detected).slice(0, 12),
      [rawHistory]
    );

    return (
      <div className="space-y-6">
        {/* Explicit Disclaimer Header */}
        <div className="rounded-xl border border-sky-500/30 bg-sky-950/20 px-4 py-3 flex items-start gap-3 text-xs text-slate-300">
          <ShieldCheck className="h-4 w-4 text-sky-400 shrink-0 mt-0.5" />
          <div>
            <span className="font-semibold text-sky-300">
              Indicative Health Score Notice:{' '}
            </span>
            The 0–100 Motor Condition Score is an indicative visual index derived from backend{' '}
            <code className="font-mono">FaultEngine</code> evaluations and active fault severity. It
            is <strong>not</strong> a validated ML failure probability.
          </div>
        </div>

        {/* Top Analysis Row */}
        <div className="grid grid-cols-1 xl:grid-cols-12 gap-5">
          <div className="xl:col-span-4 glass-panel rounded-2xl p-6 flex flex-col items-center justify-center">
            <h2 className="text-sm font-bold uppercase tracking-wider text-slate-300 mb-3">
              Indicative Condition Index
            </h2>
            <ConditionGauge score={score} status={status} />
            <div className="mt-4 w-full grid grid-cols-2 gap-2 text-center">
              <div className="rounded-xl bg-slate-900/75 border border-slate-800 p-2.5">
                <div className="text-[10px] font-mono text-slate-400 uppercase">History Pts</div>
                <div className="text-base font-mono font-bold text-white">
                  {historyData.length}
                </div>
              </div>
              <div className="rounded-xl bg-slate-900/75 border border-slate-800 p-2.5">
                <div className="text-[10px] font-mono text-slate-400 uppercase">Fault Types</div>
                <div className="text-base font-mono font-bold text-white">
                  {faultFrequency.length}
                </div>
              </div>
            </div>
          </div>

          {/* Condition History Chart */}
          <div className="xl:col-span-8 glass-panel rounded-2xl p-5 flex flex-col">
            <div className="flex items-center justify-between mb-4">
              <div>
                <h3 className="text-sm font-bold text-white flex items-center gap-2">
                  <Activity className="h-4 w-4 text-cyan-400" />
                  <span>Condition Score Trend (/api/telemetry/history)</span>
                </h3>
                <p className="text-xs text-slate-400">
                  Derived from backend telemetry history & live WebSocket stream
                </p>
              </div>
            </div>

            <div className="h-64 w-full">
              {historyData.length > 0 ? (
                <ResponsiveContainer width="100%" height="100%" minWidth={0}>
                  <AreaChart data={historyData} margin={{ top: 8, right: 12, left: -12, bottom: 0 }}>
                    <defs>
                      <linearGradient id="condHistGrad" x1="0" y1="0" x2="0" y2="1">
                        <stop offset="5%" stopColor="#38bdf8" stopOpacity={0.35} />
                        <stop offset="95%" stopColor="#38bdf8" stopOpacity={0.02} />
                      </linearGradient>
                    </defs>
                    <CartesianGrid strokeDasharray="3 3" stroke="rgba(148,163,184,0.12)" />
                    <XAxis dataKey="timeLabel" tick={{ fill: '#94a3b8', fontSize: 10 }} minTickGap={24} />
                    <YAxis domain={[0, 100]} tick={{ fill: '#94a3b8', fontSize: 11 }} />
                    <Tooltip
                      contentStyle={{
                        backgroundColor: '#0b1220',
                        borderColor: 'rgba(56,189,248,0.35)',
                        borderRadius: '10px',
                        fontSize: '12px',
                      }}
                    />
                    <Area
                      type="monotone"
                      dataKey="condition_score"
                      name="Indicative Score"
                      stroke="#38bdf8"
                      strokeWidth={2}
                      fill="url(#condHistGrad)"
                      isAnimationActive={false}
                    />
                  </AreaChart>
                </ResponsiveContainer>
              ) : (
                <div className="h-full flex items-center justify-center rounded-xl border border-dashed border-slate-800 text-xs font-mono text-slate-500">
                  No backend telemetry history yet. Stream hardware or simulated data to populate.
                </div>
              )}
            </div>
          </div>
        </div>

        {/* Fault Frequency + Recent Abnormal Readings */}
        <div className="grid grid-cols-1 xl:grid-cols-12 gap-5">
          {/* Fault Frequency */}
          <div className="xl:col-span-5 glass-panel rounded-2xl p-5 flex flex-col">
            <h3 className="text-sm font-bold text-white mb-1">Fault Frequency Breakdown</h3>
            <p className="text-xs text-slate-400 mb-4">Aggregated from backend /api/faults</p>

            {faultFrequency.length > 0 ? (
              <div className="h-64 w-full">
                <ResponsiveContainer width="100%" height="100%" minWidth={0}>
                  <BarChart
                    data={faultFrequency}
                    layout="vertical"
                    margin={{ top: 4, right: 16, left: 10, bottom: 4 }}
                  >
                    <CartesianGrid strokeDasharray="3 3" stroke="rgba(148,163,184,0.12)" />
                    <XAxis type="number" allowDecimals={false} tick={{ fill: '#94a3b8', fontSize: 11 }} />
                    <YAxis
                      type="category"
                      dataKey="fault_type"
                      width={150}
                      tick={{ fill: '#cbd5e1', fontSize: 11 }}
                    />
                    <Tooltip
                      contentStyle={{
                        backgroundColor: '#0b1220',
                        borderColor: 'rgba(56,189,248,0.35)',
                        borderRadius: '10px',
                        fontSize: '12px',
                      }}
                    />
                    <Bar dataKey="count" name="Events" fill="#22d3ee" radius={[0, 6, 6, 0]} />
                  </BarChart>
                </ResponsiveContainer>
              </div>
            ) : (
              <div className="h-64 flex items-center justify-center rounded-xl border border-dashed border-slate-800 text-xs font-mono text-slate-500">
                No fault events recorded yet.
              </div>
            )}
          </div>

          {/* Recent Abnormal Readings */}
          <div className="xl:col-span-7 glass-panel rounded-2xl p-5 flex flex-col">
            <div className="flex items-center justify-between mb-4">
              <div>
                <h3 className="text-sm font-bold text-white flex items-center gap-2">
                  <AlertCircle className="h-4 w-4 text-amber-400" />
                  <span>Recent Abnormal Readings</span>
                </h3>
                <p className="text-xs text-slate-400">
                  Backend telemetry packets where FaultEngine detected WARNING or CRITICAL faults
                </p>
              </div>
            </div>

            <div className="overflow-x-auto">
              <table className="w-full text-left text-xs">
                <thead>
                  <tr className="border-b border-slate-800 text-slate-400 font-mono uppercase">
                    <th className="py-2 pr-3">Time</th>
                    <th className="py-2 pr-3">Source</th>
                    <th className="py-2 pr-3">Temp</th>
                    <th className="py-2 pr-3">Vib</th>
                    <th className="py-2 pr-3">Curr</th>
                    <th className="py-2 pr-3">RPM</th>
                    <th className="py-2 pr-3">Severity</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-800/70 font-mono">
                  {abnormalReadings.length > 0 ? (
                    abnormalReadings.map((item, idx) => (
                      <tr key={`${item.received_at}-${idx}`} className="hover:bg-slate-800/35">
                        <td className="py-2 pr-3 text-slate-300">
                          {formatDateTime(item.timestamp)}
                        </td>
                        <td className="py-2 pr-3 text-slate-400">{item.communication_source}</td>
                        <td className="py-2 pr-3 text-slate-200">
                          {formatNumber(item.temperature_c, 1, '°C')}
                        </td>
                        <td className="py-2 pr-3 text-slate-200">
                          {formatNumber(item.vibration_rms, 2)}
                        </td>
                        <td className="py-2 pr-3 text-slate-200">
                          {formatNumber(item.current_a, 2, 'A')}
                        </td>
                        <td className="py-2 pr-3 text-slate-200">
                          {formatNumber(item.rpm, 0)}
                        </td>
                        <td className="py-2 pr-3">
                          <span
                            className={`px-2 py-0.5 rounded border text-[10px] font-bold ${severityBadgeClass(
                              item.fault_evaluation.severity
                            )}`}
                          >
                            {item.fault_evaluation.severity}
                          </span>
                        </td>
                      </tr>
                    ))
                  ) : (
                    <tr>
                      <td colSpan={7} className="py-10 text-center text-slate-500">
                        No abnormal readings recorded in backend history.
                      </td>
                    </tr>
                  )}
                </tbody>
              </table>
            </div>
          </div>
        </div>
      </div>
    );
  }
);
