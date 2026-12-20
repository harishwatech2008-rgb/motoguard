import { useCallback, useEffect, useRef, useState } from 'react';
import { api, getWebSocketUrl } from '../services/api';
import type {
  ChartPoint,
  CommunicationMode,
  ConnectionStatusResponse,
  FaultEvent,
  SimulationStatusResponse,
  TelemetryRecord,
} from '../types/telemetry';
import {
  deriveConditionScore,
  deriveDashboardStatus,
  formatTimestamp,
} from '../utils/format';

const MAX_HISTORY_POINTS = 120;

interface WsMessage {
  type: 'init' | 'telemetry' | 'connection_status' | 'pong';
  connection?: ConnectionStatusResponse;
  latest_telemetry?: TelemetryRecord | null;
  data?: TelemetryRecord;
  faults?: FaultEvent[];
}

function toChartPoint(
  record: TelemetryRecord,
  connection: ConnectionStatusResponse | null
): ChartPoint {
  const status = deriveDashboardStatus(record, connection);
  const score = deriveConditionScore(record, status);
  return {
    timeLabel: formatTimestamp(record.timestamp),
    timestamp: record.timestamp,
    temperature_c: record.temperature_c,
    vibration_rms: record.vibration_rms,
    current_a: record.current_a,
    rpm: record.rpm,
    condition_score: score,
    communication_source: record.communication_source,
  };
}

