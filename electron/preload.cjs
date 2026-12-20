const { contextBridge, ipcRenderer } = require('electron');

contextBridge.exposeInMainWorld('motorguardDesktop', {
  isDesktop: true,
  platform: process.platform,
  backendUrl: 'http://127.0.0.1:8000',
  getAppInfo: () => ipcRenderer.invoke('motorguard:app-info'),
});
