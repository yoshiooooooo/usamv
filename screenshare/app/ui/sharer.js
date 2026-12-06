/* USAMV · Partajează ecranul – capture + one WebRTC/WHIP stream to the server.
   H.264 (the GPU's hardware encoder when Windows offers one, otherwise OpenH264), Opus for
   the computer's sound. Chromium's congestion control adapts the bitrate to the network
   below the configured maximum; resolution is kept so text stays sharp. */
(function () {
  'use strict';
  var U = window.usamv;

  function waitIce(pc, ms) {
    return new Promise(function (res) {
      if (pc.iceGatheringState === 'complete') return res();
      var t = setTimeout(res, ms);
      pc.addEventListener('icegatheringstatechange', function () { if (pc.iceGatheringState === 'complete') { clearTimeout(t); res(); } });
    });
  }
  function waitConnected(pc, ms) {
    return new Promise(function (res, rej) {
      if (pc.connectionState === 'connected') return res();
      var t = setTimeout(function () { rej(new Error('ice-timeout')); }, ms);
      pc.addEventListener('connectionstatechange', function () {
        if (pc.connectionState === 'connected') { clearTimeout(t); res(); }
        if (pc.connectionState === 'failed') { clearTimeout(t); rej(new Error('ice-failed')); }
      });
    });
  }
  function h264Score(c) {
    var f = c.sdpFmtpLine || '';
    if (!/packetization-mode=1/.test(f)) return 99;
    if (/profile-level-id=42e01f/i.test(f)) return 0;   // constrained baseline: every hardware encoder
    if (/profile-level-id=640c1f/i.test(f)) return 1;
    if (/profile-level-id=4d001f/i.test(f)) return 2;
    return 3;
  }
  // stereo, full-quality Opus for presentation videos (the receiver's answer decides)
  function stereoOpus(sdp) {
    var m = /a=rtpmap:(\d+) opus\/48000\/2/i.exec(sdp);
    if (!m) return sdp;
    var pt = m[1], re = new RegExp('a=fmtp:' + pt + ' ([^\\r\\n]*)');
    var extra = 'stereo=1;sprop-stereo=1;maxaveragebitrate=128000';
    if (re.test(sdp)) return sdp.replace(re, function (all, p) { return /stereo=1/.test(p) ? all : 'a=fmtp:' + pt + ' ' + p + ';' + extra; });
    return sdp.replace(m[0], m[0] + '\r\na=fmtp:' + pt + ' minptime=10;useinbandfec=1;' + extra);
  }

  function Sharer(events) {
    this.ev = events;          // { onEnded(reason, info), onStatus(hb) }
    this.pc = null; this.stream = null; this.sid = null; this.timer = null; this.prev = null;
    this.stopped = true; this.excluded = null; this.badSince = 0; this.lastErr = '';
  }

  Sharer.prototype.start = async function (devices, settings) {
    var self = this;
    this.stopped = false;
    var cr = await U.createSession(devices, settings.audio);
    if (cr.status !== 200) {
      var e = new Error((cr.json && cr.json.error) || 'Serverul nu răspunde. Încearcă din nou.');
      e.code = cr.status; e.devices = cr.json && cr.json.devices;
      throw e;
    }
    this.sid = cr.json.session;
    var st = cr.json.settings || settings;
    this.settings = st;
    try {
      var fps = st.fps || 30;
      var cons = { video: { frameRate: { ideal: fps, max: fps }, width: { max: st.max_w || 1920 }, height: { max: st.max_h || 1080 } }, audio: !!st.audio };
      try { this.stream = await navigator.mediaDevices.getDisplayMedia(cons); }
      catch (err) { if (!st.audio) throw err; cons.audio = false; this.stream = await navigator.mediaDevices.getDisplayMedia(cons); this.lastErr = 'sunet indisponibil: ' + err.message; }
      if (this.stopped) throw new Error('cancelled');
      var vt = this.stream.getVideoTracks()[0], at = this.stream.getAudioTracks()[0];
      vt.contentHint = 'detail';                      // text and slides: keep resolution, drop frames first
      var s = vt.getSettings();
      var scale = Math.max(1, (s.width || 1920) / (st.max_w || 1920), (s.height || 1080) / (st.max_h || 1080));
      vt.addEventListener('ended', function () { self.end('Captura ecranului s-a oprit (ecran blocat sau monitor deconectat).', 'capture'); });
      var pc = this.pc = new RTCPeerConnection({ bundlePolicy: 'max-bundle', iceServers: [] });
      var tv = pc.addTransceiver(vt, { direction: 'sendonly', streams: [this.stream],
        sendEncodings: [{ maxBitrate: (st.bitrate_kbps || 2000) * 1000, maxFramerate: fps, scaleResolutionDownBy: scale, priority: 'high', networkPriority: 'high' }] });
      var caps = (RTCRtpSender.getCapabilities('video') || { codecs: [] }).codecs;
      var h264 = caps.filter(function (c) { return c.mimeType === 'video/H264' && h264Score(c) < 99; }).sort(function (a, b) { return h264Score(a) - h264Score(b); });
      if (!h264.length) throw new Error('Codarea H.264 nu e disponibilă pe acest calculator.');
      tv.setCodecPreferences(h264.concat(caps.filter(function (c) { return c.mimeType === 'video/rtx'; })));
      if (at) pc.addTransceiver(at, { direction: 'sendonly', streams: [this.stream] });
      await pc.setLocalDescription(await pc.createOffer());
      await waitIce(pc, 2500);
      var wr = await U.whip(cr.json.whip, pc.localDescription.sdp);
      if (wr.status !== 201 || !wr.sdp) throw new Error(wr.error || 'Serverul video a refuzat conexiunea.');
      await pc.setRemoteDescription({ type: 'answer', sdp: stereoOpus(wr.sdp) });
      try { var p = tv.sender.getParameters(); p.degradationPreference = 'maintain-resolution'; await tv.sender.setParameters(p); } catch (e2) { /* optional */ }
      this.vsender = tv.sender;
      await waitConnected(pc, 15000);
      pc.addEventListener('connectionstatechange', function () { self.onPcState(); });
      U.sharing(true);
      this.target = { fps: fps, kbps: st.bitrate_kbps || 2000 };
      this.timer = setInterval(function () { self.tick(); }, 2000);
      setTimeout(function () { self.checkExclusion(); }, 3500);
      return { session: this.sid, devices: devices };
    } catch (err) {
      var msg = err.message === 'ice-timeout' || err.message === 'ice-failed'
        ? 'Imaginea nu poate ajunge la server: rețeaua blochează probabil conexiunea video. Anunță administratorul (UDP/TCP 8189).'
        : (err.name === 'NotAllowedError' || err.name === 'NotReadableError' ? 'Windows nu a permis captura ecranului.' : err.message);
      U.log('start failed', String(err && err.stack || err));
      await this.cleanup(msg === 'cancelled' ? 'Anulată' : 'Pornire eșuată: ' + msg, msg === 'cancelled' ? 'user' : 'error');
      var e3 = new Error(msg); e3.start = true; throw e3;
    }
  };

  Sharer.prototype.onPcState = function () {
    var self = this, s = this.pc && this.pc.connectionState;
    if (this.stopped || !s) return;
    if (s === 'failed') return this.end('Conexiunea cu serverul s-a întrerupt.', 'network');
    if (s === 'disconnected') {   // short hiccups recover by themselves (same session, nothing restarted)
      clearTimeout(this.discTimer);
      this.discTimer = setTimeout(function () { if (self.pc && self.pc.connectionState !== 'connected') self.end('Conexiunea cu serverul s-a întrerupt.', 'network'); }, 12000);
    }
  };

  Sharer.prototype.tick = async function () {
    if (this.stopped || !this.pc) return;
    var st = { pc_state: this.pc.connectionState, target_kbps: this.target.kbps, target_fps: this.target.fps, excluded: this.excluded };
    try {
      var rep = await this.pc.getStats(), self = this, pair = null, nowMs = performance.now();
      rep.forEach(function (r) {
        if (r.type === 'outbound-rtp' && r.kind === 'video') {
          st.width = r.frameWidth; st.height = r.frameHeight; st.fps = r.framesPerSecond ? Math.round(r.framesPerSecond) : 0;
          st.encoder = r.encoderImplementation; st.hw = r.powerEfficientEncoder; st.limit = r.qualityLimitationReason;
          if (self.prev && self.prev.bytes != null) st.kbps = Math.round((r.bytesSent - self.prev.bytes) * 8 / (nowMs - self.prev.t));
          self.prev = { bytes: r.bytesSent, t: nowMs };
        }
        if (r.type === 'outbound-rtp' && r.kind === 'audio') st.audio = true;
        if (r.type === 'remote-inbound-rtp' && r.kind === 'video') { if (r.roundTripTime != null) st.rtt_ms = Math.round(r.roundTripTime * 1000); if (r.fractionLost != null) st.loss = r.fractionLost; }
        if (r.type === 'candidate-pair' && r.nominated && r.state === 'succeeded') pair = r;
        if (r.type === 'media-source' && r.kind === 'video') { st.capture_w = r.width; st.capture_h = r.height; }
      });
      if (pair) {
        if (pair.availableOutgoingBitrate) st.avail_kbps = Math.round(pair.availableOutgoingBitrate / 1000);
        if (st.rtt_ms == null && pair.currentRoundTripTime != null) st.rtt_ms = Math.round(pair.currentRoundTripTime * 1000);
        var lc = rep.get(pair.localCandidateId);
        if (lc) st.candidate = (lc.protocol || '') + '/' + (lc.candidateType || '');
      }
    } catch (e) { /* stats are best effort */ }
    if (this.lastErr) { st.error = this.lastErr; this.lastErr = ''; }
    var hb = await U.heartbeat(this.sid, st);
    if (this.stopped) return;
    if (hb.status === 410) {
      var j = hb.json || {};
      var why = j.outcome === 'admin' ? 'Administratorul a oprit partajarea.' : 'Serverul a încheiat partajarea' + (j.reason ? ': ' + j.reason.charAt(0).toLowerCase() + j.reason.slice(1).replace(/\.?$/, '.') : '.');
      return this.end(why, j.outcome === 'admin' ? 'admin' : 'server', true);
    }
    if (hb.status === 200 && hb.json && this.ev.onStatus) this.ev.onStatus(hb.json, st);
  };

  // Is our own panel visible in the captured image? (it must not be: content protection)
  Sharer.prototype.checkExclusion = async function () {
    if (this.stopped || !this.stream || !window.ImageCapture) return;
    try {
      var el = document.querySelector('.stop-x') || document.querySelector('.dock');
      if (!el) return;
      var g = await U.geometry(), r = el.getBoundingClientRect();
      var bmp = await new ImageCapture(this.stream.getVideoTracks()[0]).grabFrame();
      var sx = bmp.width / g.display.width, sy = bmp.height / g.display.height;
      var cv = new OffscreenCanvas(bmp.width, bmp.height), cx = cv.getContext('2d');
      cx.drawImage(bmp, 0, 0);
      var hits = 0, pts = [[0.5, 0.5], [0.35, 0.5], [0.5, 0.35], [0.65, 0.6]];
      pts.forEach(function (p) {
        var x = Math.round((g.win.x - g.display.x + r.left + r.width * p[0]) * sx), y = Math.round((g.win.y - g.display.y + r.top + r.height * p[1]) * sy);
        var d = cx.getImageData(Math.max(0, x), Math.max(0, y), 1, 1).data;
        if (d[0] > 190 && d[1] < 120 && d[2] < 110) hits++;   // the red stop button
      });
      this.excluded = hits >= 3 ? 'visible' : 'ok';
      U.log('capture exclusion check:', this.excluded, 'frame', bmp.width + 'x' + bmp.height);
    } catch (e) { this.excluded = 'unknown'; U.log('exclusion check failed', String(e)); }
  };

  Sharer.prototype.cleanup = async function (reason, kind) {
    this.stopped = true;
    clearInterval(this.timer); clearTimeout(this.discTimer);
    if (this.stream) this.stream.getTracks().forEach(function (t) { try { t.stop(); } catch (e) { /* */ } });
    if (this.pc) { try { this.pc.close(); } catch (e) { /* */ } }
    this.stream = null; this.pc = null;
    U.sharing(false);
    var sid = this.sid; this.sid = null;
    if (sid) await U.stopSession(sid, reason, kind || 'user');
  };

  // stop now: capture and sending stop before the server is even told
  Sharer.prototype.stop = function (reason) { return this.cleanup(reason || 'Oprită de profesor (butonul X)'); };

  Sharer.prototype.end = async function (why, kind, serverEnded) {
    if (this.stopped) return;
    var sid = this.sid;
    if (serverEnded) this.sid = null;           // already ended on the server
    await this.cleanup(why, kind);
    U.log('sharing ended:', kind, why, sid);
    if (this.ev.onEnded) this.ev.onEnded(why, kind);
  };

  window.USAMVSharer = Sharer;
})();
