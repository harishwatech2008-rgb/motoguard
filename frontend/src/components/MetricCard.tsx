import React from 'react';

interface MetricCardProps {
  title: string;
  value: number | null | undefined;
  unit: string;
  decimals?: number;
  icon: React.ComponentType<{ className?: string }>;
  warnThreshold?: number;
  critThreshold?: number;
  inverseThreshold?: boolean; // true for RPM where lower is worse
  nominalMax?: number;
  subtitle?: string;
}

export const MetricCard: React.FC<MetricCardProps> = React.memo(
  ({
    title,
    value,
    unit,
    decimals = 1,
    icon: Icon,
    warnThreshold,
    critThreshold,
    inverseThreshold = false,
    nominalMax = 100,
    subtitle,
  }) => {
    const isNull = value === null || value === undefined || Number.isNaN(value);

    let level: 'normal' | 'warning' | 'critical' | 'missing' = 'normal';
    if (isNull) {
      level = 'missing';
    } else if (inverseThreshold) {
      if (critThreshold !== undefined && value <= critThreshold) level = 'critical';
      else if (warnThreshold !== undefined && value <= warnThreshold) level = 'warning';
    } else {
      if (critThreshold !== undefined && value >= critThreshold) level = 'critical';
      else if (warnThreshold !== undefined && value >= warnThreshold) level = 'warning';
    }

    const accent = {
      normal: {
        border: 'border-cyan-500/20',
        bar: 'bg-gradient-to-r from-cyan-400 to-sky-500',
        pill: 'text-emerald-300 bg-emerald-500/10 border-emerald-500/30',
        label: 'NOMINAL',
      },
      warning: {
        border: 'border-amber-500/45',
        bar: 'bg-gradient-to-r from-amber-400 to-orange-500',
        pill: 'text-amber-300 bg-amber-500/15 border-amber-500/40',
        label: 'WARNING',
      },
      critical: {
        border: 'border-red-500/55 pulse-critical',
        bar: 'bg-gradient-to-r from-red-500 to-rose-500',
        pill: 'text-red-300 bg-red-500/15 border-red-500/45',
        label: 'CRITICAL',
      },
      missing: {
        border: 'border-slate-700/70',
        bar: 'bg-slate-700',
        pill: 'text-slate-400 bg-slate-800 border-slate-700',
        label: 'NULL / N/A',
      },
    }[level];

    const pct = isNull ? 0 : Math.max(4, Math.min(100, (value / nominalMax) * 100));

    return (
      <div className={`glass-panel glass-panel-hover rounded-2xl p-5 border ${accent.border}`}>
        <div className="flex items-start justify-between gap-3">
          <div className="flex items-center gap-2.5">
            <div className="h-9 w-9 rounded-xl bg-slate-900/90 border border-slate-700/70 flex items-center justify-center">
              <Icon className="h-4 w-4 text-cyan-400" />
            </div>
            <div>
              <h3 className="text-xs font-semibold uppercase tracking-wider text-slate-400">
                {title}
              </h3>
              {subtitle && <p className="text-[11px] text-slate-500">{subtitle}</p>}
            </div>
          </div>

          <span className={`px-2 py-0.5 rounded-md text-[10px] font-mono font-semibold border ${accent.pill}`}>
            {accent.label}
          </span>
        </div>

        <div className="mt-4 flex items-baseline gap-2">
          <span className="text-3xl font-mono font-bold text-white tabular-nums">
            {isNull ? 'NULL' : value.toFixed(decimals)}
          </span>
          <span className="text-sm font-mono text-slate-400">{isNull ? '(sensor unavailable)' : unit}</span>
        </div>

        {/* Visual utilization bar */}
        <div className="mt-4">
          <div className="h-1.5 w-full rounded-full bg-slate-800/90 overflow-hidden">
            <div
              className={`h-full rounded-full transition-all duration-300 ${accent.bar}`}
              style={{ width: `${pct}%` }}
            />
          </div>
          {warnThreshold !== undefined && critThreshold !== undefined && (
            <div className="mt-2 flex justify-between text-[11px] font-mono text-slate-500">
              <span>Warn: {warnThreshold} {unit}</span>
              <span>Crit: {critThreshold} {unit}</span>
            </div>
          )}
        </div>
      </div>
    );
  }
);
