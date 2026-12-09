'use strict';
const { contextBridge, ipcRenderer } = require('electron');

contextBridge.exposeInMainWorld('trackToFileDesktop', {
  pickDirectory: () => ipcRenderer.invoke('ttf:pick-directory'),
});

contextBridge.exposeInMainWorld('trackToFileLocal', {
  convert: format => ipcRenderer.invoke('ttf:convert-local', format),
});
