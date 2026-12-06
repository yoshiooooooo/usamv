// USAMV · Partajează ecranul – main process.
//
// A small always-on-top panel on the right edge of the screen (the "Partajează ecranul"
// Claude Design interface). It shares the whole desktop to one or more USAMV TVs:
//   desktop (Windows capture, panel excluded) -> H.264 (hardware encoder when available) + Opus
//   -> ONE WebRTC/WHIP stream to https://usamv.tune-worx.com -> the server routes it to the TVs.
// All connections are outgoing (HTTPS 443 for signalling, UDP/TCP 8189 for media).
// Nothing listens on the network. Starting with Windows never starts sharing.
'use strict';
const { app, BrowserWindow, screen, ipcMain, session, desktopCapturer, safeStorage, Tray, Menu,
  nativeImage, net, powerSaveBlocker } = require('electron');
const fs = require('fs');
const os = require('os');
const path = require('path');
const crypto = require('crypto');
const { execFile } = require('child_process');

const VERSION = require('./package.json').version;
const EXIT_USER_QUIT = 10;            // the launcher does not restart the app after this
const CONF = (() => {
  try { return JSON.parse(fs.readFileSync(path.join(__dirname, 'config.json'), 'utf8')); } catch (e) { return {}; }
})();
const SERVER = (process.env.USAMV_SERVER || CONF.server || 'https://usamv.tune-worx.com').replace(/\/+$/, '');
const DATA = process.env.USAMV_SHARE_HOME || path.join(app.getPath('appData'), 'USAMV ScreenShare');
app.setPath('userData', path.join(DATA, 'chromium'));
fs.mkdirSync(path.join(DATA, 'logs'), { recursive: true });

// ------------------------------------------------------------------ log (bounded)
const LOG = path.join(DATA, 'logs', 'app.log');
function log(...a) {
  const line = new Date().toISOString() + ' ' + a.map((x) => (typeof x === 'string' ? x : JSON.stringify(x))).join(' ') + '\n';
  try {
    if (fs.existsSync(LOG) && fs.statSync(LOG).size > 1024 * 1024) fs.renameSync(LOG, LOG + '.1');
    fs.appendFileSync(LOG, line);
  } catch (e) { /* ignore */ }
}
process.on('uncaughtException', (e) => { log('uncaught', String(e && e.stack || e)); });

// ------------------------------------------------------------------ Chromium switches
// Hardware video encoding/decoding through the GPU (Media Foundation on Windows) and the
// Windows Graphics Capture / DXGI screen capturers. Background throttling would slow the
// encoder while the panel is hidden behind a presentation, so it is disabled.
app.commandLine.appendSwitch('disable-renderer-backgrounding');
app.commandLine.appendSwitch('disable-background-timer-throttling');
app.commandLine.appendSwitch('enable-features', 'AllowWgcScreenCapturer,AllowWgcZeroHz,MediaFoundationVideoEncoding');
if (process.env.USAMV_TEST_FLAGS) process.env.USAMV_TEST_FLAGS.split(' ').forEach((f) => { const [k, v] = f.replace(/^--/, '').split('='); app.commandLine.appendSwitch(k, v || ''); });

if (!app.requestSingleInstanceLock()) { app.exit(0); }

// ------------------------------------------------------------------ credentials (DPAPI)
const TOKEN_FILE = path.join(DATA, 'token.bin');
const ENROLL_FILE = path.join(DATA, 'enroll.bin');
function seal(obj) {
  const s = JSON.stringify(obj);
  return safeStorage.isEncryptionAvailable() ? safeStorage.encryptString(s) : Buffer.from('plain:' + s);
}
function unseal(buf) {
  if (!buf) return null;
  try {
    if (buf.slice(0, 6).toString() === 'plain:') return JSON.parse(buf.slice(6).toString());
    return JSON.parse(safeStorage.decryptString(buf));
  } catch (e) { return null; }
}
function readSealed(f) { try { return unseal(fs.readFileSync(f)); } catch (e) { return null; } }
function writeSealed(f, obj) { if (obj == null) { try { fs.unlinkSync(f); } catch (e) { /* none */ } return; } fs.writeFileSync(f, seal(obj)); }

let token = null;        // { token, laptop: {id, name} }
let enroll = null;       // { request_id, secret, code, status }

