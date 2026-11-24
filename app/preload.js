'use strict';
// Loaded into every page of the window, with the sandbox and context isolation on. The one thing it gives is the
// 「다시 시작」 button of the local pages (pages/stopped.html); the studio's pages, from http, get nothing.
const { contextBridge, ipcRenderer } = require('electron');

if (location.protocol === 'file:') {
  contextBridge.exposeInMainWorld('avatarShell', {
    restart: () => ipcRenderer.send('shell:restart'),
  });
}
