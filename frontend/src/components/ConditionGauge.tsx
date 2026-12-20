import React from 'react';
import type { DashboardStatus } from '../types/telemetry';

interface ConditionGaugeProps {
  score: number;
  status: DashboardStatus;
  compact?: boolean;
}

export const ConditionGauge: React.FC<ConditionGaugeProps> = React.memo(
  ({ score, status, compact = false }) => {
    const clamped = Math.max(0, Math.min(100, score));
    const radius = compact ? 52 : 66;
    const stroke = compact ? 10 : 12;
    const circumference = 2 * Math.PI * radius;
    const dashOffset = circumference - (clamped / 100) * circumference;

    let strokeColor = '#10b981';
    if (status === 'OFFLINE') strokeColor = '#64748b';
    else if (status === 'CRITICAL' || clamped < 50) strokeColor = '#ef4444';
    else if (status === 'WARNING' || clamped < 78) strokeColor = '#f59e0b';

    const size = (radius + stroke) * 2;
    const center = size / 2;

    return (
      <div className="flex flex-col items-center justify-center">
        <div className="relative flex items-center justify-center" style={{ width: size, height: size }}>
          <svg width={size} height={size} className="-rotate-90">
            <circle
              cx={center}
              cy={center}
              r={radius}
              fill="transparent"
              stroke="rgba(148, 163, 184, 0.14)"
              strokeWidth={stroke}
            />
            <circle
              cx={center}
              cy={center}
              r={radius}
              fill="transparent"
              stroke={strokeColor}
              strokeWidth={stroke}
              strokeLinecap="round"
              strokeDasharray={circumference}
              strokeDashoffset={dashOffset}
              style={{
                transition: 'stroke-dashoffset 450ms ease, stroke 300ms ease',
                filter: `drop-shadow(0 0 8px ${strokeColor}55)`,
              }}
            />
          </svg>
          <div className="absolute inset-0 flex flex-col items-center justify-center text-center">
            <span className="text-3xl font-mono font-bold text-white tabular-nums">
              {status === 'OFFLINE' ? '--' : clamped}
            </span>
            <span className="text-[10px] font-mono uppercase tracking-widest text-slate-400">
              / 100 Index
            </span>
          </div>
        </div>
        <p className="mt-2 text-[11px] text-center text-slate-400 max-w-[220px]">
          Indicative threshold-based health score (not a validated ML failure probability)
        </p>
      </div>
    );
  }
);
