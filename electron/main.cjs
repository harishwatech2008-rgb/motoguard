const { app, BrowserWindow, Menu, Tray, dialog, ipcMain, nativeImage, shell } = require('electron');
const { spawn, execSync } = require('child_process');
const fs = require('fs');
const http = require('http');
const path = require('path');

const BACKEND_PORT = 8000;
const HEALTH_URL = `http://127.0.0.1:${BACKEND_PORT}/api/health`;

let mainWindow = null;
let tray = null;
let backendProcess = null;
let backendManagedByUs = false;
let isQuitting = false;

// Ensure single desktop application instance
const gotLock = app.requestSingleInstanceLock();
if (!gotLock) {
  app.quit();
} else {
  app.on('second-instance', () => {
    if (mainWindow) {
      if (mainWindow.isMinimized()) mainWindow.restore();
      mainWindow.show();
      mainWindow.focus();
    }
  });
}

function checkBackendHealth() {
  return new Promise((resolve) => {
    const req = http.get(HEALTH_URL, { timeout: 1500 }, (res) => {
      let body = '';
      res.on('data', (chunk) => {
        body += chunk;
      });
      res.on('end', () => {
        try {
          const parsed = JSON.parse(body);
          resolve(res.statusCode === 200 && parsed.service === 'MOTORGUARD');
        } catch {
          resolve(false);
        }
      });
    });
    req.on('error', () => resolve(false));
    req.on('timeout', () => {
      req.destroy();
      resolve(false);
    });
  });
}

async function waitForBackend(timeoutMs = 25000) {
  const start = Date.now();
  while (Date.now() - start < timeoutMs) {
    if (await checkBackendHealth()) return true;
    await new Promise((r) => setTimeout(r, 350));
  }
  return false;
}

function resolveBackendLaunchConfig() {
  const userDataDir = app.getPath('userData');
  fs.mkdirSync(userDataDir, { recursive: true });

  const env = {
    ...process.env,
    BACKEND_HOST: '0.0.0.0',
    BACKEND_PORT: String(BACKEND_PORT),
    DATABASE_PATH: path.join(userDataDir, 'motorguard.db'),
    PYTHONUNBUFFERED: '1',
  };

  if (app.isPackaged) {
    const exePath = path.join(process.resourcesPath, 'backend', 'motorguard-backend.exe');
    if (fs.existsSync(exePath)) {
      return {
        command: exePath,
        args: [],
        cwd: path.dirname(exePath),
        env,
      };
    }
  }

  const projectRoot = path.resolve(__dirname, '..');
  const devExe = path.join(projectRoot, 'backend', 'dist', 'motorguard-backend', 'motorguard-backend.exe');
  const venvPython = path.join(projectRoot, 'backend', '.venv', 'Scripts', 'python.exe');

  if (fs.existsSync(venvPython)) {
    return {
      command: venvPython,
      args: ['-m', 'uvicorn', 'app.main:app', '--host', '0.0.0.0', '--port', String(BACKEND_PORT)],
      cwd: path.join(projectRoot, 'backend'),
      env,
    };
  }

  if (fs.existsSync(devExe)) {
    return {
      command: devExe,
      args: [],
      cwd: path.dirname(devExe),
      env,
    };
  }

  throw new Error('Could not locate MOTORGUARD backend Python environment or executable.');
}

async function ensureBackendRunning() {
  // If a compatible MOTORGUARD backend is already running on port 8000, attach cleanly
  if (await checkBackendHealth()) {
    backendManagedByUs = false;
    return true;
  }

  const launch = resolveBackendLaunchConfig();
  backendManagedByUs = true;

  backendProcess = spawn(launch.command, launch.args, {
    cwd: launch.cwd,
    env: launch.env,
    windowsHide: true,
    stdio: ['ignore', 'pipe', 'pipe'],
  });

  backendProcess.stdout?.on('data', (d) => {
    if (!app.isPackaged) process.stdout.write(`[backend] ${d}`);
  });
  backendProcess.stderr?.on('data', (d) => {
    if (!app.isPackaged) process.stderr.write(`[backend] ${d}`);
  });

  backendProcess.on('exit', (code) => {
    backendProcess = null;
    if (!isQuitting && code !== 0) {
      console.error(`MOTORGUARD backend exited unexpectedly with code ${code}`);
    }
  });

  return waitForBackend(25000);
}

function stopBackendProcess() {
  if (!backendManagedByUs || !backendProcess || !backendProcess.pid) return;
  const pid = backendProcess.pid;
  backendProcess = null;
  try {
    if (process.platform === 'win32') {
      execSync(`taskkill /pid ${pid} /T /F`, { stdio: 'ignore' });
    } else {
      process.kill(pid, 'SIGTERM');
    }
  } catch {
    // Process already exited
  }
}

