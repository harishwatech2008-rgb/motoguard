import React from 'react';
import {
  Activity,
  AlertTriangle,
  Cpu,
  History,
  LayoutDashboard,
  ShieldCheck,
  TrendingUp,
  Usb,
} from 'lucide-react';
import type { CommunicationMode, ConnectionStatusResponse, PageId } from '../types/telemetry';

interface SidebarProps {
  activePage: PageId;
  onSelectPage: (page: PageId) => void;
  connection: ConnectionStatusResponse | null;
  activeFaultCount: number;
}

const NAV_ITEMS: { id: PageId; label: string; icon: React.ComponentType<{ className?: string }> }[] = [
  { id: 'dashboard', label: 'Main Dashboard', icon: LayoutDashboard },
  { id: 'live', label: 'Live Monitoring', icon: Activity },
  { id: 'faults', label: 'Fault Detection', icon: AlertTriangle },
  { id: 'analysis', label: 'Motor Health Analysis', icon: TrendingUp },
  { id: 'history', label: 'Event History', icon: History },
  { id: 'connection', label: 'Device Connection', icon: Usb },
];

function formatModeLabel(mode: CommunicationMode | undefined, simRunning: boolean): string {
  if (simRunning) return 'SIMULATION';
  switch (mode) {
    case 'USB_SERIAL':
      return 'USB SERIAL';
    case 'WIFI':
      return 'WI-FI HTTP';
    case 'DISCONNECTED':
    default:
      return 'DISCONNECTED';
  }
}

export const Sidebar: React.FC<SidebarProps> = React.memo(
  ({ activePage, onSelectPage, connection, activeFaultCount }) => {
    const simRunning = Boolean(connection?.simulation_running);
    const activeMode = connection?.active_mode;
    const isOnline = Boolean(connection?.is_device_online);

    return (
      <aside className="w-full lg:w-72 shrink-0 border-b lg:border-b-0 lg:border-r border-cyan-500/15 bg-[#0a0f18]/95 backdrop-blur-xl flex flex-col justify-between">
        <div>
          {/* Brand Header */}
          <div className="px-5 py-5 border-b border-slate-800/80">
            <div className="flex items-center gap-3">
              <div className="h-10 w-10 rounded-xl bg-gradient-to-br from-cyan-400 via-sky-500 to-blue-600 flex items-center justify-center shadow-lg shadow-cyan-500/25">
                <Cpu className="h-5 w-5 text-slate-950 stroke-[2.4]" />
              </div>
              <div>
                <div className="text-base font-extrabold tracking-wider text-white flex items-center gap-2">
                  MOTORGUARD
                  <span className="text-[10px] font-mono font-semibold px-1.5 py-0.5 rounded bg-cyan-500/15 text-cyan-300 border border-cyan-500/30">
                    v2.0
                  </span>
                </div>
                <p className="text-[11px] font-medium text-cyan-400/90 tracking-wide">
                  Predict Today. Prevent Tomorrow.
                </p>
              </div>
            </div>
          </div>

          {/* Navigation */}
          <nav className="p-3 grid grid-cols-2 sm:grid-cols-3 lg:grid-cols-1 gap-1.5" aria-label="Primary Navigation">
            {NAV_ITEMS.map((item) => {
              const Icon = item.icon;
              const isActive = activePage === item.id;
              return (
                <button
                  key={item.id}
                  type="button"
                  onClick={() => onSelectPage(item.id)}
                  className={`group flex items-center justify-between px-3.5 py-2.5 rounded-xl text-sm font-medium transition-all cursor-pointer ${
                    isActive
                      ? 'bg-gradient-to-r from-cyan-500/20 to-sky-500/10 text-cyan-200 border border-cyan-400/35 shadow-sm shadow-cyan-500/10'
                      : 'text-slate-400 hover:text-slate-100 hover:bg-slate-800/50 border border-transparent'
                  }`}
                >
                  <span className="flex items-center gap-3 truncate">
                    <Icon
                      className={`h-4 w-4 shrink-0 ${
                        isActive ? 'text-cyan-400' : 'text-slate-500 group-hover:text-cyan-300'
                      }`}
                    />
                    <span className="truncate">{item.label}</span>
                  </span>

                  {item.id === 'faults' && activeFaultCount > 0 && (
                    <span className="ml-2 px-1.5 py-0.5 text-[11px] font-mono font-bold rounded-full bg-red-500/20 text-red-300 border border-red-500/40">
                      {activeFaultCount}
                    </span>
                  )}

                  {item.id === 'connection' && (
                    <span
                      className={`h-2 w-2 rounded-full ${
                        isOnline ? 'bg-emerald-400 shadow-sm shadow-emerald-400/60' : 'bg-slate-600'
                      }`}
                    />
                  )}
                </button>
              );
            })}
          </nav>
        </div>

        {/* Bottom Hardware Architecture & Safety Card */}
        <div className="hidden lg:block p-4 space-y-3 border-t border-slate-800/80">
          <div className="rounded-xl bg-slate-900/70 border border-slate-800 p-3 space-y-2">
            <div className="flex items-center justify-between text-[11px] font-mono uppercase tracking-wider text-slate-400">
              <span>Active Mode</span>
              <span
                className={
                  simRunning
                    ? 'text-amber-300'
                    : activeMode === 'USB_SERIAL' || activeMode === 'WIFI'
                    ? 'text-emerald-300'
                    : 'text-slate-500'
                }
              >
                {formatModeLabel(activeMode, simRunning)}
              </span>
            </div>
            <div className="text-[11px] text-slate-400 leading-relaxed">
              ESP32 ({activeMode ?? 'DISCONNECTED'}) → FastAPI → WS /ws/live
            </div>
          </div>

          <div className="rounded-xl bg-emerald-950/25 border border-emerald-500/20 p-3 flex gap-2.5">
            <ShieldCheck className="h-4 w-4 text-emerald-400 shrink-0 mt-0.5" />
            <div className="text-[11px] text-slate-300 leading-relaxed">
              <span className="font-semibold text-emerald-300 block mb-0.5">
                Autonomous Relay Safety
              </span>
              ESP32 handles local relay protection independently. Dashboard is read-only monitoring.
            </div>
          </div>
        </div>
      </aside>
    );
  }
);
