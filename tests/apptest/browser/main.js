// Test-only: a plain browser window (Chromium via Electron) for UI tests of the control panel.
const { app, BrowserWindow } = require('electron');
app.commandLine.appendSwitch('remote-debugging-port', process.env.CDP_PORT || '9223');
app.whenReady().then(() => {
  const w = new BrowserWindow({ width: +(process.env.W || 1440), height: +(process.env.H || 1000), show: true });
  w.loadURL(process.env.URL || 'https://usamv.tune-worx.com/');
});
