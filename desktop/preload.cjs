'use strict';
const { contextBridge, ipcRenderer } = require('electron');

contextBridge.exposeInMainWorld('trackToFileDesktop', {
  pickDirectory: () => ipcRenderer.invoke('ttf:pick-directory'),
  startDownload: config => ipcRenderer.invoke('ttf:start-download', config),
  downloadAction: route => ipcRenderer.invoke('ttf:download-action', route),
});

contextBridge.exposeInMainWorld('trackToFileLocal', {
  configureSpotify: (id, secret, token) => ipcRenderer.invoke('ttf:spotify-config', id, secret, token),
  exportJob: () => ipcRenderer.invoke('ttf:export-job'),
  cancelExport: () => ipcRenderer.invoke('ttf:cancel-export'),
  library: () => ipcRenderer.invoke('ttf:export-library'),
  openExportFolder: id => ipcRenderer.invoke('ttf:open-export-folder', id),
  retryCatalog: () => ipcRenderer.invoke('ttf:retry-catalog'),
  convert: (format, bitrate = 'auto') => ipcRenderer.invoke('ttf:convert-local', format, bitrate),
  convertCatalog: (format, url, catalogUrl, bitrate = 'auto', layout = 'content', reuse = false, refresh = false) => ipcRenderer.invoke('ttf:convert-catalog', format, url, catalogUrl, null, bitrate, layout, reuse, refresh),
  convertCatalogOnline: (format, url, catalogUrl, sources, bitrate = 'auto', layout = 'content', reuse = false, refresh = false) => ipcRenderer.invoke('ttf:convert-catalog', format, url, catalogUrl, sources, bitrate, layout, reuse, refresh),
});
