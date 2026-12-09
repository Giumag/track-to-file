'use strict';
const { contextBridge, ipcRenderer } = require('electron');

contextBridge.exposeInMainWorld('trackToFileDesktop', {
  pickDirectory: () => ipcRenderer.invoke('ttf:pick-directory'),
});

contextBridge.exposeInMainWorld('trackToFileLocal', {
  convert: format => ipcRenderer.invoke('ttf:convert-local', format),
  convertCatalog: (format, url, catalogUrl) => ipcRenderer.invoke('ttf:convert-catalog', format, url, catalogUrl),
  convertCatalogOnline: (format, url, catalogUrl, sources) => ipcRenderer.invoke('ttf:convert-catalog', format, url, catalogUrl, sources),
});
