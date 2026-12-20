import type {
  CommunicationSource,
  ConnectionStatusResponse,
  DashboardStatus,
  FaultSeverity,
  TelemetryRecord,
} from '../types/telemetry';

export function formatTimestamp(iso?: string | null): string {
  if (!iso) return '—';
  try {
    const d = new Date(iso);
    if (Number.isNaN(d.getTime())) return iso;
    return d.toLocaleTimeString([], {
      hour12: false,
      hour: '2-digit',
      minute: '2-digit',
      second: '2-digit',
    });
  } catch {
    return iso;
  }
}

export function formatDateTime(iso?: string | null): string {
  if (!iso) return 'Never';
  try {
    const d = new Date(iso);
    if (Number.isNaN(d.getTime())) return iso;
    return d.toLocaleString([], {
      hour12: false,
      year: 'numeric',
      month: 'short',
      day: '2-digit',
      hour: '2-digit',
      minute: '2-digit',
      second: '2-digit',
    });
  } catch {
    return iso;
  }
}

export function formatNumber(val: number | null | undefined, decimals = 1, suffix = ''): string {
  if (val === null || val === undefined || Number.isNaN(val)) return 'N/A';
  return `${val.toFixed(decimals)}${suffix}`;
}

export function deriveDashboardStatus(
  telemetry: TelemetryRecord | null,
  connection: ConnectionStatusResponse | null
): DashboardStatus {
  if (!telemetry) return 'OFFLINE';

  const isSimData = telemetry.communication_source === 'SIMULATION';
  if (isSimData) {
    if (!connection?.simulation_running) return 'OFFLINE';
  } else {
    if (!connection?.is_device_online) return 'OFFLINE';
  }

  const sev = telemetry.fault_evaluation?.severity;
  if (sev === 'CRITICAL') return 'CRITICAL';
  if (sev === 'WARNING') return 'WARNING';

  const ms = telemetry.motor_status?.toUpperCase();
  if (ms === 'CRITICAL' || ms === 'FAULT') return 'CRITICAL';
  if (ms === 'WARNING') return 'WARNING';

  return 'HEALTHY';
}

export function deriveConditionScore(
  telemetry: TelemetryRecord | null,
  status: DashboardStatus
): number {
  if (!telemetry || status === 'OFFLINE') return 0;
  const faults = telemetry.fault_evaluation?.faults ?? [];
  let penalty = 0;
  for (const f of faults) {
    penalty += f.severity === 'CRITICAL' ? 28 : 14;
  }
  if (status === 'CRITICAL') penalty = Math.max(penalty, 55);
  else if (status === 'WARNING') penalty = Math.max(penalty, 22);
  return Math.max(0, Math.min(100, 100 - penalty));
}

export function statusColors(status: DashboardStatus) {
  switch (status) {
    case 'HEALTHY':
      return {
        badge: 'bg-emerald-500/15 text-emerald-300 border-emerald-500/40',
        dot: 'bg-emerald-400',
        text: 'text-emerald-400',
        ring: 'ring-emerald-500/30',
        glow: 'shadow-emerald-500/20',
      };
    case 'WARNING':
      return {
        badge: 'bg-amber-500/15 text-amber-300 border-amber-500/40',
        dot: 'bg-amber-400',
        text: 'text-amber-400',
        ring: 'ring-amber-500/30',
        glow: 'shadow-amber-500/20',
      };
    case 'CRITICAL':
      return {
        badge: 'bg-red-500/15 text-red-300 border-red-500/50 pulse-critical',
        dot: 'bg-red-400',
        text: 'text-red-400',
        ring: 'ring-red-500/40',
        glow: 'shadow-red-500/25',
      };
    case 'OFFLINE':
    default:
      return {
        badge: 'bg-slate-700/40 text-slate-300 border-slate-600/50',
        dot: 'bg-slate-400',
        text: 'text-slate-400',
        ring: 'ring-slate-600/30',
        glow: 'shadow-slate-900/20',
      };
  }
}

export function severityBadgeClass(severity: FaultSeverity | string): string {
  switch (severity) {
    case 'CRITICAL':
      return 'bg-red-500/15 text-red-300 border-red-500/45';
    case 'WARNING':
      return 'bg-amber-500/15 text-amber-300 border-amber-500/45';
    default:
      return 'bg-cyan-500/10 text-cyan-300 border-cyan-500/30';
  }
}

export function sourceLabel(source: CommunicationSource): string {
  switch (source) {
    case 'USB_SERIAL':
      return 'ESP32 USB SERIAL';
    case 'WIFI':
      return 'ESP32 WI-FI HTTP';
    case 'SIMULATION':
      return 'SIMULATION MODE';
    case 'NONE':
    default:
      return 'NO ACTIVE SOURCE';
  }
}
