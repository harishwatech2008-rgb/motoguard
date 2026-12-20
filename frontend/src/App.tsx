import React, { useState } from 'react';
import { Sidebar } from './components/Sidebar';
import { TopStatusBar } from './components/TopStatusBar';
import { useTelemetrySocket } from './hooks/useTelemetrySocket';
import { DeviceConnection } from './pages/DeviceConnection';
import { EventHistory } from './pages/EventHistory';
import { FaultDetection } from './pages/FaultDetection';
import { LiveMonitoring } from './pages/LiveMonitoring';
import { MainDashboard } from './pages/MainDashboard';
import { MotorHealthAnalysis } from './pages/MotorHealthAnalysis';
import type { PageId } from './types/telemetry';

export const App: React.FC = () => {
  const [activePage, setActivePage] = useState<PageId>('dashboard');
  const {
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
  } = useTelemetrySocket();

  const activeFaultCount = telemetry?.fault_evaluation?.faults?.length ?? 0;

  return (
    <div className="min-h-screen flex flex-col lg:flex-row text-slate-100">
      <Sidebar
        activePage={activePage}
        onSelectPage={setActivePage}
        connection={connection}
        activeFaultCount={activeFaultCount}
      />

      <div className="flex-1 flex flex-col min-w-0">
        <TopStatusBar
          telemetry={telemetry}
          connection={connection}
          wsConnected={wsConnected}
          onToggleSimulation={toggleSimulation}
          onNavigateConnection={() => setActivePage('connection')}
        />

        <main className="flex-1 p-4 sm:p-6 max-w-[1600px] w-full mx-auto space-y-5">
          {backendError && (
            <div className="rounded-xl bg-red-500/15 border border-red-500/45 px-4 py-3 text-xs text-red-200">
              <strong>Backend Connection Notice:</strong> {backendError}. Ensure{' '}
              <code className="font-mono">motorguard-backend</code> is running at{' '}
              <code className="font-mono">http://localhost:8000</code>.
            </div>
          )}

          {isLoading && !connection ? (
            <div className="glass-panel rounded-2xl p-12 text-center font-mono text-sm text-cyan-300">
              Connecting to MOTORGUARD backend (http://localhost:8000)...
            </div>
          ) : (
            <>
              {activePage === 'dashboard' && (
                <MainDashboard
                  telemetry={telemetry}
                  history={history}
                  connection={connection}
                  onNavigate={setActivePage}
                />
              )}

              {activePage === 'live' && (
                <LiveMonitoring
                  history={history}
                  telemetry={telemetry}
                  connection={connection}
                  paused={pausedChart}
                  onTogglePause={() => setPausedChart((p) => !p)}
                  onClearBuffer={clearChartBuffer}
                />
              )}

              {activePage === 'faults' && (
                <FaultDetection
                  telemetry={telemetry}
                  connection={connection}
                  faults={faults}
                  onRefreshFaults={refreshFaults}
                />
              )}

              {activePage === 'analysis' && (
                <MotorHealthAnalysis
                  telemetry={telemetry}
                  connection={connection}
                  rawHistory={rawHistory}
                  faults={faults}
                />
              )}

              {activePage === 'history' && (
                <EventHistory
                  faults={faults}
                  onRefreshFaults={refreshFaults}
                  onClearFaults={clearFaults}
                />
              )}

              {activePage === 'connection' && (
                <DeviceConnection
                  connection={connection}
                  simulation={simulation}
                  onRefreshConnection={refreshConnectionStatus}
                  onSelectMode={selectMode}
                  onConnectUsb={connectUsb}
                  onDisconnectUsb={disconnectUsb}
                  onStartSimulation={startSimulation}
                  onStopSimulation={stopSimulation}
                />
              )}
            </>
          )}
        </main>
      </div>
    </div>
  );
};

export default App;