function machineId() {
  return new Promise((resolve) => {
    if (process.platform !== 'win32') {
      try { return resolve(fs.readFileSync('/etc/machine-id', 'utf8').trim() + ':' + os.hostname()); } catch (e) { return resolve(os.hostname()); }
    }
    execFile('reg', ['query', 'HKLM\\SOFTWARE\\Microsoft\\Cryptography', '/v', 'MachineGuid'], { windowsHide: true }, (err, out) => {
      const m = /MachineGuid\s+REG_SZ\s+([0-9a-f-]+)/i.exec(out || '');
      resolve(m ? m[1].toLowerCase() : os.hostname());
    });
  });
}

// ------------------------------------------------------------------ HTTP to the server
async function api(method, p, body, opts) {
  opts = opts || {};
  const headers = { 'X-USAMV-App': VERSION, 'User-Agent': 'USAMV-ScreenShare/' + VERSION };
  if (token && !opts.noAuth) headers.Authorization = 'Bearer ' + token.token;
  let data;
  if (opts.sdp != null) { headers['Content-Type'] = 'application/sdp'; data = opts.sdp; }
  else if (body !== undefined) { headers['Content-Type'] = 'application/json'; data = JSON.stringify(body); }
  const ctl = new AbortController();
  const t = setTimeout(() => ctl.abort(), opts.timeout || 15000);
  try {
    const r = await net.fetch(SERVER + p, { method, headers, body: data, signal: ctl.signal, cache: 'no-store' });
    const text = await r.text();
    let json = null;
    try { json = JSON.parse(text); } catch (e) { /* sdp or empty */ }
    return { status: r.status, json, text, location: r.headers.get('location') };
  } finally { clearTimeout(t); }
}

// ------------------------------------------------------------------ window
let win = null;
let tray = null;
let sharing = false;
let psb = null;
const WIDTH = 480;      // panel 372 + handle 32 + margin 18 + room for the shadow

function workArea() { return screen.getPrimaryDisplay().workArea; }
function place() {
  if (!win) return;
  const wa = workArea();
  win.setBounds({ x: wa.x + wa.width - WIDTH, y: wa.y, width: WIDTH, height: wa.height });
}
function send(ch, payload) { if (win && !win.isDestroyed()) win.webContents.send(ch, payload); }

function createWindow() {
  const wa = workArea();
  win = new BrowserWindow({
    x: wa.x + wa.width - WIDTH, y: wa.y, width: WIDTH, height: wa.height,
    frame: false, transparent: true, backgroundColor: '#00000000', hasShadow: false, thickFrame: false,
    resizable: false, movable: false, minimizable: false, maximizable: false, fullscreenable: false,
    skipTaskbar: true, alwaysOnTop: true, focusable: false, show: false, title: 'USAMV · Partajează ecranul',
    webPreferences: { preload: path.join(__dirname, 'preload.js'), contextIsolation: true, sandbox: true,
      nodeIntegration: false, backgroundThrottling: false, spellcheck: false },
  });
  // The panel itself never appears in the shared image (SetWindowDisplayAffinity
  // WDA_EXCLUDEFROMCAPTURE, Windows 10 2004+; honoured by Windows Graphics Capture and DXGI).
  win.setContentProtection(true);
  win.setAlwaysOnTop(true, 'screen-saver');          // stays above PowerPoint's slide show
  win.setVisibleOnAllWorkspaces(true, { visibleOnFullScreen: true });
  win.setIgnoreMouseEvents(true, { forward: true });  // transparent parts let clicks through
  win.setMenu(null);
  win.loadFile(path.join(__dirname, 'ui', 'index.html'));
  win.once('ready-to-show', () => { win.showInactive(); });
  win.webContents.on('render-process-gone', (e, d) => {
    log('renderer gone', d.reason);
    if (sharing) { sharing = false; stopPowerBlock(); }
    setTimeout(() => { if (win && !win.isDestroyed()) win.reload(); }, 1000);
  });
  win.webContents.setWindowOpenHandler(() => ({ action: 'deny' }));
  win.webContents.on('will-navigate', (e) => e.preventDefault());
}

function stopPowerBlock() { if (psb != null && powerSaveBlocker.isStarted(psb)) powerSaveBlocker.stop(psb); psb = null; }

