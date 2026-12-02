'use strict';
// Loaded into every page of the window, with the sandbox and context isolation on. It gives the buttons of the local pages
// (pages/stopped.html: 「다시 시작」, pages/login.html: 「구글로 로그인」 and 「다시 시도」); the studio's pages, from http, get nothing.
// (The shell checks which page a message comes from: see main.js.)
const { contextBridge, ipcRenderer } = require('electron');

if (location.protocol === 'file:') {
  contextBridge.exposeInMainWorld('avatarShell', {
    restart: () => ipcRenderer.send('shell:restart'),
    login: () => ipcRenderer.send('shell:login'),
    retry: () => ipcRenderer.send('shell:retry'),
  });
}
