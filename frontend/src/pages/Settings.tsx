import React, { useEffect, useState } from 'react';
import { CheckCircle2, Copy, KeyRound, Save, Shield, Sliders } from 'lucide-react';
import { api } from '../services/api';
import type {
  ConnectionStatusResponse,
  DeviceConfigResponse,
  DeviceConfigUpdate,
} from '../types/telemetry';

interface SettingsProps {
  deviceConfig: DeviceConfigResponse | null;
  onSaveConfig: (update: DeviceConfigUpdate) => Promise<DeviceConfigResponse>;
  onRefresh: () => Promise<ConnectionStatusResponse>;
}

export const Settings: React.FC<SettingsProps> = React.memo(
  ({ deviceConfig, onSaveConfig, onRefresh }) => {
    const [form, setForm] = useState<DeviceConfigUpdate>({
      device_id: deviceConfig?.device_id ?? 'MOTOR_001',
      serial_baud_rate: deviceConfig?.serial_baud_rate ?? 115200,
      data_timeout_seconds: deviceConfig?.data_timeout_seconds ?? 5,
      wifi_auth_enabled: deviceConfig?.wifi_auth_enabled ?? true,
      temp_warning_c: deviceConfig?.temp_warning_c ?? 70,
      temp_critical_c: deviceConfig?.temp_critical_c ?? 85,
      vibration_warning_rms: deviceConfig?.vibration_warning_rms ?? 4.5,
      vibration_critical_rms: deviceConfig?.vibration_critical_rms ?? 7.5,
      current_warning_a: deviceConfig?.current_warning_a ?? 12,
      current_critical_a: deviceConfig?.current_critical_a ?? 18,
      rpm_nominal: deviceConfig?.rpm_nominal ?? 1500,
      rpm_warning_min: deviceConfig?.rpm_warning_min ?? 1250,
      rpm_critical_min: deviceConfig?.rpm_critical_min ?? 950,
      hysteresis_ratio: deviceConfig?.hysteresis_ratio ?? 0.05,
    });

    const [saving, setSaving] = useState(false);
    const [message, setMessage] = useState<string | null>(null);
    const [error, setError] = useState<string | null>(null);
    const [newToken, setNewToken] = useState<string | null>(null);

    useEffect(() => {
      if (!deviceConfig) return;
      setForm({
        device_id: deviceConfig.device_id,
        serial_baud_rate: deviceConfig.serial_baud_rate,
        data_timeout_seconds: deviceConfig.data_timeout_seconds,
        wifi_auth_enabled: deviceConfig.wifi_auth_enabled,
        temp_warning_c: deviceConfig.temp_warning_c,
        temp_critical_c: deviceConfig.temp_critical_c,
        vibration_warning_rms: deviceConfig.vibration_warning_rms,
        vibration_critical_rms: deviceConfig.vibration_critical_rms,
        current_warning_a: deviceConfig.current_warning_a,
        current_critical_a: deviceConfig.current_critical_a,
        rpm_nominal: deviceConfig.rpm_nominal,
        rpm_warning_min: deviceConfig.rpm_warning_min,
        rpm_critical_min: deviceConfig.rpm_critical_min,
        hysteresis_ratio: deviceConfig.hysteresis_ratio,
      });
    }, [deviceConfig]);

    async function handleSave(e: React.FormEvent) {
      e.preventDefault();
      setSaving(true);
      setMessage(null);
      setError(null);
      try {
        await onSaveConfig(form);
        await onRefresh();
        setMessage('Configuration saved and persisted in SQLite.');
      } catch (err) {
        setError(err instanceof Error ? err.message : 'Failed to save configuration');
      } finally {
        setSaving(false);
      }
    }

    async function handleRegenerateToken() {
      setSaving(true);
      setMessage(null);
      setError(null);
      try {
        const res = await api.regenerateToken();
        setNewToken(res.token);
        setMessage(res.message);
        await onRefresh();
      } catch (err) {
        setError(err instanceof Error ? err.message : 'Failed to regenerate Bearer token');
      } finally {
        setSaving(false);
      }
    }

    function updateNum(key: keyof DeviceConfigUpdate, val: string) {
      const parsed = Number(val);
      if (!Number.isFinite(parsed)) return;
      setForm((prev) => ({ ...prev, [key]: parsed }));
    }

    return (
      <div className="space-y-6">
        <div className="grid grid-cols-1 xl:grid-cols-12 gap-6">
          {/* Threshold & Hardware Config Form */}
          <form onSubmit={handleSave} className="xl:col-span-7 glass-panel rounded-2xl p-6 space-y-5">
            <div className="flex items-center gap-2.5">
              <Sliders className="h-5 w-5 text-cyan-400" />
              <div>
                <h2 className="text-base font-bold text-white">
                  Device, Timeout & Fault Threshold Settings
                </h2>
                <p className="text-xs text-slate-400">
                  Persisted in backend SQLite and applied immediately to FaultDetector
                </p>
              </div>
            </div>

            <div className="grid grid-cols-1 sm:grid-cols-3 gap-4 text-xs">
              <label className="space-y-1">
                <span className="text-slate-400 block">Expected Device ID</span>
                <input
                  type="text"
                  value={form.device_id ?? ''}
                  onChange={(e) => setForm((p) => ({ ...p, device_id: e.target.value }))}
                  className="w-full rounded-xl bg-slate-900 border border-slate-700 px-3 py-2 font-mono text-white"
                />
              </label>

              <label className="space-y-1">
                <span className="text-slate-400 block">Default Serial Baud</span>
                <input
                  type="number"
                  value={form.serial_baud_rate ?? 115200}
                  onChange={(e) => updateNum('serial_baud_rate', e.target.value)}
                  className="w-full rounded-xl bg-slate-900 border border-slate-700 px-3 py-2 font-mono text-white"
                />
              </label>

              <label className="space-y-1">
                <span className="text-slate-400 block">Data Stale Timeout (s)</span>
                <input
                  type="number"
                  step="0.5"
                  min="1"
                  value={form.data_timeout_seconds ?? 5}
                  onChange={(e) => updateNum('data_timeout_seconds', e.target.value)}
                  className="w-full rounded-xl bg-slate-900 border border-slate-700 px-3 py-2 font-mono text-white"
                />
              </label>
            </div>

            <div className="grid grid-cols-2 sm:grid-cols-4 gap-3.5 text-xs pt-2 border-t border-slate-800/80">
              <label className="space-y-1">
                <span className="text-slate-400 block">Temp Warn (°C)</span>
                <input
                  type="number"
                  step="0.5"
                  value={form.temp_warning_c ?? 70}
                  onChange={(e) => updateNum('temp_warning_c', e.target.value)}
                  className="w-full rounded-lg bg-slate-900 border border-slate-700 px-3 py-2 font-mono text-white"
                />
              </label>
              <label className="space-y-1">
                <span className="text-slate-400 block">Temp Crit (°C)</span>
                <input
                  type="number"
                  step="0.5"
                  value={form.temp_critical_c ?? 85}
                  onChange={(e) => updateNum('temp_critical_c', e.target.value)}
                  className="w-full rounded-lg bg-slate-900 border border-slate-700 px-3 py-2 font-mono text-white"
                />
              </label>
              <label className="space-y-1">
                <span className="text-slate-400 block">Vib Warn (mm/s)</span>
                <input
                  type="number"
                  step="0.1"
                  value={form.vibration_warning_rms ?? 4.5}
                  onChange={(e) => updateNum('vibration_warning_rms', e.target.value)}
                  className="w-full rounded-lg bg-slate-900 border border-slate-700 px-3 py-2 font-mono text-white"
                />
              </label>
              <label className="space-y-1">
                <span className="text-slate-400 block">Vib Crit (mm/s)</span>
                <input
                  type="number"
                  step="0.1"
                  value={form.vibration_critical_rms ?? 7.5}
                  onChange={(e) => updateNum('vibration_critical_rms', e.target.value)}
                  className="w-full rounded-lg bg-slate-900 border border-slate-700 px-3 py-2 font-mono text-white"
                />
              </label>

              <label className="space-y-1">
                <span className="text-slate-400 block">Current Warn (A)</span>
                <input
                  type="number"
                  step="0.5"
                  value={form.current_warning_a ?? 12}
                  onChange={(e) => updateNum('current_warning_a', e.target.value)}
                  className="w-full rounded-lg bg-slate-900 border border-slate-700 px-3 py-2 font-mono text-white"
                />
              </label>
              <label className="space-y-1">
                <span className="text-slate-400 block">Current Crit (A)</span>
                <input
                  type="number"
                  step="0.5"
                  value={form.current_critical_a ?? 18}
                  onChange={(e) => updateNum('current_critical_a', e.target.value)}
                  className="w-full rounded-lg bg-slate-900 border border-slate-700 px-3 py-2 font-mono text-white"
                />
              </label>
              <label className="space-y-1">
                <span className="text-slate-400 block">RPM Warn Min</span>
                <input
                  type="number"
                  step="10"
                  value={form.rpm_warning_min ?? 1250}
                  onChange={(e) => updateNum('rpm_warning_min', e.target.value)}
                  className="w-full rounded-lg bg-slate-900 border border-slate-700 px-3 py-2 font-mono text-white"
                />
              </label>
              <label className="space-y-1">
                <span className="text-slate-400 block">RPM Crit Min</span>
                <input
                  type="number"
                  step="10"
                  value={form.rpm_critical_min ?? 950}
                  onChange={(e) => updateNum('rpm_critical_min', e.target.value)}
                  className="w-full rounded-lg bg-slate-900 border border-slate-700 px-3 py-2 font-mono text-white"
                />
              </label>
            </div>

            <div className="grid grid-cols-2 gap-4 text-xs">
              <label className="space-y-1">
                <span className="text-slate-400 block">Hysteresis Ratio (0–0.25)</span>
                <input
                  type="number"
                  step="0.01"
                  min="0"
                  max="0.25"
                  value={form.hysteresis_ratio ?? 0.05}
                  onChange={(e) => updateNum('hysteresis_ratio', e.target.value)}
                  className="w-full rounded-lg bg-slate-900 border border-slate-700 px-3 py-2 font-mono text-white"
                />
              </label>

              <label className="flex items-center gap-2.5 text-xs text-slate-200 pt-5 cursor-pointer">
                <input
                  type="checkbox"
                  checked={Boolean(form.wifi_auth_enabled)}
                  onChange={(e) => setForm((p) => ({ ...p, wifi_auth_enabled: e.target.checked }))}
                  className="h-4 w-4 rounded accent-cyan-400"
                />
                <span>Enforce Wi-Fi Bearer Token Auth</span>
              </label>
            </div>

            {message && (
              <div className="rounded-xl bg-emerald-500/15 border border-emerald-500/35 px-3 py-2 text-xs text-emerald-200 flex items-center gap-2">
                <CheckCircle2 className="h-4 w-4 shrink-0" />
                <span>{message}</span>
              </div>
            )}
            {error && (
              <div className="rounded-xl bg-red-500/15 border border-red-500/35 px-3 py-2 text-xs text-red-200">
                {error}
              </div>
            )}

            <button
              type="submit"
              disabled={saving}
              className="w-full inline-flex items-center justify-center gap-2 px-4 py-2.5 rounded-xl bg-gradient-to-r from-cyan-500 to-sky-600 hover:from-cyan-400 hover:to-sky-500 text-slate-950 font-bold text-sm transition disabled:opacity-40 cursor-pointer"
            >
              <Save className="h-4 w-4" />
              <span>{saving ? 'Saving...' : 'Save Settings'}</span>
            </button>
          </form>

          {/* Wi-Fi Security & Credential Regeneration */}
          <div className="xl:col-span-5 glass-panel rounded-2xl p-6 space-y-4 self-start border border-sky-500/25">
            <div className="flex items-center gap-2.5">
              <Shield className="h-5 w-5 text-sky-400" />
              <div>
                <h2 className="text-base font-bold text-white">Wi-Fi Device Security</h2>
                <p className="text-xs text-slate-400">
                  Bearer token authentication & secret hygiene
                </p>
              </div>
            </div>

            <div className="rounded-xl bg-slate-900/80 border border-slate-800 p-4 space-y-2 text-xs font-mono">
              <div className="flex justify-between">
                <span className="text-slate-400">Active Token Preview</span>
                <span className="text-cyan-300">
                  {deviceConfig?.wifi_token_preview ?? '****'}
                </span>
              </div>
              <div className="flex justify-between">
                <span className="text-slate-400">Ingestion URL</span>
                <span className="text-slate-200 truncate max-w-[230px]">
                  {deviceConfig?.wifi_ingest_url ?? 'http://localhost:8000/api/sensor-data'}
                </span>
              </div>
            </div>

            <button
              type="button"
              disabled={saving}
              onClick={handleRegenerateToken}
              className="w-full inline-flex items-center justify-center gap-2 px-4 py-2.5 rounded-xl bg-amber-500/20 border border-amber-400/50 hover:bg-amber-500/30 text-amber-100 font-bold text-xs cursor-pointer"
            >
              <KeyRound className="h-4 w-4" />
              <span>Regenerate & Revoke Previous Bearer Token</span>
            </button>

            {newToken && (
              <div className="rounded-xl bg-emerald-950/30 border border-emerald-500/40 p-3.5 space-y-2 text-xs">
                <div className="font-semibold text-emerald-200">
                  One-Time Token Display (not stored in browser storage):
                </div>
                <div className="flex items-center justify-between gap-2 rounded-lg bg-slate-950 p-2 font-mono text-[11px] text-cyan-200">
                  <span className="truncate">{newToken}</span>
                  <button
                    type="button"
                    onClick={() => navigator.clipboard?.writeText(newToken)}
                    className="shrink-0 text-cyan-400 hover:text-cyan-300 cursor-pointer"
                    title="Copy token"
                  >
                    <Copy className="h-3.5 w-3.5" />
                  </button>
                </div>
              </div>
            )}

            <div className="rounded-xl bg-slate-900/70 border border-slate-800 p-3.5 text-[11px] text-slate-300 leading-relaxed space-y-1.5">
              <div className="font-semibold text-sky-300">Network Security Best Practices</div>
              <p>
                • Tokens are stored hashed (SHA-256) on the backend and never exposed in status
                APIs or frontend code.
              </p>
              <p>
                • Plain HTTP is unencrypted; restrict prototype testing to a trusted private LAN
                and never expose port 8000 via router port forwarding.
              </p>
              <p>
                • Never store Wi-Fi credentials in browser localStorage or frontend source files.
              </p>
            </div>
          </div>
        </div>
      </div>
    );
  }
);
