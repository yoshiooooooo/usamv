// Test-only: a full-screen "slide" with a wall-clock barcode, shown behind the panel.
const { app, BrowserWindow } = require('electron');
app.whenReady().then(() => {
  const w = new BrowserWindow({ x: 0, y: 0, width: 1920, height: 1080, frame: false, backgroundColor: '#ebebeb' });
  w.loadFile(__dirname + '/index.html');
});