function setupTray() {
  let icon = nativeImage.createFromPath(path.join(__dirname, 'icon.png'));
  if (icon.isEmpty()) return;
  tray = new Tray(icon.resize({ width: 16, height: 16 }));
  tray.setToolTip('USAMV · Partajează ecranul');
  const menu = Menu.buildFromTemplate([
    { label: 'Deschide panoul', click: () => send('panel', 'open') },
    { label: 'USAMV · Partajează ecranul ' + VERSION, enabled: false },
    { type: 'separator' },
    { label: 'Închide aplicația', click: () => quit() },
  ]);
  tray.setContextMenu(menu);
  tray.on('click', () => send('panel', 'open'));
}

async function quit() {
  log('quit requested by the user');
  if (sharing) { send('panel', 'stop-and-quit'); setTimeout(() => app.exit(EXIT_USER_QUIT), 2500); return; }
  app.exit(EXIT_USER_QUIT);
}

// ------------------------------------------------------------------ screen capture source
// No picker: the whole primary display, plus the computer's sound output (loopback) when
// audio sharing is on. The microphone is never captured.
let wantAudio = true;
function setupCapture() {
  session.defaultSession.setDisplayMediaRequestHandler((request, callback) => {
    desktopCapturer.getSources({ types: ['screen'], thumbnailSize: { width: 0, height: 0 } }).then((sources) => {
      const primary = String(screen.getPrimaryDisplay().id);
      const src = sources.find((s) => s.display_id === primary) || sources[0];
      if (!src) { callback({}); return; }
      log('capture source', src.name, src.display_id, 'audio', wantAudio);
      const res = { video: src };
      // 'loopback' = what the laptop plays (Windows only; never the microphone)
      if (wantAudio && request.audioRequested && process.platform === 'win32') res.audio = 'loopback';
      callback(res);
    }).catch((e) => { log('getSources failed', String(e)); callback({}); });
  }, { useSystemPicker: false });
  session.defaultSession.setPermissionRequestHandler((wc, perm, cb) => cb(perm === 'media' || perm === 'display-capture'));
  session.defaultSession.setPermissionCheckHandler((wc, perm) => perm === 'media' || perm === 'display-capture');
}

// ------------------------------------------------------------------ enrollment
async function enrollLoop() {
  for (;;) {
    if (token) return;
    try {
      if (!enroll) {
        const secret = crypto.randomBytes(32).toString('hex');
        const r = await api('POST', '/api/share/enroll', {
          hostname: os.hostname(), user: os.userInfo().username, machine_id: await machineId(), version: VERSION,
          secret_hash: crypto.createHash('sha256').update(secret).digest('hex') }, { noAuth: true });
        if (r.status !== 200) throw new Error('enroll ' + r.status);
        enroll = { request_id: r.json.request_id, secret, code: r.json.code, status: r.json.status };
        writeSealed(ENROLL_FILE, enroll);
        log('enrollment requested', enroll.request_id, 'code', enroll.code);
      }
      const r = await api('POST', '/api/share/enroll/poll', { request_id: enroll.request_id, secret: enroll.secret }, { noAuth: true });
      serverState('ok');
      if (r.status === 404) { enroll = null; writeSealed(ENROLL_FILE, null); continue; }
      const st = r.json && r.json.status;
      if (st === 'approved' && r.json.token) {
        token = { token: r.json.token, laptop: r.json.laptop };
        writeSealed(TOKEN_FILE, token);
        enroll = null; writeSealed(ENROLL_FILE, null);
        log('enrolled as', token.laptop);
        send('enroll', null);
        devicesLoop();
        return;
      }
      if (st === 'rejected' || st === 'expired' || st === 'superseded' || st === 'collected') {
        enroll = null; writeSealed(ENROLL_FILE, null);
        send('enroll', { status: st });
        await sleep(30000);
        continue;
      }
      send('enroll', { status: 'pending', code: enroll.code });
    } catch (e) {
      serverState('down');
      log('enroll error', String(e));
    }
    await sleep(4000);
  }
}

// ------------------------------------------------------------------ device list (long poll)
let lastPayload = null;
let pollKick = null;
let serverSt = 'unknown';
function serverState(s) { if (s !== serverSt) { serverSt = s; send('server', s); } }
function sleep(ms) { return new Promise((r) => { const t = setTimeout(r, ms); pollKick = () => { clearTimeout(t); r(); }; }); }