function buildSplashHtml() {
  return `data:text/html;charset=utf-8,${encodeURIComponent(`
    <!doctype html>
    <html>
      <head>
        <meta charset="utf-8" />
        <title>MOTORGUARD</title>
        <style>
          body {
            margin: 0; height: 100vh; display: flex; flex-direction: column;
            align-items: center; justify-content: center;
            background: #080c13; color: #e2e8f0;
            font-family: "Segoe UI", system-ui, sans-serif;
          }
          .logo {
            width: 56px; height: 56px; border-radius: 14px;
            background: linear-gradient(135deg, #22d3ee, #0284c7);
            display: flex; align-items: center; justify-content: center;
            font-weight: 800; font-size: 24px; color: #080c13;
            box-shadow: 0 0 32px rgba(34, 211, 238, 0.35);
            margin-bottom: 18px;
          }
          h1 { margin: 0; font-size: 22px; letter-spacing: 0.14em; }
          p { margin: 6px 0 22px; font-size: 12px; color: #38bdf8; }
          .bar { width: 220px; height: 4px; background: #1e293b; border-radius: 99px; overflow: hidden; }
          .fill {
            width: 45%; height: 100%; background: #22d3ee; border-radius: 99px;
            animation: slide 1.1s ease-in-out infinite alternate;
          }
          @keyframes slide { from { transform: translateX(0); } to { transform: translateX(120%); } }
          .sub { margin-top: 14px; font-size: 11px; color: #94a3b8; font-family: Consolas, monospace; }
        </style>
      </head>
      <body>
        <div class="logo">M</div>
        <h1>MOTORGUARD</h1>
        <p>Predict Today. Prevent Tomorrow.</p>
        <div class="bar"><div class="fill"></div></div>
        <div class="sub">Starting local FastAPI telemetry engine...</div>
      </body>
    </html>
  `)}`;
}

function createMenu() {
  const template = [
    {
      label: 'File',
      submenu: [
        {
          label: 'Reload Dashboard',
          accelerator: 'Ctrl+R',
          click: () => mainWindow?.reload(),
        },
        { type: 'separator' },
        {
          label: 'Exit MOTORGUARD',
          accelerator: 'Alt+F4',
          click: () => {
            isQuitting = true;
            app.quit();
          },
        },
      ],
    },
    {
      label: 'View',
      submenu: [
        { role: 'resetZoom' },
        { role: 'zoomIn' },
        { role: 'zoomOut' },
        { type: 'separator' },
        { role: 'togglefullscreen' },
        { role: 'toggleDevTools' },
      ],
    },
    {
      label: 'Help',
      submenu: [
        {
          label: 'About MOTORGUARD',
          click: () => {
            dialog.showMessageBox(mainWindow, {
              type: 'info',
              title: 'About MOTORGUARD',
              message: `MOTORGUARD Desktop v${app.getVersion()}`,
              detail:
                'Predict Today. Prevent Tomorrow.\n\nIndustrial motor monitoring desktop application powered by Electron, React, FastAPI, PySerial, and SQLite.',
            });
          },
        },
      ],
    },
  ];
  Menu.setApplicationMenu(Menu.buildFromTemplate(template));
}

function createTray(iconPath) {
  try {
    const img = nativeImage.createFromPath(iconPath);
    tray = new Tray(img.isEmpty() ? nativeImage.createEmpty() : img);
    tray.setToolTip('MOTORGUARD — Industrial Motor Monitor');
    tray.setContextMenu(
      Menu.buildFromTemplate([
        {
          label: 'Open MOTORGUARD',
          click: () => {
            if (mainWindow) {
              mainWindow.show();
              mainWindow.focus();
            }
          },
        },
        { type: 'separator' },
        {
          label: 'Quit',
          click: () => {
            isQuitting = true;
            app.quit();
          },
        },
      ])
    );
    tray.on('double-click', () => {
      mainWindow?.show();
      mainWindow?.focus();
    });
  } catch {
    // Tray optional
  }
}

async function createWindow() {
  const iconPath = path.join(__dirname, 'icon.png');

  mainWindow = new BrowserWindow({
    width: 1440,
    height: 900,
    minWidth: 1024,
    minHeight: 680,
    title: 'MOTORGUARD — Predict Today. Prevent Tomorrow.',
    backgroundColor: '#080c13',
    icon: fs.existsSync(iconPath) ? iconPath : undefined,
    autoHideMenuBar: false,
    show: true,
    webPreferences: {
      preload: path.join(__dirname, 'preload.cjs'),
      contextIsolation: true,
      nodeIntegration: false,
      sandbox: true,
    },
  });

  createMenu();
  createTray(iconPath);

  // Open external links in default OS browser rather than spawning rogue Electron windows
  mainWindow.webContents.setWindowOpenHandler(({ url }) => {
    shell.openExternal(url);
    return { action: 'deny' };
  });

  await mainWindow.loadURL(buildSplashHtml());

  let backendOk = false;
  try {
    backendOk = await ensureBackendRunning();
  } catch (err) {
    dialog.showErrorBox(
      'MOTORGUARD Startup Error',
      `Failed to launch local Python telemetry backend:\n${err.message}`
    );
    isQuitting = true;
    app.quit();
    return;
  }

  if (!backendOk) {
    dialog.showErrorBox(
      'MOTORGUARD Backend Timeout',
      `FastAPI backend did not respond on port ${BACKEND_PORT} within 25 seconds.`
    );
    isQuitting = true;
    app.quit();
    return;
  }

  const devUrl = process.env.MOTORGUARD_DEV_URL;
  if (devUrl) {
    await mainWindow.loadURL(devUrl);
  } else {
    const distHtml = path.join(__dirname, '..', 'frontend', 'dist', 'index.html');
    await mainWindow.loadFile(distHtml);
  }

  mainWindow.on('closed', () => {
    mainWindow = null;
  });
}

ipcMain.handle('motorguard:app-info', () => ({
  version: app.getVersion(),
  isPackaged: app.isPackaged,
  userDataPath: app.getPath('userData'),
  backendPort: BACKEND_PORT,
}));

app.whenReady().then(createWindow);

app.on('before-quit', () => {
  isQuitting = true;
  stopBackendProcess();
});

app.on('window-all-closed', () => {
  isQuitting = true;
  stopBackendProcess();
  if (process.platform !== 'darwin') {
    app.quit();
  }
});
