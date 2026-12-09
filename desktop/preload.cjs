'use strict';
const { contextBridge, ipcRenderer } = require('electron');

contextBridge.exposeInMainWorld('trackToFileDesktop', {
  pickDirectory: () => ipcRenderer.invoke('ttf:pick-directory'),
});

contextBridge.exposeInMainWorld('trackToFileLocal', {
  convert: (format, bitrate = 'auto') => ipcRenderer.invoke('ttf:convert-local', format, bitrate),
  convertCatalog: (format, url, catalogUrl, bitrate = 'auto', layout = 'content', reuse = false) => ipcRenderer.invoke('ttf:convert-catalog', format, url, catalogUrl, null, bitrate, layout, reuse),
  convertCatalogOnline: (format, url, catalogUrl, sources, bitrate = 'auto', layout = 'content', reuse = false) => ipcRenderer.invoke('ttf:convert-catalog', format, url, catalogUrl, sources, bitrate, layout, reuse),
});