let devicesRunning = false;
async function devicesLoop() {
  if (devicesRunning) return;
  devicesRunning = true;
  let backoff = 2000;
  while (token) {
    try {
      const v = lastPayload ? lastPayload.v : '';
      const r = await api('GET', '/api/share/devices?wait=25&v=' + encodeURIComponent(v), undefined, { timeout: 40000 });
      if (r.status === 401) {                // revoked by the administrator: enrol again
        log('token rejected: enrolling again');
        token = null; writeSealed(TOKEN_FILE, null); lastPayload = null;
        send('enroll', { status: 'pending' }); devicesRunning = false; enrollLoop(); return;
      }
      if (r.status !== 200 || !r.json) throw new Error('devices ' + r.status);
      lastPayload = r.json;
      serverState('ok');
      send('devices', lastPayload);
      backoff = 2000;
    } catch (e) {
      serverState('down');
      log('devices error', String(e));
      await sleep(backoff);
      backoff = Math.min(15000, backoff * 1.6);
    }
  }
  devicesRunning = false;
}

// ------------------------------------------------------------------ IPC from the panel
ipcMain.handle('init', () => ({
  version: VERSION, server: SERVER, enrolled: !!token, laptop: token && token.laptop,
  enroll: enroll && { status: 'pending', code: enroll.code }, devices: lastPayload, serverState: serverSt,
  platform: process.platform, user: os.userInfo().username,
}));
// panel opened / "Încearcă din nou": fetch the current list at once (the long poll keeps running)
ipcMain.handle('refresh', async () => {
  if (!token) { if (pollKick) pollKick(); return null; }
  try {
    const r = await api('GET', '/api/share/devices', undefined, { timeout: 8000 });
    if (r.status === 200 && r.json) { lastPayload = r.json; serverState('ok'); send('devices', lastPayload); return lastPayload; }
    if (r.status === 401 && pollKick) pollKick();
  } catch (e) { serverState('down'); }
  if (pollKick) pollKick();
  return null;
});
ipcMain.on('interactive', (e, on) => { if (win) win.setIgnoreMouseEvents(!on, { forward: true }); });
ipcMain.on('focusable', (e, on) => { if (win) { win.setFocusable(!!on); if (on) win.focus(); } });
ipcMain.handle('geometry', () => {
  const d = screen.getPrimaryDisplay();
  return { win: win.getBounds(), display: d.bounds, scale: d.scaleFactor, displayId: String(d.id) };
});
ipcMain.handle('session:create', async (e, devices, audio) => {
  wantAudio = audio !== false;
  const r = await api('POST', '/api/share/sessions', { devices, client_req: crypto.randomUUID(),
    version: VERSION, user: os.userInfo().username });
  return { status: r.status, json: r.json };
});
ipcMain.handle('session:whip', async (e, url, sdp) => {
  const r = await api('POST', url, undefined, { sdp, timeout: 20000 });
  return { status: r.status, sdp: r.status === 201 ? r.text : null, error: r.json && r.json.error };
});
ipcMain.handle('session:heartbeat', async (e, sid, stats) => {
  try {
    const r = await api('POST', '/api/share/sessions/' + sid + '/heartbeat', stats, { timeout: 8000 });
    serverState('ok');
    return { status: r.status, json: r.json };
  } catch (err) { return { status: 0, error: String(err) }; }
});
ipcMain.handle('session:stop', async (e, sid, reason, kind) => {
  try { await api('DELETE', '/api/share/sessions/' + sid, { reason, kind: kind || 'user' }, { timeout: 6000 }); } catch (err) { log('stop error', String(err)); }
  if (pollKick) pollKick();
  return true;
});
ipcMain.on('sharing', (e, on) => {
  sharing = !!on;
  if (on && psb == null) psb = powerSaveBlocker.start('prevent-display-sleep');
  if (!on) stopPowerBlock();
  if (tray) tray.setToolTip(on ? 'USAMV · Se transmite ecranul' : 'USAMV · Partajează ecranul');
});
ipcMain.on('log', (e, ...a) => log('[ui]', ...a));
ipcMain.on('quit', () => quit());

// ------------------------------------------------------------------ start
app.on('second-instance', () => send('panel', 'open'));
app.on('window-all-closed', () => { /* keep running in the background */ });
app.whenReady().then(() => {
  log('USAMV ScreenShare', VERSION, 'starting; server', SERVER, process.platform, os.release());
  token = readSealed(TOKEN_FILE);
  enroll = readSealed(ENROLL_FILE);
  setupCapture();
  createWindow();
  setupTray();
  screen.on('display-metrics-changed', place);
  screen.on('display-added', place);
  screen.on('display-removed', place);
  if (token) devicesLoop(); else enrollLoop();
});
