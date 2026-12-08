'use strict';
const { contextBridge, ipcRenderer } = require('electron');

contextBridge.exposeInMainWorld('trackToFileDesktop', {
  pickDirectory: () => ipcRenderer.invoke('ttf:pick-directory'),
});
