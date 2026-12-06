// Bridge between the panel (sandboxed, no Node) and the main process. The device token
// never reaches the page: all server calls are made by the main process.
'use strict';
const { contextBridge, ipcRenderer } = require('electron');
const on = (ch) => (fn) => { const h = (e, v) => fn(v); ipcRenderer.on(ch, h); return () => ipcRenderer.removeListener(ch, h); };
contextBridge.exposeInMainWorld('usamv', {
  init: () => ipcRenderer.invoke('init'),
  refresh: () => ipcRenderer.invoke('refresh'),
  geometry: () => ipcRenderer.invoke('geometry'),
  interactive: (v) => ipcRenderer.send('interactive', !!v),
  focusable: (v) => ipcRenderer.send('focusable', !!v),
  createSession: (devices, audio) => ipcRenderer.invoke('session:create', devices, audio),
  whip: (url, sdp) => ipcRenderer.invoke('session:whip', url, sdp),
  heartbeat: (sid, stats) => ipcRenderer.invoke('session:heartbeat', sid, stats),
  stopSession: (sid, reason, kind) => ipcRenderer.invoke('session:stop', sid, reason, kind),
  sharing: (v) => ipcRenderer.send('sharing', !!v),
  log: (...a) => ipcRenderer.send('log', ...a),
  quit: () => ipcRenderer.send('quit'),
  onDevices: on('devices'), onServer: on('server'), onEnroll: on('enroll'), onPanel: on('panel'),
});