export function useTelemetrySocket() {
  const [telemetry, setTelemetry] = useState<TelemetryRecord | null>(null);
  const [history, setHistory] = useState<ChartPoint[]>([]);
  const [rawHistory, setRawHistory] = useState<TelemetryRecord[]>([]);
  const [connection, setConnection] = useState<ConnectionStatusResponse | null>(null);
  const [faults, setFaults] = useState<FaultEvent[]>([]);
  const [simulation, setSimulation] = useState<SimulationStatusResponse>({
    running: false,
    device_id: 'MOTOR_SIM_001',
    interval_sec: 1.0,
    inject_faults: false,
    ticks: 0,
  });
  const [wsConnected, setWsConnected] = useState(false);
  const [isLoading, setIsLoading] = useState(true);
  const [backendError, setBackendError] = useState<string | null>(null);
  const [pausedChart, setPausedChart] = useState(false);

  const pausedRef = useRef(false);
  pausedRef.current = pausedChart;

  const connectionRef = useRef<ConnectionStatusResponse | null>(null);
  connectionRef.current = connection;

  const historyRef = useRef<ChartPoint[]>([]);
  const lastSourceGroupRef = useRef<'SIMULATION' | 'HARDWARE' | 'NONE'>('NONE');

  // Initial REST hydration from exact motorguard-backend routes
  useEffect(() => {
    let active = true;
    async function hydrate() {
      try {
        const [latestRes, histRes, connRes, faultsRes, simRes] = await Promise.all([
          api.getLatestTelemetry(),
          api.getTelemetryHistory(MAX_HISTORY_POINTS),
          api.getConnectionStatus(),
          api.getFaults(100),
          api.getSimulationStatus(),
        ]);
        if (!active) return;

        setConnection(connRes);
        connectionRef.current = connRes;
        setSimulation(simRes);
        setFaults(faultsRes.faults);
        setTelemetry(latestRes.telemetry);

        // Backend stores history newest-first (appendleft); reverse for chronological charts
        const chronological = [...histRes.history].reverse();
        setRawHistory(histRes.history);

        // Keep simulation chart series separated from real hardware telemetry
        const activeGroup: 'SIMULATION' | 'HARDWARE' = connRes.simulation_running
          ? 'SIMULATION'
          : 'HARDWARE';
        lastSourceGroupRef.current = activeGroup;

        const filtered = chronological.filter((item) =>
          activeGroup === 'SIMULATION'
            ? item.communication_source === 'SIMULATION'
            : item.communication_source !== 'SIMULATION'
        );
        const mapped = filtered.map((item) => toChartPoint(item, connRes));
        historyRef.current = mapped;
        setHistory(mapped);

        setBackendError(null);
      } catch (err) {
        if (!active) return;
        setBackendError(
          err instanceof Error ? err.message : 'Unable to reach MOTORGUARD FastAPI backend at http://localhost:8000'
        );
      } finally {
        if (active) setIsLoading(false);
      }
    }
    hydrate();
    return () => {
      active = false;
    };
  }, []);

  // WebSocket live connection to ws://localhost:8000/ws/live with automatic reconnect
  useEffect(() => {
    let closedByUnmount = false;
    let ws: WebSocket | null = null;
    let reconnectTimer: number | null = null;
    let pingTimer: number | null = null;
    let attempt = 0;

    function applyIncomingTelemetry(record: TelemetryRecord, conn: ConnectionStatusResponse | null) {
      setTelemetry(record);

      // Update live faults list if backend attached newly triggered faults
      const newFaults = record.fault_evaluation?.faults ?? [];
      if (newFaults.length > 0) {
        setFaults((prev) => {
          const existingIds = new Set(prev.map((f) => f.id));
          const fresh = newFaults.filter((f) => !existingIds.has(f.id));
          return fresh.length > 0 ? [...fresh, ...prev].slice(0, 200) : prev;
        });
      }

      setRawHistory((prev) => [record, ...prev].slice(0, 200));

      const incomingGroup: 'SIMULATION' | 'HARDWARE' =
        record.communication_source === 'SIMULATION' ? 'SIMULATION' : 'HARDWARE';

      if (lastSourceGroupRef.current !== incomingGroup) {
        historyRef.current = [];
        lastSourceGroupRef.current = incomingGroup;
      }

      if (!pausedRef.current) {
        const point = toChartPoint(record, conn);
        const next = [...historyRef.current, point].slice(-MAX_HISTORY_POINTS);
        historyRef.current = next;
        setHistory(next);
      }
    }

    function connect() {
      if (closedByUnmount) return;
      const url = getWebSocketUrl();
      const socket = new WebSocket(url);
      ws = socket;

      socket.onopen = () => {
        if (closedByUnmount) {
          socket.close();
          return;
        }
        attempt = 0;
        setWsConnected(true);
        setBackendError(null);
        pingTimer = window.setInterval(() => {
          if (socket.readyState === WebSocket.OPEN) {
            socket.send('ping');
          }
        }, 15000);
      };

      socket.onmessage = (event) => {
        try {
          const msg = JSON.parse(event.data) as WsMessage;
          if (msg.type === 'pong') return;

          if (msg.connection) {
            setConnection(msg.connection);
            connectionRef.current = msg.connection;
            setSimulation((prev) => ({
              ...prev,
              running: msg.connection!.simulation_running,
            }));
          }

          if (msg.type === 'init') {
            if (msg.latest_telemetry !== undefined) {
              setTelemetry(msg.latest_telemetry);
            }
            if (msg.faults) {
              setFaults(msg.faults);
            }
          } else if (msg.type === 'telemetry' && msg.data) {
            applyIncomingTelemetry(msg.data, msg.connection ?? connectionRef.current);
          }
        } catch {
          // Ignore malformed WS payloads safely
        }
      };

      socket.onclose = () => {
        setWsConnected(false);
        if (pingTimer !== null) {
          window.clearInterval(pingTimer);
          pingTimer = null;
        }
        if (!closedByUnmount) {
          const delay = Math.min(8000, 1000 * Math.pow(1.6, attempt));
          attempt += 1;
          reconnectTimer = window.setTimeout(connect, delay);
        }
      };

      socket.onerror = () => {
        if (socket.readyState === WebSocket.OPEN) {
          socket.close();
        }
      };
    }

    reconnectTimer = window.setTimeout(connect, 30);

    return () => {
      closedByUnmount = true;
      if (reconnectTimer !== null) window.clearTimeout(reconnectTimer);
      if (pingTimer !== null) window.clearInterval(pingTimer);
      if (ws && ws.readyState === WebSocket.OPEN) {
        ws.close();
      }
    };
  }, []);

  const refreshConnectionStatus = useCallback(async () => {
    const status = await api.getConnectionStatus();
    setConnection(status);
    connectionRef.current = status;
    return status;
  }, []);

  const selectMode = useCallback(
    async (mode: CommunicationMode, port?: string, baud_rate?: number) => {
      const status = await api.selectMode(mode, port, baud_rate);
      setConnection(status);
      connectionRef.current = status;
      return status;
    },
    []
  );

  const connectUsb = useCallback(
    async (port: string, baud_rate = 115200, auto_reconnect = true) => {
      const status = await api.connectUsb(port, baud_rate, auto_reconnect);
      setConnection(status);
      connectionRef.current = status;
      return status;
    },
    []
  );

  const disconnectUsb = useCallback(async () => {
    const status = await api.disconnectUsb();
    setConnection(status);
    connectionRef.current = status;
    return status;
  }, []);

  const startSimulation = useCallback(
    async (params?: { device_id?: string; interval_sec?: number; inject_faults?: boolean }) => {
      const simStatus = await api.startSimulation(params);
      setSimulation(simStatus);
      historyRef.current = [];
      setHistory([]);
      lastSourceGroupRef.current = 'SIMULATION';
      await refreshConnectionStatus();
      return simStatus;
    },
    [refreshConnectionStatus]
  );

  const stopSimulation = useCallback(async () => {
    const simStatus = await api.stopSimulation();
    setSimulation(simStatus);
    historyRef.current = [];
    setHistory([]);
    lastSourceGroupRef.current = 'HARDWARE';
    await refreshConnectionStatus();
    return simStatus;
  }, [refreshConnectionStatus]);

  const toggleSimulation = useCallback(
    async (enable: boolean) => {
      if (enable) {
        await startSimulation({
          device_id: simulation.device_id,
          interval_sec: simulation.interval_sec,
          inject_faults: simulation.inject_faults,
        });
      } else {
        await stopSimulation();
      }
    },
    [simulation.device_id, simulation.inject_faults, simulation.interval_sec, startSimulation, stopSimulation]
  );

  const refreshFaults = useCallback(async () => {
    const res = await api.getFaults(100);
    setFaults(res.faults);
    return res.faults;
  }, []);

  const clearFaults = useCallback(async () => {
    const res = await api.clearFaults();
    setFaults([]);
    return res.cleared;
  }, []);

  const clearChartBuffer = useCallback(() => {
    historyRef.current = [];
    setHistory([]);
  }, []);

  return {
    telemetry,
    history,
    rawHistory,
    connection,
    faults,
    simulation,
    wsConnected,
    isLoading,
    backendError,
    pausedChart,
    setPausedChart,
    clearChartBuffer,
    refreshConnectionStatus,
    selectMode,
    connectUsb,
    disconnectUsb,
    startSimulation,
    stopSimulation,
    toggleSimulation,
    refreshFaults,
    clearFaults,
  };
}
