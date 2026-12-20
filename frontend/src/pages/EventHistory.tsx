import React, { useMemo, useState } from 'react';
import { Download, Filter, RefreshCw, Trash2 } from 'lucide-react';
import type { FaultEvent } from '../types/telemetry';
import { formatDateTime, formatNumber, severityBadgeClass } from '../utils/format';

interface EventHistoryProps {
  faults: FaultEvent[];
  onRefreshFaults: () => Promise<FaultEvent[]>;
  onClearFaults: () => Promise<number>;
}

export const EventHistory: React.FC<EventHistoryProps> = React.memo(
  ({ faults, onRefreshFaults, onClearFaults }) => {
    const [severityFilter, setSeverityFilter] = useState<string>('');
    const [sourceFilter, setSourceFilter] = useState<string>('');
    const [loading, setLoading] = useState(false);
    const [error, setError] = useState<string | null>(null);

    const filteredEvents = useMemo(() => {
      return faults.filter((f) => {
        if (severityFilter && f.severity !== severityFilter) return false;
        if (sourceFilter && f.communication_source !== sourceFilter) return false;
        return true;
      });
    }, [faults, severityFilter, sourceFilter]);

    async function handleRefresh() {
      setLoading(true);
      try {
        await onRefreshFaults();
        setError(null);
      } catch (err) {
        setError(err instanceof Error ? err.message : 'Failed to load backend fault history');
      } finally {
        setLoading(false);
      }
    }

    async function handleClear() {
      if (!window.confirm('Clear all fault events stored on the backend?')) return;
      setLoading(true);
      try {
        await onClearFaults();
        setError(null);
      } catch (err) {
        setError(err instanceof Error ? err.message : 'Failed to clear backend fault history');
      } finally {
        setLoading(false);
      }
    }

    function exportCsv() {
      const header = [
        'id',
        'timestamp',
        'device_id',
        'fault_type',
        'severity',
        'temperature_c',
        'vibration_rms',
        'current_a',
        'rpm',
        'relay_status',
        'communication_source',
        'message',
      ];
      const rows = filteredEvents.map((e) =>
        [
          e.id,
          e.timestamp,
          e.device_id,
          `"${e.fault_type}"`,
          e.severity,
          e.sensor_snapshot?.temperature_c ?? '',
          e.sensor_snapshot?.vibration_rms ?? '',
          e.sensor_snapshot?.current_a ?? '',
          e.sensor_snapshot?.rpm ?? '',
          e.sensor_snapshot?.relay_status ?? '',
          e.communication_source,
          `"${e.message.replace(/"/g, '""')}"`,
        ].join(',')
      );
      const blob = new Blob([[header.join(','), ...rows].join('\n')], {
        type: 'text/csv;charset=utf-8;',
      });
      const url = URL.createObjectURL(blob);
      const link = document.createElement('a');
      link.href = url;
      link.download = `motorguard-faults-${new Date().toISOString().slice(0, 10)}.csv`;
      link.click();
      URL.revokeObjectURL(url);
    }

    return (
      <div className="space-y-5">
        <div className="glass-panel rounded-2xl p-4 flex flex-wrap items-center justify-between gap-3">
          <div>
            <h2 className="text-base font-bold text-white">Backend Fault Event History</h2>
            <p className="text-xs text-slate-400">
              Live & historical fault events from <code className="font-mono">/api/faults</code> (
              {filteredEvents.length} shown)
            </p>
          </div>

          <div className="flex flex-wrap items-center gap-2.5">
            <div className="flex items-center gap-1.5 text-xs text-slate-400">
              <Filter className="h-3.5 w-3.5" />
              <select
                value={severityFilter}
                onChange={(e) => setSeverityFilter(e.target.value)}
                className="rounded-lg bg-slate-900 border border-slate-700 px-2.5 py-1.5 text-xs text-slate-200 focus:outline-none focus:border-cyan-400"
              >
                <option value="">All Severities</option>
                <option value="CRITICAL">CRITICAL</option>
                <option value="WARNING">WARNING</option>
              </select>

              <select
                value={sourceFilter}
                onChange={(e) => setSourceFilter(e.target.value)}
                className="rounded-lg bg-slate-900 border border-slate-700 px-2.5 py-1.5 text-xs text-slate-200 focus:outline-none focus:border-cyan-400"
              >
                <option value="">All Sources</option>
                <option value="USB_SERIAL">USB_SERIAL</option>
                <option value="WIFI">WIFI</option>
                <option value="SIMULATION">SIMULATION</option>
              </select>
            </div>

            <button
              type="button"
              onClick={handleRefresh}
              disabled={loading}
              className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-slate-800 border border-slate-700 text-xs text-slate-200 hover:border-cyan-500/40 cursor-pointer"
            >
              <RefreshCw className={`h-3.5 w-3.5 ${loading ? 'animate-spin' : ''}`} />
              <span>Refresh</span>
            </button>

            <button
              type="button"
              onClick={exportCsv}
              disabled={filteredEvents.length === 0}
              className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-cyan-500/15 border border-cyan-500/35 text-xs text-cyan-200 hover:bg-cyan-500/25 disabled:opacity-40 cursor-pointer"
            >
              <Download className="h-3.5 w-3.5" />
              <span>Export CSV</span>
            </button>

            <button
              type="button"
              onClick={handleClear}
              disabled={faults.length === 0 || loading}
              className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-red-500/15 border border-red-500/35 text-xs text-red-200 hover:bg-red-500/25 disabled:opacity-40 cursor-pointer"
            >
              <Trash2 className="h-3.5 w-3.5" />
              <span>Clear</span>
            </button>
          </div>
        </div>

        {error && (
          <div className="rounded-xl bg-red-500/15 border border-red-500/40 px-4 py-3 text-xs text-red-200">
            {error}
          </div>
        )}

        <div className="glass-panel rounded-2xl p-5 overflow-x-auto">
          <table className="w-full text-left text-xs">
            <thead>
              <tr className="border-b border-slate-800 text-slate-400 font-mono uppercase">
                <th className="py-2.5 pr-3">Timestamp</th>
                <th className="py-2.5 pr-3">Fault Type</th>
                <th className="py-2.5 pr-3">Severity</th>
                <th className="py-2.5 pr-3">Temp</th>
                <th className="py-2.5 pr-3">Vib</th>
                <th className="py-2.5 pr-3">Current</th>
                <th className="py-2.5 pr-3">RPM</th>
                <th className="py-2.5 pr-3">Relay</th>
                <th className="py-2.5 pr-3">Source</th>
                <th className="py-2.5">Details</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-800/70">
              {filteredEvents.length === 0 ? (
                <tr>
                  <td colSpan={10} className="py-12 text-center font-mono text-slate-500">
                    No fault events recorded on backend.
                  </td>
                </tr>
              ) : (
                filteredEvents.map((evt) => (
                  <tr key={evt.id} className="hover:bg-slate-800/35">
                    <td className="py-2.5 pr-3 font-mono text-slate-300 whitespace-nowrap">
                      {formatDateTime(evt.timestamp)}
                    </td>
                    <td className="py-2.5 pr-3 font-semibold text-white whitespace-nowrap">
                      {evt.fault_type}
                    </td>
                    <td className="py-2.5 pr-3">
                      <span
                        className={`px-2 py-0.5 rounded border text-[10px] font-mono font-bold ${severityBadgeClass(
                          evt.severity
                        )}`}
                      >
                        {evt.severity}
                      </span>
                    </td>
                    <td className="py-2.5 pr-3 font-mono text-slate-200">
                      {formatNumber(evt.sensor_snapshot?.temperature_c, 1, '°C')}
                    </td>
                    <td className="py-2.5 pr-3 font-mono text-slate-200">
                      {formatNumber(evt.sensor_snapshot?.vibration_rms, 2)}
                    </td>
                    <td className="py-2.5 pr-3 font-mono text-slate-200">
                      {formatNumber(evt.sensor_snapshot?.current_a, 2, 'A')}
                    </td>
                    <td className="py-2.5 pr-3 font-mono text-slate-200">
                      {formatNumber(evt.sensor_snapshot?.rpm, 0)}
                    </td>
                    <td className="py-2.5 pr-3 font-mono text-slate-300">
                      {evt.sensor_snapshot?.relay_status ?? 'UNKNOWN'}
                    </td>
                    <td className="py-2.5 pr-3 font-mono text-slate-400">
                      {evt.communication_source}
                    </td>
                    <td className="py-2.5 text-slate-300 max-w-xs">{evt.message}</td>
                  </tr>
                ))
              )}
            </tbody>
          </table>
        </div>
      </div>
    );
  }
);
