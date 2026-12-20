import React from 'react';
import { ShieldAlert } from 'lucide-react';

export const RelaySafetyBanner: React.FC = React.memo(() => (
  <div className="rounded-xl border border-sky-500/25 bg-sky-950/20 px-4 py-3 flex items-start gap-3 text-xs text-slate-300">
    <ShieldAlert className="h-4 w-4 text-sky-400 shrink-0 mt-0.5" />
    <div>
      <span className="font-semibold text-sky-300">Safety Architecture Notice: </span>
      MOTORGUARD is strictly a real-time monitoring and visualization interface. The ESP32
      independently executes local relay protection logic—USB disconnection or browser closure never
      disables hardware protection, and remote motor starting/emergency tripping is intentionally
      disabled.
    </div>
  </div>
));
