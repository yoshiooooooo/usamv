/* Ecrane campus – control panel.
   Port of the Claude Design prototype (Main.dc.html) onto the real API.
   Markup, class names, copy and behaviour follow the design; data comes from /api/state. */
(function () {
  'use strict';
  var h = React.createElement;
  var html = htm.bind(h);
  var N = window.NXS;
  var TZ = 'Europe/Bucharest';

  /* ---------- formatting (from the design) ---------- */
  var MON = ['ian', 'feb', 'mar', 'apr', 'mai', 'iun', 'iul', 'aug', 'sep', 'oct', 'noi', 'dec'];
  var DOWS = ['Dum', 'Lun', 'Mar', 'Mie', 'Joi', 'Vin', 'Sâm'];
  var DAYS = [{ n: 1, s: 'LUN', l: 'Luni' }, { n: 2, s: 'MAR', l: 'Marți' }, { n: 3, s: 'MIE', l: 'Miercuri' }, { n: 4, s: 'JOI', l: 'Joi' }, { n: 5, s: 'VIN', l: 'Vineri' }, { n: 6, s: 'SÂM', l: 'Sâmbătă' }, { n: 7, s: 'DUM', l: 'Duminică' }];
  var fIso = new Intl.DateTimeFormat('en-CA', { timeZone: TZ, year: 'numeric', month: '2-digit', day: '2-digit' });
  var fHm = new Intl.DateTimeFormat('ro-RO', { timeZone: TZ, hour: '2-digit', minute: '2-digit', hour12: false });
  var fLong = new Intl.DateTimeFormat('ro-RO', { timeZone: TZ, weekday: 'long', day: 'numeric', month: 'long' });
  function isoOf(ts) { return fIso.format(new Date(ts * 1000)); }
  function hmOf(ts) { return fHm.format(new Date(ts * 1000)); }
  function pd(s) { var a = s.split('-'); return new Date(Date.UTC(+a[0], +a[1] - 1, +a[2])); }
  function addDays(s, n) { var d = pd(s); d.setUTCDate(d.getUTCDate() + n); return d.toISOString().slice(0, 10); }
  function shortDate(s) { var d = pd(s); return DOWS[d.getUTCDay()] + ' ' + d.getUTCDate() + ' ' + MON[d.getUTCMonth()]; }
  function sorted(ds) { return ds.slice().sort(function (a, b) { return a - b; }); }
  function daysLabel(ds) {
    var k = sorted(ds).join(',');
    if (k === '1,2,3,4,5,6,7') return 'În fiecare zi';
    if (k === '1,2,3,4,5') return 'Luni–Vineri';
    if (k === '1,2,3,4,5,6') return 'Luni–Sâmbătă';
    if (k === '6,7') return 'Sâmbătă și duminică';
    return sorted(ds).map(function (n) { return DOWS[n % 7]; }).join(', ');
  }
  function fmtLen(s) { s = Math.round(s || 0); var m = Math.floor(s / 60), r = s % 60; return m + ':' + (r < 10 ? '0' : '') + r; }
  function fmtDur(s) { s = Math.round(s); if (s < 60) return s + ' s'; var m = Math.floor(s / 60), r = s % 60; return r ? m + ' min ' + r + ' s' : m + ' min'; }
  function nScreens(n) { return n === 1 ? '1 ecran' : n + ' ecrane'; }
  function nItems(n) { return n === 1 ? '1 element' : n + ' elemente'; }
  function nPl(n) { return n === 1 ? '1 playlist' : n + ' playlisturi'; }
  function q(s) { return '„' + s + '”'; }
  function pct(x) { return Math.round((x || 0) * 100) + '%'; }
  function nextLabel(ts, now) {
    var d = isoOf(ts), today = isoOf(now);
    if (d === today) return 'Azi, ' + hmOf(ts);
    if (d === addDays(today, 1)) return 'Mâine, ' + hmOf(ts);
    return shortDate(d) + ', ' + hmOf(ts);
  }
  function eyebrowNow(now) { var s = fLong.format(new Date(now * 1000)); return s.charAt(0).toUpperCase() + s.slice(1) + ' · ' + hmOf(now); }
  var uidN = 0; function uid(p) { uidN += 1; return p + Date.now().toString(36) + uidN; }

  /* ---------- API ---------- */
  var onUnauthorized = function () {};
  function api(method, url, body) {
    return fetch(url, { method: method, credentials: 'same-origin',
      headers: { 'Content-Type': 'application/json', 'X-USAMV': '1' }, body: body === undefined ? undefined : JSON.stringify(body) })
      .then(function (r) {
        return r.json().catch(function () { return {}; }).then(function (j) {
          if (r.status === 401 && url !== '/api/auth/login') { onUnauthorized(); }
          if (!r.ok) { var e = new Error(j.error || 'A apărut o eroare. Încearcă din nou.'); e.status = r.status; e.code = j.code; throw e; }
          return j;
        });
      }, function () { throw new Error('Nu există conexiune cu serverul. Verifică internetul.'); });
  }
  function putChunk(url, blob, tries) {
    return fetch(url, { method: 'PUT', credentials: 'same-origin', headers: { 'X-USAMV': '1', 'Content-Type': 'application/octet-stream' }, body: blob })
      .then(function (r) { if (!r.ok) throw new Error('chunk'); }).catch(function (e) {
        if (tries > 0) return new Promise(function (res) { setTimeout(res, 1500); }).then(function () { return putChunk(url, blob, tries - 1); });
        throw new Error('Încărcarea s-a întrerupt. Încearcă din nou.');
      });
  }

  /* ---------- small markup helpers (design SVGs) ---------- */
  var IcoTV = html`<svg className="ico ico-20" viewBox="0 0 24 24" aria-hidden="true"><rect x="2.5" y="4.5" width="19" height="13" rx="3"></rect><path d="M8 21h8M12 17.5V21"></path></svg>`;
  // "show password" eye: crossed out while the password is visible; keeps the focus in the field
  function PassToggle(p) {
    return html`<button type="button" className="pass-toggle nx-press" aria-label=${p.on ? 'Ascunde parola' : 'Arată parola'} aria-pressed=${p.on}
      onMouseDown=${function (e) { e.preventDefault(); }} onClick=${function (e) { e.preventDefault(); e.stopPropagation(); p.toggle(); }}>
      <svg className="ico" width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
        <path d="M2 12s3.6-7 10-7 10 7 10 7-3.6 7-10 7S2 12 2 12z"></path><circle cx="12" cy="12" r="3"></circle>
        ${p.on ? html`<path d="M3 3l18 18"></path>` : null}
      </svg></button>`;
  }
  function icoTv(cls) { return html`<svg className=${cls || 'ico'} viewBox="0 0 24 24" aria-hidden="true"><rect x="2.5" y="4.5" width="19" height="13" rx="3"></rect><path d="M8 21h8M12 17.5V21"></path></svg>`; }
  function icoMedia(cls) { return html`<svg className=${cls || 'ico'} viewBox="0 0 24 24" aria-hidden="true"><rect x="3" y="4" width="18" height="16" rx="3"></rect><circle cx="9" cy="9.5" r="1.8"></circle><path d="m21 16-5-5-9 9"></path></svg>`; }
  function icoPl(cls) { return html`<svg className=${cls || 'ico'} viewBox="0 0 24 24" aria-hidden="true"><path d="M4 6h12M4 12h12M4 18h7"></path><path d="m15 15 5 3-5 3z"></path></svg>`; }
  function icoAdmin(cls) { return html`<svg className=${cls || 'ico'} viewBox="0 0 24 24" aria-hidden="true"><path d="M4 19V11M10 19V5M16 19v-6M22 19H2"></path></svg>`; }
  function icoTest(cls) { return html`<svg className=${cls || 'ico'} viewBox="0 0 24 24" aria-hidden="true"><rect x="2.5" y="4.5" width="19" height="13" rx="3"></rect><path d="M8 21h8M12 17.5V21M9 11h6"></path></svg>`; }
  var IcoPlay = html`<svg className="ico" viewBox="0 0 24 24" aria-hidden="true"><path d="M8 5.5v13l10.5-6.5z"></path></svg>`;

  function Thumb(p) {
    var t = p.t || {};
    return html`<span className=${'thumb ' + (p.cls || '')} style=${{ background: t.bg || '#1c1c1e' }}>
      ${t.noSrc ? html`<span className="thumb-shape"></span><span className="thumb-art">${p.full && t.eb ? html`<span className="thumb-eb">${t.eb}</span>` : null}<span className="thumb-title">${t.title}</span>${p.full && t.sub ? html`<span className="thumb-sub">${t.sub}</span>` : null}</span>` : null}
      ${t.isImgSrc ? html`<img className="thumb-img" src=${t.src} alt=${p.alt || ''} loading="lazy" />` : null}
      ${t.isVidSrc ? html`<video className="thumb-img" src=${t.src} muted preload="metadata"></video>` : null}
      ${p.len && t.isVideo ? html`<span className="thumb-len">${IcoPlay}${t.lenLabel}</span>` : null}
      ${p.children}
    </span>`;
  }

  /* ======================================================================= */
  class App extends React.Component {
    constructor(props) {
      super(props);
      this.fileRef = React.createRef();
      this.state = {
        boot: true, loggedIn: false, me: null, user: '', pass: '', showPass: false, loginErr: {}, loginBusy: false,
        view: 'dash', data: null, uploads: [], selected: [], mediaFilter: 'all', dropOver: false,
        ed: null, dragIdx: null, overIdx: null, sheet: null, toast: '', busy: false
      };
      onUnauthorized = this.unauthorized.bind(this);
    }
    componentDidMount() {
      var self = this;
      api('GET', '/api/auth/me').then(function (j) {
        if (j.user) { self.setState({ loggedIn: true, me: j.user, boot: false }); self.refresh(); }
        else self.setState({ boot: false });
      }).catch(function () { self.setState({ boot: false }); });
      this.timer = setInterval(function () { if (self.state.loggedIn && !document.hidden) self.refresh(); }, 4000);
      var hv = function () { if (!document.hidden && self.state.loggedIn) self.refresh(); };
      document.addEventListener('visibilitychange', hv);
    }
    componentWillUnmount() { clearInterval(this.timer); clearTimeout(this.toastTimer); }
    unauthorized() { if (this.state.loggedIn) this.setState({ loggedIn: false, me: null, sheet: null, ed: null, data: null }); }
    refresh() {
      var self = this;
      return api('GET', '/api/state').then(function (d) { self.checkBuild(d.build); self.setState({ data: d }); }).catch(function () {});
    }
    // A new version was deployed: reload this page (every open tab, phone or PC) to get it,
    // as soon as nothing is being typed or uploaded.
    checkBuild(b) {
      var el = document.querySelector('meta[name="usamv-build"]'), mine = el && el.getAttribute('content');
      if (!b || !mine || b === mine) return;
      var S = this.state;
      if (S.uploads.length || S.sheet || S.ed || this.state.busy) { this.pendingReload = true; return; }
      location.reload();
    }
    showToast(msg) {
      var self = this;
      clearTimeout(this.toastTimer);
      this.setState({ toast: msg });
      this.toastTimer = setTimeout(function () { self.setState({ toast: '' }); }, 6000);
    }
    go(view) { this.setState({ view: view, sheet: null }); window.scrollTo(0, 0); }
    M(id) { var d = this.state.data; if (!d) return null; for (var i = 0; i < d.media.length; i++) if (d.media[i].id === id) return d.media[i]; return null; }
    P(id) { var d = this.state.data; if (!d) return null; for (var i = 0; i < d.playlists.length; i++) if (d.playlists[i].id === id) return d.playlists[i]; return null; }
    D(id) { var d = this.state.data; if (!d) return null; for (var i = 0; i < d.devices.length; i++) if (d.devices[i].id === id) return d.devices[i]; return null; }
    thumb(m) {
      if (!m) return { bg: '#111', noSrc: true, eb: '', title: '', sub: '', isVideo: false, lenLabel: '' };
      if (m.local) return { bg: '#1c1c1e', noSrc: !m.src, isImgSrc: !!m.src && m.kind === 'image', isVidSrc: !!m.src && m.kind === 'video', src: m.src, title: m.name, isVideo: m.kind === 'video', lenLabel: '' };
      var ready = m.status === 'ready';
      return { bg: '#1c1c1e', noSrc: !ready, isImgSrc: ready, src: '/media/' + m.id + '/thumb.jpg?v=' + m.v,
        eb: m.status === 'failed' ? 'NU S-A PUTUT CITI' : 'SE PREGĂTEȘTE', title: m.name, sub: m.status === 'failed' ? (m.error || '') : '',
        isVideo: m.kind === 'video', lenLabel: fmtLen(m.len || 0) };
    }
    loopLen(p) {
      if (p.render && p.render.status === 'ready' && p.render.loop_s) return p.render.loop_s;
      return p.total_s;
    }

    /* ---------- auth ---------- */
    doLogin(e) {
      if (e && e.preventDefault) e.preventDefault();
      var self = this, u = (this.state.user || '').trim(), p = this.state.pass || '', err = {};
      if (!u) err.user = 'Introdu numele de utilizator.';
      if (!p) err.pass = 'Introdu parola.';
      if (err.user || err.pass) return this.setState({ loginErr: err });
      this.setState({ loginBusy: true });
      api('POST', '/api/auth/login', { username: u, password: p }).then(function (j) {
        self.setState({ loggedIn: true, me: j.user, view: 'dash', pass: '', showPass: false, loginErr: {}, loginBusy: false });
        self.refresh();
      }).catch(function (x) { self.setState({ loginErr: { form: x.message }, loginBusy: false, pass: '' }); });
    }
    logout() {
      var self = this;
      api('POST', '/api/auth/logout', {}).finally(function () {
        self.setState({ loggedIn: false, me: null, pass: '', showPass: false, selected: [], sheet: null, ed: null, view: 'dash', loginErr: {}, data: null });
        self.showToast('Ai ieșit din cont.');
      });
    }

    /* ---------- playlists ---------- */
    openEditor(id) {
      var pl = id ? this.P(id) : null;
      var ed = pl ? { id: pl.id, name: pl.name, items: pl.items.map(function (it) { return { k: it.k, mid: it.mid, dur: it.dur }; }), err: '' }
                  : { id: null, name: '', items: [], err: '' };
      this.setState({ view: 'editor', ed: ed, sheet: null }); window.scrollTo(0, 0);
    }
    updEd(patch) { this.setState({ ed: Object.assign({}, this.state.ed, patch) }); }
    moveItem(from, to) {
      var items = this.state.ed.items.slice();
      if (to < 0 || to >= items.length || from === to) return;
      var it = items.splice(from, 1)[0]; items.splice(to, 0, it);
      this.updEd({ items: items });
    }
    saveEditorInner() {
      var self = this, ed = this.state.ed, name = ed.name.trim();
      if (!name) { this.updEd({ err: 'Dă un nume playlistului.' }); return Promise.resolve(null); }
      if (!ed.items.length) { this.updEd({ err: 'Adaugă cel puțin o imagine sau un clip.' }); return Promise.resolve(null); }
      this.setState({ busy: true });
      return api(ed.id ? 'PUT' : 'POST', ed.id ? '/api/playlists/' + ed.id : '/api/playlists', { name: name, items: ed.items })
        .then(function (j) { self.setState({ busy: false, ed: Object.assign({}, ed, { id: j.id, err: '' }) }); return self.refresh().then(function () { return { id: j.id, name: name }; }); })
        .catch(function (x) { self.setState({ busy: false }); self.updEd({ err: x.message }); return null; });
    }

    /* ---------- play / schedule ---------- */
    openPlay(opts) {
      var d = this.state.data, firstPl = d && d.playlists[0];
      var today = isoOf(d ? d.now : Date.now() / 1000);
      var s = Object.assign({ type: 'play', pid: firstPl ? firstPl.id : '', tvs: [], mode: 'now', from: today, to: '', days: [1, 2, 3, 4, 5], start: '08:00', end: '18:00', editId: null, error: '', conflicts: null }, opts || {});
      this.setState({ sheet: s });
    }
    updSheet(patch) { this.setState({ sheet: Object.assign({}, this.state.sheet, patch, { error: '', conflicts: null }) }); }
    submitPlay() {
      var s = this.state.sheet, self = this;
      var bad = function (m) { self.setState({ sheet: Object.assign({}, s, { error: m }) }); };
      if (!s.pid) return bad('Alege un playlist.');
      if (!s.tvs.length) return bad('Alege cel puțin un ecran.');
      if (s.mode === 'schedule') {
        if (!s.days.length) return bad('Alege cel puțin o zi.');
        if (!s.start || !s.end || s.end <= s.start) return bad('Ora de final trebuie să fie după ora de început.');
        if (s.to && s.to < s.from) return bad('Data de final trebuie să fie după data de început.');
      }
      var body = { pid: s.pid, tvs: s.tvs, mode: s.mode, from: s.from, to: s.to, days: sorted(s.days), start: s.start, end: s.end, editId: s.editId, confirm: !!s.conflicts };
      this.setState({ busy: true });
      api('POST', '/api/play', body).then(function (j) {
        self.setState({ busy: false });
        if (j.conflicts) { self.setState({ sheet: Object.assign({}, s, { conflicts: j.conflicts, error: '' }) }); return; }
        var pl = self.P(s.pid);
        var msg = s.mode === 'now'
          ? q(pl.name) + (j.ready ? ' rulează acum pe ' + nScreens(s.tvs.length) + '.' : ' se pregătește și pornește singur pe ' + nScreens(s.tvs.length) + ' în câteva momente.')
          : 'Programare salvată: ' + q(pl.name) + ' · ' + daysLabel(s.days) + ', ' + s.start + '–' + s.end + ' · ' + nScreens(s.tvs.length) + '.';
        self.setState({ sheet: null, selected: [] });
        self.showToast(msg);
        self.refresh();
      }).catch(function (x) { self.setState({ busy: false }); bad(x.message); });
    }

    /* ---------- media ---------- */
    addFiles(fileList) {
      var self = this, list = [], skipped = [];
      for (var i = 0; i < fileList.length; i++) {
        var f = fileList[i], t = f.type || '', ext = (f.name.split('.').pop() || '').toLowerCase();
        var kind = t.indexOf('video') === 0 || /^(mp4|m4v|mov|mkv|webm|avi|wmv|mpg|mpeg|mts|m2ts|3gp)$/.test(ext) ? 'video'
          : (t.indexOf('image') === 0 || /^(jpe?g|png|webp|gif|bmp|tiff?|heic|heif|avif)$/.test(ext) ? 'image' : null);
        if (!kind) { skipped.push(f.name); continue; }
        var src = ''; try { src = URL.createObjectURL(f); } catch (e) { src = ''; }
        list.push({ id: uid('up'), local: true, kind: kind, name: f.name.replace(/\.[^.]+$/, ''), src: kind === 'image' ? src : '', file: f, progress: 0, uploading: true });
      }
      this.setState({ dropOver: false });
      if (skipped.length) this.showToast(q(skipped[0]) + ' nu e imagine sau clip video, așa că nu l-am încărcat.');
      if (!list.length) return;
      this.setState({ uploads: list.concat(this.state.uploads), mediaFilter: 'all' });
      var done = 0, failed = [];
      var next = function (k) {
        if (k >= list.length) {
          self.refresh();
          if (done) self.showToast(done === 1 ? 'Încărcat în Media: ' + q(list[0].name) + '. Se pregătește pentru ecrane.' : done + ' fișiere încărcate în Media.');
          if (failed.length) self.showToast(q(failed[0]) + ': încărcarea a eșuat. Încearcă din nou.');
          return;
        }
        self.uploadOne(list[k]).then(function () { done++; }, function (e) { failed.push(list[k].name); if (e && e.message && failed.length === 1) self.showToast(e.message); })
          .then(function () { self.setState({ uploads: self.state.uploads.filter(function (u) { return u.id !== list[k].id; }) }); return self.refresh(); })
          .then(function () { next(k + 1); });
      };
      next(0);
    }
    uploadOne(u) {
      var self = this, f = u.file;
      var setP = function (p) { self.setState({ uploads: self.state.uploads.map(function (x) { return x.id === u.id ? Object.assign({}, x, { progress: p }) : x; }) }); };
      return api('POST', '/api/media/upload', { name: f.name, size: f.size, type: f.type }).then(function (j) {
        var n = Math.ceil(f.size / j.chunk), i = 0;
        var step = function () {
          if (i >= n) return api('POST', '/api/media/upload/' + j.id + '/complete', {});
          var blob = f.slice(i * j.chunk, Math.min(f.size, (i + 1) * j.chunk));
          return putChunk('/api/media/upload/' + j.id + '/' + i, blob, 3).then(function () { i++; setP(i / n); return step(); });
        };
        return step();
      });
    }
    playlistsUsing(mid) { var d = this.state.data; return d ? d.playlists.filter(function (p) { return p.items.some(function (it) { return it.mid === mid; }); }) : []; }
    askDeleteMedia(mid) {
      var m = this.M(mid), used = this.playlistsUsing(mid).map(function (p) { return q(p.name); });
      this.setState({ sheet: { type: 'confirm', act: 'delMedia', arg: mid, title: 'Ștergi ' + q(m.name) + '?',
        msg: used.length ? 'Va fi scos și din ' + used.join(', ') + '.' : 'Nu e folosit în niciun playlist.', label: 'Șterge' } });
    }
    doConfirm() {
      var c = this.state.sheet, self = this, p;
      var finish = function (msg) { self.showToast(msg); self.refresh(); };
      var fail = function (x) { self.setState({ busy: false }); self.showToast(x.message); };
      this.setState({ busy: true });
      if (c.act === 'delMedia') {
        var m = this.M(c.arg);
        p = api('DELETE', '/api/media/' + c.arg).then(function () { self.setState({ sheet: null, busy: false }); finish('Șters din Media: ' + q(m.name) + '.'); });
      } else if (c.act === 'delPl') {
        var pl = this.P(c.arg);
        p = api('DELETE', '/api/playlists/' + c.arg).then(function () { self.setState({ sheet: null, busy: false, view: 'playlists', ed: null }); finish('Playlist șters: ' + q(pl.name) + '.'); });
      } else if (c.act === 'cancelSch') {
        p = api('POST', '/api/schedules/' + c.arg.id + '/cancel', {}).then(function () { self.setState({ sheet: null, busy: false }); finish(c.done); });
      } else if (c.act === 'testStart') {
        p = api('POST', '/api/test/start', {}).then(function () { self.setState({ sheet: null, busy: false }); finish('Test pornit. În câteva secunde fiecare televizor își afișează numele.'); });
      } else if (c.act === 'stopTvs') {
        p = api('POST', '/api/devices/stop', { tvs: c.arg }).then(function () { self.setState({ sheet: null, busy: false, selected: [] }); finish('Oprit pe ' + nScreens(c.arg.length) + '. Le poți porni oricând din nou.'); });
      }
      if (p) p.catch(fail);
    }
    renameMedia() {
      var self = this, sh = this.state.sheet, v = sh.value.trim();
      if (!v) return this.setState({ sheet: Object.assign({}, sh, { error: 'Scrie un nume.' }) });
      api('PATCH', '/api/media/' + sh.mid, { name: v }).then(function () { self.setState({ sheet: null }); self.showToast('Redenumit: ' + q(v) + '.'); self.refresh(); })
        .catch(function (x) { self.setState({ sheet: Object.assign({}, sh, { error: x.message }) }); });
    }

    /* ======================================================================= */
    render() {
      var self = this, S = this.state;
      if (S.boot) return html`<div className="nx-root app-root"><${N.Backdrop} logo=${false} /></div>`;
      if (!S.loggedIn) return this.renderLogin();
      var D = S.data;
      var view = S.view;
      var isAdmin = S.me && S.me.role === 'admin';
      var uname = (S.me && S.me.username) || '';
      var pretty = uname.split(/[._\s-]+/).filter(Boolean).map(function (w) { return w.charAt(0).toUpperCase() + w.slice(1); });
      var me = { name: pretty.length ? pretty.join(' ') : 'Profesor', initials: pretty.length ? pretty.slice(0, 2).map(function (w) { return w.charAt(0); }).join('') : 'P' };
      var nav = { dash: view === 'dash', media: view === 'media', pl: view === 'playlists' || view === 'editor', sch: view === 'schedule', test: view === 'test', admin: view === 'admin' };
      var tab = function (on) { return on ? 'page' : undefined; };
      var sh = S.sheet;
      var selN = S.selected.length;
      return html`<div className="nx-root app-root">
        <${N.Backdrop} logo=${false} />
        <div className="app">
          <aside className="side nx-glass" aria-label="Meniu">
            <div className="brand"><span className="brand-mark">${IcoTV}</span><span className="brand-words"><span className="brand-name">Ecrane campus</span><span className="brand-sub">14 televizoare în clădire</span></span></div>
            <${N.MenuItem} current=${nav.dash} onClick=${function () { self.go('dash'); }}>${icoTv()}Ecrane<//>
            <${N.MenuItem} current=${nav.media} onClick=${function () { self.go('media'); }}>${icoMedia()}Media<//>
            <${N.MenuItem} current=${nav.pl} onClick=${function () { self.go('playlists'); }}>${icoPl()}Playlisturi<//>
            <${N.MenuItem} current=${nav.sch} onClick=${function () { self.go('schedule'); }} icon="calendar">Programări<//>
            <${N.MenuItem} current=${nav.test} onClick=${function () { self.go('test'); }}>${icoTest()}Test<//>
            <div className="side-foot">
              ${isAdmin ? html`<${N.MenuItem} current=${nav.admin} onClick=${function () { self.go('admin'); }}>${icoAdmin()}Administrare<//>` : null}
              <div className="who"><${N.Avatar} initials=${me.initials} color="var(--avatar-2)" size=${36} /><span className="brand-words"><span className="who-name">${me.name}</span><span className="who-role">${isAdmin ? 'Administrator' : 'Profesor'}</span></span></div>
              <${N.MenuItem} tone="danger" icon="logout" onClick=${function () { self.logout(); }}>Ieși din cont<//>
            </div>
          </aside>
          <div className="mobile-top">
            <div className="brand"><span className="brand-mark">${IcoTV}</span><span className="brand-words"><span className="brand-name">Ecrane campus</span><span className="brand-sub">${me.name}</span></span></div>
            <${N.Button} variant="glass" icon="logout" onClick=${function () { self.logout(); }}>Ieși din cont<//>
          </div>
          <main className="main">
            ${!D ? html`<section className="page"><div className="empty">Se încarcă…</div></section>` : null}
            ${D && view === 'dash' ? this.renderDash() : null}
            ${D && view === 'media' ? this.renderMedia() : null}
            ${D && view === 'playlists' ? this.renderPlaylists() : null}
            ${D && view === 'editor' && S.ed ? this.renderEditor() : null}
            ${D && view === 'schedule' ? this.renderSchedule() : null}
            ${D && view === 'test' ? this.renderTest() : null}
            ${D && view === 'admin' && isAdmin ? html`<${Admin} app=${this} />` : null}
          </main>
        </div>
        <nav className="nx-tabbar nx-tabbar-fixed tabbar" aria-label="Secțiuni">
          <button type="button" className="nx-tab nx-press" aria-current=${tab(nav.dash)} onClick=${function () { self.go('dash'); }}>${icoTv('ico ico-20')}Ecrane</button>
          <button type="button" className="nx-tab nx-press" aria-current=${tab(nav.media)} onClick=${function () { self.go('media'); }}>${icoMedia('ico ico-20')}Media</button>
          <button type="button" className="nx-tab nx-press" aria-current=${tab(nav.pl)} onClick=${function () { self.go('playlists'); }}>${icoPl('ico ico-20')}Playlisturi</button>
          <button type="button" className="nx-tab nx-press" aria-current=${tab(nav.sch)} onClick=${function () { self.go('schedule'); }}><${N.Icon} name="calendar" size=${20} />Programări</button>
          <button type="button" className="nx-tab nx-press" aria-current=${tab(nav.test)} onClick=${function () { self.go('test'); }}>${icoTest('ico ico-20')}Test</button>
        </nav>
        ${view === 'dash' && selN > 0 && !sh && D ? html`<div className="actionbar nx-menu" role="region" aria-label="Ecrane selectate">
          <span className="ab-count"><strong>${selN === D.devices.length ? 'Toate cele 14' : String(selN)}</strong> ${selN === 1 ? 'ecran selectat' : 'ecrane selectate'}</span>
          <div className="ab-btns">
            <${N.Button} variant="outline" onClick=${function () { self.setState({ selected: [] }); }}>Deselectează<//>
            <${N.Button} variant="glass" onClick=${function () { self.askStopSelected(); }}>Oprește<//>
            <${N.Button} variant="accent" size="lg" icon="arrow-right" onClick=${function () { self.openPlay({ tvs: S.selected.slice() }); }}>Alege ce rulează<//>
          </div>
        </div>` : null}
        ${D && sh && sh.type === 'play' ? this.renderPlaySheet() : null}
        ${D && sh && sh.type === 'preview' ? this.renderPreview() : null}
        ${sh && sh.type === 'rename' ? this.renderRename() : null}
        ${sh && sh.type === 'confirm' ? this.renderConfirm() : null}
        ${sh && sh.type === 'admin' ? sh.render() : null}
        ${S.toast ? html`<${N.Toast} fixed=${true} closeLabel="OK" onClose=${function () { self.setState({ toast: '' }); }}>${S.toast}<//>` : null}
      </div>`;
    }

    renderLogin() {
      var self = this, S = this.state, LE = S.loginErr || {};
      return html`<div className="nx-root app-root">
        <${N.Backdrop} logo=${false} />
        <div className="login">
          <form className="login-card nx-glass" onSubmit=${function (e) { self.doLogin(e); }} noValidate aria-label="Intră în cont">
            <div className="brand"><span className="brand-mark">${IcoTV}</span><span className="brand-words"><span className="brand-name">Ecrane campus</span><span className="brand-sub">Panou pentru profesori</span></span></div>
            <div className="head-words"><h1 className="login-title">Bine ai revenit</h1><p className="lead">Intră în contul tău ca să alegi ce rulează pe ecranele din clădire.</p></div>
            <${N.Field} label="Nume de utilizator" error=${LE.user}>
              <${N.Input} auth=${true} value=${S.user} onChange=${function (e) { self.setState({ user: e.target.value, loginErr: {} }); }} autoComplete="username" autoCapitalize="none" spellCheck=${false} placeholder="de exemplu: ana.popescu" />
            <//>
            <${N.Field} label="Parolă" error=${LE.pass}>
              <span className="pass-wrap">
                <${N.Input} auth=${true} type=${S.showPass ? 'text' : 'password'} value=${S.pass} onChange=${function (e) { self.setState({ pass: e.target.value, loginErr: {} }); }} autoComplete="current-password" placeholder="Parola ta" />
                <${PassToggle} on=${S.showPass} toggle=${function () { self.setState(function (st) { return { showPass: !st.showPass }; }); }} />
              </span>
            <//>
            ${LE.form ? html`<${N.Alert} tone="danger">${LE.form}<//>` : null}
            <${N.Button} variant="accent" size="xl" block=${true} type="submit" disabled=${S.loginBusy}>${S.loginBusy ? 'Se verifică…' : 'Intră în cont'}<//>
            <p className="login-help">Ai uitat parola? Cere una nouă de la departamentul IT.</p>
          </form>
        </div>
        ${S.toast ? html`<${N.Toast} fixed=${true} closeLabel="OK" onClose=${function () { self.setState({ toast: '' }); }}>${S.toast}<//>` : null}
      </div>`;
    }

    /* ---------- Ecrane ---------- */
    // Floor of a TV: the "Locație" field wins when it says Parter / Etaj …; otherwise from the name:
    // "Amfiteatru P<nr>" and "… ET1 …" are on Etaj 1, everything else on the Parter.
    floorOf(d) {
      var loc = (d.loc || '').trim();
      var m = /^(parter|etaj\s*\d+)/i.exec(loc);
      if (m) return /^parter/i.test(m[1]) ? 'Parter' : 'Etaj ' + m[1].replace(/\D/g, '');
      if (/^amfiteatru\s+p\d+/i.test(d.name) || /(^|[^a-z0-9])et\.?\s*1([^0-9]|$)/i.test(d.name)) return 'Etaj 1';
      return 'Parter';
    }
    renderDash() {
      var self = this, S = this.state, D = S.data;
      var allSel = S.selected.length === D.devices.length;
      var cards = D.devices.map(function (d) {
        var sel = S.selected.indexOf(d.id) >= 0, cur = d.now;
        var t = cur ? { bg: '#111', isImgSrc: true, src: cur.thumb, isVideo: cur.kind === 'video', lenLabel: fmtLen(cur.len) } : null;
        var nowText;
        if (!d.enrolled) nowText = 'Player-ul nu e instalat încă pe acest PC.';
        else if (!d.online) nowText = cur ? 'Reia ' + q(cur.name) + ' când revine.' : 'Nu are nimic de rulat.';
        else if (cur && cur.test) nowText = 'Mod test · afișează numele ecranului';
        else if (d.share && !d.share.starting) nowText = 'Partajare ecran live · ' + d.share.laptop;
        else if (d.preparing) nowText = (d.preparing.status === 'failed' ? q(d.preparing.name) + ' nu a putut fi pregătit.' : 'Se pregătește ' + q(d.preparing.name) + ' · ' + pct(d.preparing.progress));
        else if (cur) nowText = 'Rulează ' + q(cur.name) + (cur.item ? ' · ' + cur.item : '');
        else if (d.next) nowText = 'Urmează ' + q(d.next.name) + ' · ' + nextLabel(d.next.ts, D.now);
        else nowText = 'Alege ce rulează pe el.';
        var tone = !d.enrolled ? 'neutral' : (d.online ? 'success' : 'danger');
        var toggle = function () { var a = self.state.selected.slice(), k = a.indexOf(d.id); if (k >= 0) a.splice(k, 1); else a.push(d.id); self.setState({ selected: a }); };
        return { floor: self.floorOf(d), id: d.id, el: html`<button key=${d.id} type="button" className=${'dev-card nx-glass nx-press ' + (sel ? 'is-sel' : '')} aria-pressed=${sel} onClick=${toggle}>
          <span className="dev-check"><${N.Checkbox} checked=${sel} /></span>
          <${Thumb} t=${t || { bg: '#111' }} len=${true}>
            ${d.online && d.share && !d.share.starting && !(cur && cur.test) ? html`<span className="thumb-state thumb-live"><strong><span className="live-dot"></span>Partajare ecran live</strong>${d.share.laptop} · playlistul revine la final</span>` : null}
            ${d.online && !cur && !(d.share && !d.share.starting) ? html`<span className="thumb-state"><strong>Nu rulează nimic</strong>Ecranul e pornit și așteaptă un playlist.</span>` : null}
            ${!d.online ? html`<span className="thumb-state thumb-off"><strong>${d.enrolled ? 'Ecranul nu răspunde' : 'Neinstalat'}</strong>${d.enrolled ? 'Verifică dacă televizorul și mini PC-ul sunt pornite.' : 'Instalează USAMV Player pe PC ' + String(d.num).padStart(2, '0') + '.'}</span>` : null}
          <//>
          <span className="dev-body">
            <span className="dev-top"><span className="dev-num">PC ${String(d.num).padStart(2, '0')}</span><${N.Pill} tone=${tone} icon=${d.online ? 'check' : 'alert'}>${!d.enrolled ? 'Neinstalat' : (d.online ? 'Conectat' : 'Deconectat')}<//></span>
            <span className="dev-name">${d.name}</span>
            <span className="dev-loc">${d.loc || ' '}</span>
            <span className="dev-now">${nowText}</span>
          </span>
        </button>` };
      });
      var floors = [];
      cards.forEach(function (c) { if (floors.indexOf(c.floor) < 0) floors.push(c.floor); });
      floors.sort(function (a, b) { return a === 'Parter' ? -1 : b === 'Parter' ? 1 : a.localeCompare(b, 'ro', { numeric: true }); });
      var sections = floors.map(function (f) {
        var own = cards.filter(function (c) { return c.floor === f; }), ids = own.map(function (c) { return c.id; });
        var allF = ids.every(function (id) { return S.selected.indexOf(id) >= 0; });
        return html`<section key=${f} className="floor" aria-label=${f}>
          <div className="floor-head"><h2 className="sec-title">${f}<span className="floor-count">${nScreens(ids.length)}</span></h2>
            <button type="button" className="link-btn" onClick=${function () { var a = S.selected.filter(function (id) { return ids.indexOf(id) < 0; }); self.setState({ selected: allF ? a : a.concat(ids) }); }}>${allF ? 'Deselectează ' + f.toLowerCase() : 'Selectează ' + f.toLowerCase()}</button></div>
          <div className="dev-grid">${own.map(function (c) { return c.el; })}</div>
        </section>`;
      });
      return html`<section className="page" aria-label="Ecrane">
        <div className="page-head">
          <div className="head-words"><span className="nx-eyebrow">${eyebrowNow(D.now)}</span><h1 className="h1">Ecrane</h1><p className="lead">Atinge un ecran ca să-l selectezi, apoi alege ce rulează pe el.</p></div>
          <div className="head-actions"><${N.Button} variant="glass" size="lg" onClick=${function () { self.setState({ selected: allSel ? [] : D.devices.map(function (d) { return d.id; }) }); }}>${allSel ? 'Deselectează toate' : 'Selectează toate'}<//></div>
        </div>
        ${D.test && D.test.active ? html`<div className="test-banner"><${N.Alert} tone="warning">Modul test e pornit: fiecare televizor își afișează numele. Playlisturile și programările sunt doar puse pe pauză. <button type="button" className="link-btn" onClick=${function () { self.go('test'); }}>Mergi la Test</button><//></div>` : null}
        <ol className="steps nx-glass" aria-label="Cum funcționează">
          <li><button type="button" className="step nx-press" onClick=${function () { self.go('media'); }}><span className="step-n">1</span>Încarcă imagini sau clipuri</button></li>
          <li><button type="button" className="step nx-press" onClick=${function () { self.openEditor(null); }}><span className="step-n">2</span>Fă un playlist</button></li>
          <li><button type="button" className="step nx-press" onClick=${function () { self.openPlay({ tvs: S.selected.slice() }); }}><span className="step-n">3</span>Alege ecranele</button></li>
          <li><button type="button" className="step nx-press" onClick=${function () { self.go('schedule'); }}><span className="step-n">4</span>Pornește acum sau programează</button></li>
        </ol>
        ${sections}
      </section>`;
    }
    askStopSelected() {
      var self = this, names = this.state.selected.map(function (t) { return self.D(t).name; });
      this.setState({ sheet: { type: 'confirm', act: 'stopTvs', arg: this.state.selected.slice(), title: 'Oprești ' + nScreens(names.length) + '?',
        msg: names.join(', ') + ' nu vor mai afișa nimic și ies din programările care rulează acum.', label: 'Oprește' } });
    }

    /* ---------- Media ---------- */
    toggleSound(m) {
      var self = this, on = !m.sound;
      api('PATCH', '/api/media/' + m.id, { sound: on }).then(function () {
        self.showToast(on ? 'Sunetul clipului ' + q(m.name) + ' e pornit. Playlisturile care îl folosesc se pregătesc din nou; televizoarele continuă între timp.'
          : 'Clipul ' + q(m.name) + ' rulează acum fără sunet. Playlisturile care îl folosesc se pregătesc din nou.');
        self.refresh();
      }).catch(function (x) { self.showToast(x.message); });
    }
    renderMedia() {
      var self = this, S = this.state, D = S.data;
      var all = S.uploads.concat(D.media);
      var list = all.filter(function (m) { return S.mediaFilter === 'all' || m.kind === S.mediaFilter; });
      var cards = list.map(function (m) {
        var used = m.local ? 0 : m.used.length;
        var kind = m.kind === 'video' ? 'Clip video' + (m.len ? ' · ' + fmtLen(m.len) : '') + (m.status === 'ready' && m.has_audio && !m.sound ? ' · fără sunet' : '') + (m.status === 'ready' && m.has_audio === false ? ' · fără pistă audio' : '') : 'Imagine';
        var meta = m.local ? 'Se încarcă… ' + pct(m.progress)
          : (m.status === 'processing' ? kind + ' · se pregătește…' : m.status === 'failed' ? 'Nu am putut citi fișierul' + (m.error ? ': ' + m.error : '') : kind + ' · ' + (used ? 'în ' + nPl(used) : 'nefolosit'));
        return html`<article key=${m.id} className="media-card nx-glass">
          <button type="button" className="thumb-btn" onClick=${function () { if (!m.local) self.setState({ sheet: { type: 'preview', mid: m.id } }); }} aria-label=${'Vezi ' + m.name}>
            <${Thumb} t=${self.thumb(m)} len=${true} full=${true}>${m.local ? html`<span className="thumb-busy">Se încarcă… ${pct(m.progress)}</span>` : null}<//>
          </button>
          <div className="mc-body"><span className="mc-name">${m.name}</span><span className="mc-meta">${meta}</span></div>
          ${m.local ? null : html`<div className="mc-actions">
            <${N.Button} variant="glass" onClick=${function () { self.setState({ sheet: { type: 'rename', mid: m.id, value: m.name, error: '' } }); }}>Redenumește<//>
            ${m.kind === 'video' && m.status === 'ready' && m.has_audio ? html`<${N.Button} variant="glass" aria-pressed=${m.sound} onClick=${function () { self.toggleSound(m); }}>${m.sound ? 'Sunet: pornit' : 'Sunet: oprit'}<//>` : null}
            <${N.Button} variant="outline" onClick=${function () { self.askDeleteMedia(m.id); }}>Șterge<//>
          </div>`}
        </article>`;
      });
      var onFiles = function (e) { if (e.target.files && e.target.files.length) self.addFiles(e.target.files); e.target.value = ''; };
      var mCount = D.media.length;
      return html`<section className="page" aria-label="Media">
        <div className="page-head">
          <div className="head-words"><span className="nx-eyebrow">Biblioteca ta</span><h1 className="h1">Media</h1><p className="lead">Imaginile și clipurile pe care le poți pune în playlisturi.</p></div>
          <div className="head-actions"><${N.Button} variant="accent" size="lg" icon="plus" onClick=${function () { self.fileRef.current && self.fileRef.current.click(); }}>Încarcă fișiere<//></div>
        </div>
        <input id="file-in" className="file-in" type="file" multiple accept="image/*,video/*,.heic,.heif,.mkv,.mov" ref=${this.fileRef} onChange=${onFiles} tabIndex="-1" aria-hidden="true" />
        <div className=${'drop ' + (S.dropOver ? 'is-over' : '')} onDragOver=${function (e) { e.preventDefault(); if (!self.state.dropOver) self.setState({ dropOver: true }); }} onDragLeave=${function () { self.setState({ dropOver: false }); }} onDrop=${function (e) { e.preventDefault(); var f = e.dataTransfer && e.dataTransfer.files; if (f && f.length) self.addFiles(f); else self.setState({ dropOver: false }); }}>
          <span className="drop-icon"><svg className="ico ico-26" viewBox="0 0 24 24" aria-hidden="true"><path d="M12 15V4M7 9l5-5 5 5"></path><path d="M4 15v3a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2v-3"></path></svg></span>
          <span className="drop-title">Trage aici imagini sau clipuri video</span>
          <span className="drop-sub">Le poți trage direct din folderul tău, mai multe deodată.</span>
          <${N.Button} variant="glass" onClick=${function () { self.fileRef.current && self.fileRef.current.click(); }}>Alege din calculator<//>
        </div>
        <div className="toolbar">
          <${N.Segmented} label="Arată" options=${[{ value: 'all', label: 'Toate' }, { value: 'image', label: 'Imagini' }, { value: 'video', label: 'Clipuri' }]} value=${S.mediaFilter} onChange=${function (v) { self.setState({ mediaFilter: v }); }} />
          <span className="mc-meta">${mCount === 1 ? '1 fișier' : mCount + ' fișiere'}</span>
        </div>
        <div className="media-grid">${cards}</div>
        ${!list.length ? html`<div className="empty">Nu ai încă nimic aici. Trage o imagine în chenarul de mai sus.</div>` : null}
      </section>`;
    }

    /* ---------- Playlisturi ---------- */
    renderPlaylists() {
      var self = this, D = this.state.data;
      var cards = D.playlists.map(function (p) {
        var act = p.showing.length, nxt = null;
        D.schedules.forEach(function (s) { if (s.pid === p.id && !s.active && s.next && (!nxt || s.next < nxt)) nxt = s.next; });
        var where = act ? 'Rulează acum pe ' + nScreens(act) : (nxt ? 'Programat · ' + nextLabel(nxt, D.now) : 'Nu rulează pe niciun ecran');
        var r = p.render || {};
        var prep = r.status === 'failed' ? ' · nu a putut fi pregătit' : (r.status === 'queued' || r.status === 'running' ? ' · se pregătește ' + pct(r.progress) : (r.status === 'waiting' ? ' · așteaptă fișierele' : ''));
        var strip = p.items.slice(0, 4).map(function (it, i) { return html`<${Thumb} key=${i} cls="r-10" t=${self.thumb(self.M(it.mid))} />`; });
        return html`<article key=${p.id} className="pl-card nx-glass">
          <div className="strip">${strip}${p.items.length > 4 ? html`<span className="strip-more">+${p.items.length - 4}</span>` : null}</div>
          <div className="pl-words">
            <span className="pl-name">${p.name}</span>
            <span className="pl-meta">${nItems(p.items.length) + ' · o tură durează ' + fmtDur(self.loopLen(p)) + prep}</span>
            <span className="pl-where"><span className="dot" style=${{ background: act ? 'var(--accent)' : (nxt ? 'var(--label-tertiary)' : 'var(--label-quaternary)') }}></span>${where}</span>
          </div>
          <div className="pl-actions">
            <${N.Button} variant="glass" onClick=${function () { self.openEditor(p.id); }}>Modifică<//>
            <${N.Button} variant="white" onClick=${function () { self.openPlay({ pid: p.id }); }}>Pornește pe ecrane<//>
          </div>
        </article>`;
      });
      return html`<section className="page" aria-label="Playlisturi">
        <div className="page-head">
          <div className="head-words"><span className="nx-eyebrow">Ce rulează pe ecrane</span><h1 className="h1">Playlisturi</h1><p className="lead">Un playlist e o listă de imagini și clipuri. Pe ecran se repetă la nesfârșit, în ordinea aleasă de tine.</p></div>
          <div className="head-actions"><${N.Button} variant="accent" size="lg" icon="plus" onClick=${function () { self.openEditor(null); }}>Creează playlist<//></div>
        </div>
        <div className="pl-grid">${cards}</div>
        ${!cards.length ? html`<div className="empty">Nu ai niciun playlist. Apasă „Creează playlist” ca să faci primul.</div>` : null}
      </section>`;
    }

    renderEditor() {
      var self = this, S = this.state, E = S.ed, D = S.data;
      var inIds = E.items.map(function (it) { return it.mid; });
      var total = 0;
      var durOpts = [{ value: '5', label: '5 secunde' }, { value: '8', label: '8 secunde' }, { value: '10', label: '10 secunde' }, { value: '15', label: '15 secunde' }, { value: '20', label: '20 secunde' }, { value: '30', label: '30 secunde' }, { value: '60', label: '1 minut' }];
      var rows = E.items.map(function (it, i) {
        var m = self.M(it.mid) || { name: 'Fișier șters', kind: 'image', status: 'ready' };
        total += m.kind === 'video' ? (m.len || 0) : it.dur;
        var cls = (S.dragIdx === i ? 'is-drag ' : '') + (S.overIdx === i && S.dragIdx !== i ? 'is-over' : '');
        var opts = durOpts.some(function (o) { return o.value === String(it.dur); }) ? durOpts : durOpts.concat([{ value: String(it.dur), label: it.dur + ' secunde' }]);
        return html`<div key=${it.k} className=${'row ' + cls} draggable="true"
            onDragStart=${function (e) { try { e.dataTransfer.effectAllowed = 'move'; e.dataTransfer.setData('text/plain', String(i)); } catch (x) {} self.setState({ dragIdx: i }); }}
            onDragOver=${function (e) { e.preventDefault(); if (self.state.overIdx !== i) self.setState({ overIdx: i }); }}
            onDrop=${function (e) { e.preventDefault(); var from = self.state.dragIdx; self.setState({ dragIdx: null, overIdx: null }); if (from != null) self.moveItem(from, i); }}
            onDragEnd=${function () { self.setState({ dragIdx: null, overIdx: null }); }}>
          <span className="grip" aria-hidden="true"><svg className="ico" viewBox="0 0 24 24"><path d="M9 6h.01M9 12h.01M9 18h.01M15 6h.01M15 12h.01M15 18h.01"></path></svg></span>
          <span className="row-n">${i + 1}</span>
          <${Thumb} cls="r-10 row-thumb" t=${self.thumb(m.id ? m : null)} />
          <span className="row-words"><span className="row-name">${m.name}</span><span className="row-meta">${m.kind === 'video' ? 'Clip video' : 'Imagine · apare'}</span></span>
          ${m.kind !== 'video' ? html`<span className="dur"><${N.Select} aria-label="Cât timp apare pe ecran" options=${opts} value=${String(it.dur)} onChange=${function (e) { var items = self.state.ed.items.slice(); items[i] = Object.assign({}, items[i], { dur: +e.target.value }); self.updEd({ items: items }); }} /></span>` : null}
          ${m.kind === 'video' ? html`<span className="dur-fixed">${fmtLen(m.len)} (tot clipul)</span>` : null}
          <span className="row-btns">
            <button type="button" className="mini-btn nx-press" aria-label="Mută mai sus" disabled=${i === 0} onClick=${function () { self.moveItem(i, i - 1); }}><svg className="ico" viewBox="0 0 24 24" aria-hidden="true"><path d="m6 15 6-6 6 6"></path></svg></button>
            <button type="button" className="mini-btn nx-press" aria-label="Mută mai jos" disabled=${i === E.items.length - 1} onClick=${function () { self.moveItem(i, i + 1); }}><svg className="ico" viewBox="0 0 24 24" aria-hidden="true"><path d="m6 9 6 6 6-6"></path></svg></button>
            <button type="button" className="mini-btn nx-press" aria-label="Scoate din playlist" onClick=${function () { var items = self.state.ed.items.slice(); items.splice(i, 1); self.updEd({ items: items }); }}><svg className="ico" viewBox="0 0 24 24" aria-hidden="true"><path d="M6 6l12 12M18 6 6 18"></path></svg></button>
          </span>
        </div>`;
      });
      var picks = D.media.filter(function (m) { return m.status !== 'failed'; }).map(function (m) {
        var isIn = inIds.indexOf(m.id) >= 0;
        return html`<button key=${m.id} type="button" className="pick nx-press" onClick=${function () { self.updEd({ items: self.state.ed.items.concat([{ k: uid('i'), mid: m.id, dur: 10 }]), err: '' }); }}>
          <${Thumb} cls="r-12" t=${self.thumb(m)} len=${true} />
          <span className="pick-name">${m.name}</span>
          ${!isIn ? html`<span className="pick-add"><svg className="ico" viewBox="0 0 24 24" aria-hidden="true"><path d="M12 5v14M5 12h14"></path></svg>Adaugă</span>` : html`<span className="pick-add pick-in"><svg className="ico" viewBox="0 0 24 24" aria-hidden="true"><path d="m5 12.5 4.5 4.5L19 7.5"></path></svg>Adăugat · încă o dată</span>`}
        </button>`;
      });
      var askDelete = function () {
        var p = self.P(E.id), n = D.schedules.filter(function (s) { return s.pid === E.id; }).length;
        self.setState({ sheet: { type: 'confirm', act: 'delPl', arg: E.id, title: 'Ștergi ' + q(p.name) + '?',
          msg: n ? 'Se anulează și ' + (n === 1 ? 'programarea lui' : 'cele ' + n + ' programări ale lui') + '. Imaginile și clipurile rămân în Media.' : 'Imaginile și clipurile rămân în Media.', label: 'Șterge playlistul' } });
      };
      return html`<section className="page" aria-label="Playlist">
        <div className="back-row"><button type="button" className="back-btn nx-press" onClick=${function () { self.go('playlists'); }}><svg className="ico" viewBox="0 0 24 24" aria-hidden="true"><path d="M15 5l-7 7 7 7"></path></svg>Playlisturi</button></div>
        <div className="page-head"><div className="head-words"><span className="nx-eyebrow">${E.id ? 'Modifici playlistul' : 'Playlist nou'}</span><h1 className="h1">${E.name.trim() || 'Playlist nou'}</h1></div></div>
        <div className="ed-name"><${N.Field} label="Numele playlistului"><${N.Input} value=${E.name} onChange=${function (e) { self.updEd({ name: e.target.value, err: '' }); }} placeholder="De exemplu: Hol principal – zilnic" /><//></div>
        <div className="ed-cols">
          <div className="ed-left">
            <${N.Panel} title="Ordinea de redare" aside=${rows.length ? nItems(rows.length) + ' · o tură durează ' + fmtDur(total) : 'Gol'} padded=${true}>
              <div className="loop-note"><svg className="ico" viewBox="0 0 24 24" aria-hidden="true"><path d="M17 2.5 20.5 6 17 9.5"></path><path d="M3.5 11V9a3 3 0 0 1 3-3h14M7 21.5 3.5 18 7 14.5"></path><path d="M20.5 13v2a3 3 0 0 1-3 3h-14"></path></svg>După ultimul element, playlistul o ia automat de la capăt. Trage rândurile ca să schimbi ordinea.</div>
              <div className="rows">${rows}</div>
              ${!rows.length ? html`<div className="empty">Playlistul e gol. Alege imagini sau clipuri din bibliotecă.</div>` : null}
            <//>
          </div>
          <div className="ed-right">
            <${N.Panel} title="Adaugă din bibliotecă" aside="Atinge ca să adaugi" padded=${true}>
              <div className="pick-grid">${picks}</div>
              ${!picks.length ? html`<div className="empty">Biblioteca e goală. Încarcă întâi imagini sau clipuri în Media.</div>` : null}
            <//>
          </div>
        </div>
        ${E.err ? html`<${N.Alert} tone="danger">${E.err}<//>` : null}
        <div className="ed-foot">
          ${E.id ? html`<${N.Button} variant="outline" size="lg" onClick=${askDelete}>Șterge playlistul<//>` : null}
          <span className="grow"></span>
          <${N.Button} variant="glass" size="lg" disabled=${S.busy} onClick=${function () { self.saveEditorInner().then(function (r) { if (r) { self.setState({ view: 'playlists' }); self.showToast('Playlist salvat: ' + q(r.name) + '. Se pregătește pentru ecrane.'); } }); }}>Salvează<//>
          <${N.Button} variant="accent" size="lg" icon="arrow-right" disabled=${S.busy} onClick=${function () { self.saveEditorInner().then(function (r) { if (r) { self.setState({ view: 'playlists' }); self.openPlay({ pid: r.id }); } }); }}>Salvează și alege ecranele<//>
        </div>
      </section>`;
    }

    /* ---------- Programări ---------- */
    schCard(s, upcoming) {
      var self = this, D = this.state.data, pl = this.P(s.pid), first = pl && pl.items.length ? this.M(pl.items[0].mid) : null;
      var when = s.mode === 'now' ? 'Rulează continuu, până îl oprești' : daysLabel(s.days) + ' · ' + s.start + '–' + s.end;
      var range = s.mode === 'now' ? 'Pornit cu „Pornește acum”, fără program' : (s.to ? 'Din ' + shortDate(s.from) + ' până ' + shortDate(s.to) : 'Din ' + shortDate(s.from) + ', fără dată de final');
      var name = pl ? pl.name : 'Playlist șters';
      var edit = function () { self.openPlay({ pid: s.pid, tvs: s.tvs.slice(), mode: s.mode, from: s.from || isoOf(D.now), to: s.to || '', days: s.days && s.days.length ? s.days.slice() : [1, 2, 3, 4, 5], start: s.start || '08:00', end: s.end || '18:00', editId: s.id }); };
      var cancel = function () {
        var on = s.active;
        self.setState({ sheet: { type: 'confirm', act: 'cancelSch', arg: s,
          title: on ? 'Oprești ' + q(name) + '?' : 'Anulezi programarea?',
          msg: on ? q(name) + ' nu va mai rula pe ' + nScreens(s.tvs.length) + '. Ecranele revin la ce aveau înainte sau rămân libere.' : q(name) + ' nu va mai porni pe ' + nScreens(s.tvs.length) + '.',
          label: on ? 'Oprește' : 'Anulează programarea', done: (on ? 'Oprit: ' : 'Programare anulată: ') + q(name) + ' · ' + nScreens(s.tvs.length) + '.' } });
      };
      var tvs = s.tvs.map(function (t) { var d = self.D(t); return d ? html`<${N.MetaChip} key=${t} dot=${d.online ? 'var(--accent)' : 'var(--danger)'}>${d.online ? d.name : d.name + ' · deconectat'}<//>` : null; });
      return html`<article key=${s.id} className="sch-card nx-glass">
        <div className="sch-main">
          <${Thumb} cls="r-12 sch-thumb" t=${this.thumb(first)} />
          <div className="sch-words">
            <div className="sch-name-row"><span className="sch-name">${name}</span>${upcoming && s.next ? html`<${N.Pill} tone="neutral">Începe ${nextLabel(s.next, D.now)}<//>` : null}</div>
            <span className="sch-when">${when}</span>
            <span className="sch-range">${range}</span>
            <div className="sch-tvs">${tvs}</div>
          </div>
        </div>
        <div className="sch-actions">
          <${N.Button} variant="glass" onClick=${edit}>Modifică<//>
          <${N.Button} variant="outline" onClick=${cancel}>${upcoming ? 'Anulează' : 'Oprește'}<//>
        </div>
      </article>`;
    }
    renderSchedule() {
      var self = this, D = this.state.data;
      var active = D.schedules.filter(function (s) { return s.active; });
      var upcoming = D.schedules.filter(function (s) { return !s.active && s.next; }).sort(function (a, b) { return a.next - b.next; });
      return html`<section className="page" aria-label="Programări">
        <div className="page-head">
          <div className="head-words"><span className="nx-eyebrow">${eyebrowNow(D.now)}</span><h1 className="h1">Programări</h1><p className="lead">Ce rulează acum și ce urmează. Poți modifica sau opri oricând.</p></div>
          <div className="head-actions"><${N.Button} variant="accent" size="lg" icon="plus" onClick=${function () { self.openPlay({ mode: 'schedule' }); }}>Programează un playlist<//></div>
        </div>
        <h2 className="sec-title">Rulează acum <${N.Pill} tone="success" icon="check">${active.length === 1 ? '1 playlist' : active.length + ' playlisturi'}<//></h2>
        <div className="sch-list">${active.map(function (s) { return self.schCard(s, false); })}</div>
        ${!active.length ? html`<div className="empty">Nimic nu rulează acum.</div>` : null}
        <h2 className="sec-title">Urmează</h2>
        <div className="sch-list">${upcoming.map(function (s) { return self.schCard(s, true); })}</div>
        ${!upcoming.length ? html`<div className="empty">Nu ai nimic programat pentru zilele următoare.</div>` : null}
      </section>`;
    }

    /* ---------- Test ---------- */
    stopTest() {
      var self = this;
      this.setState({ busy: true });
      api('POST', '/api/test/stop', {}).then(function () {
        self.setState({ busy: false }); self.showToast('Testul s-a oprit. Ecranele revin la playlisturile și programările lor.'); self.refresh();
      }).catch(function (x) { self.setState({ busy: false }); self.showToast(x.message); });
    }
    saveNames() {
      var self = this, E = this.state.testEdit;
      for (var k in E.names) if (!String(E.names[k] || '').trim()) return this.setState({ testEdit: Object.assign({}, E, { err: 'Fiecare ecran are nevoie de un nume.', bad: k }) });
      this.setState({ busy: true });
      api('POST', '/api/devices/names', { names: E.names }).then(function (j) {
        self.setState({ busy: false, testEdit: null });
        self.showToast(j.changed && j.changed.length ? (j.changed.length === 1 ? '1 ecran redenumit.' : j.changed.length + ' ecrane redenumite.') + ' Numele noi apar peste tot în câteva secunde.' : 'Nicio schimbare.');
        self.refresh();
      }).catch(function (x) { self.setState({ busy: false, testEdit: Object.assign({}, E, { err: x.message }) }); });
    }
    renderTest() {
      var self = this, S = this.state, D = S.data, T = D.test || {}, on = !!T.active;
      var online = D.devices.filter(function (d) { return d.online; }).length;
      var E = S.testEdit;
      var askStart = function () {
        self.setState({ sheet: { type: 'confirm', act: 'testStart', title: 'Pornești testul?',
          msg: 'Toate cele 14 televizoare vor afișa doar numele lor, pe fundal negru. Ce rulează acum (playlisturi și programări) se întrerupe temporar și pornește din nou, exact cum era, când oprești testul. Nimic nu se șterge.',
          label: 'Pornește testul' } });
      };
      var grid = D.devices.map(function (d) {
        var pc = 'PC ' + String(d.num).padStart(2, '0');
        var t = d.id_img ? { bg: '#000', isImgSrc: true, src: d.id_img } : { bg: '#000', noSrc: true, title: 'Se pregătește…' };
        var text = !on ? (d.id_ready ? 'Identificare pregătită' : 'Identificarea se pregătește…')
          : (!d.enrolled ? 'Player-ul nu e instalat încă.' : (d.online ? 'Afișează identificarea acum' : 'O primește imediat ce se conectează'));
        return html`<article key=${d.id} className="dev-card nx-glass test-card">
          <${Thumb} t=${t} alt=${d.name} />
          <span className="dev-body">
            <span className="dev-top"><span className="dev-num">${pc}</span><${N.Pill} tone=${!d.enrolled ? 'neutral' : (d.online ? 'success' : 'danger')} icon=${d.online ? 'check' : 'alert'}>${!d.enrolled ? 'Neinstalat' : (d.online ? 'Conectat' : 'Deconectat')}<//></span>
            <span className="dev-name">${d.name}</span>
            <span className="dev-now">${text}</span>
          </span>
        </article>`;
      });
      var editRows = E ? D.devices.map(function (d) {
        var pc = 'PC ' + String(d.num).padStart(2, '0');
        return html`<div key=${d.id} className="test-edit-row">
          <span className="test-edit-id"><span className="dev-num">${pc}</span><${N.Pill} tone=${!d.enrolled ? 'neutral' : (d.online ? 'success' : 'danger')} icon=${d.online ? 'check' : 'alert'}>${!d.enrolled ? 'Neinstalat' : (d.online ? 'Conectat' : 'Deconectat')}<//></span>
          <${N.Field} label=${'Numele pentru ' + pc} error=${E.bad === d.id ? 'Scrie un nume.' : undefined}>
            <${N.Input} value=${E.names[d.id]} maxLength=${40} placeholder=${'de exemplu: Sala 9'} onChange=${function (e) { var n = Object.assign({}, self.state.testEdit.names); n[d.id] = e.target.value; self.setState({ testEdit: Object.assign({}, self.state.testEdit, { names: n, err: '', bad: null }) }); }} />
          <//>
        </div>`;
      }) : null;
      return html`<section className="page" aria-label="Test">
        <div className="page-head">
          <div className="head-words"><span className="nx-eyebrow">Identificare ecrane</span><h1 className="h1">Test</h1><p className="lead">Pornește testul ca fiecare televizor să-și afișeze numele. Așa afli, mergând prin clădire, care ecran e care.</p></div>
          <div className="head-actions">${E ? null : html`<${N.Button} variant="glass" size="lg" onClick=${function () { var n = {}; D.devices.forEach(function (d) { n[d.id] = d.name; }); self.setState({ testEdit: { names: n, err: '', bad: null } }); }}>Editează ecranele<//>`}</div>
        </div>
        <div className="test-status nx-glass">
          <div className="test-status-words">
            <${N.Pill} tone=${on ? 'warning' : 'neutral'} large=${true} icon=${on ? 'alert' : undefined}>${on ? 'Testul rulează' : 'Testul e oprit'}<//>
            <span className="test-count"><strong>${online}</strong> din 14 conectate</span>
            <span className="test-note">${on ? 'Pornit' + (T.started_at ? ' la ' + hmOf(T.started_at) : '') + (T.by ? ' de ' + T.by : '') + '. Playlisturile și programările sunt doar puse pe pauză.' : 'Playlisturile și programările rulează normal.'}</span>
          </div>
          ${on ? html`<${N.Button} variant="white" size="xl" disabled=${S.busy} onClick=${function () { self.stopTest(); }}>Oprește testul<//>`
               : html`<${N.Button} variant="accent" size="xl" disabled=${S.busy} onClick=${askStart}>Pornește testul<//>`}
        </div>
        ${E ? html`<${N.Panel} title="Numele ecranelor" aside="Numele apar peste tot în panou" padded=${true}>
            <p className="ps-hint">Schimbi doar numele afișat. Playlisturile, programările și player-ul de pe mini PC rămân neschimbate.</p>
            <div className="test-edit-grid">${editRows}</div>
            ${E.err ? html`<${N.Alert} tone="danger">${E.err}<//>` : null}
            <div className="test-edit-foot">
              <${N.Button} variant="outline" size="lg" onClick=${function () { self.setState({ testEdit: null }); }}>Renunță<//>
              <${N.Button} variant="accent" size="lg" disabled=${S.busy} onClick=${function () { self.saveNames(); }}>Salvează<//>
            </div>
          <//>` : html`<div className="dev-grid">${grid}</div>`}
      </section>`;
    }

    /* ---------- Sheets ---------- */
    renderPlaySheet() {
      var self = this, S = this.state, D = S.data, sh = S.sheet;
      var plSel = this.P(sh.pid);
      var allOn = sh.tvs.length === D.devices.length;
      var range = sh.to ? 'între ' + shortDate(sh.from) + ' și ' + shortDate(sh.to) : 'începând de ' + shortDate(sh.from);
      var tiles = D.devices.map(function (d) {
        var on = sh.tvs.indexOf(d.id) >= 0;
        var toggle = function () { var a = self.state.sheet.tvs.slice(), k = a.indexOf(d.id); if (k >= 0) a.splice(k, 1); else a.push(d.id); self.updSheet({ tvs: a }); };
        return html`<button key=${d.id} type="button" className=${'tv-tile nx-press ' + (on ? 'is-on' : '')} aria-pressed=${on} onClick=${toggle}>
          <${N.Checkbox} checked=${on} />
          <span className="tv-words"><span className="tv-name">PC ${String(d.num).padStart(2, '0')} · ${d.name}</span><span className=${'tv-loc ' + (d.online ? '' : 'is-off')}>${d.online ? (d.loc || 'Conectat') : 'Deconectat · pornește când revine'}</span></span>
        </button>`;
      });
      var summary = !sh.tvs.length ? 'Alege cel puțin un ecran de mai sus.'
        : (sh.mode === 'now' ? q(plSel ? plSel.name : '') + ' va porni acum pe ' + nScreens(sh.tvs.length) + ' și se va repeta până îl oprești.'
          : q(plSel ? plSel.name : '') + ' va rula pe ' + nScreens(sh.tvs.length) + ', ' + (sh.days.length ? daysLabel(sh.days) : 'în nicio zi') + ', ' + sh.start + '–' + sh.end + ', ' + range + '.');
      var conflictText = sh.conflicts && sh.conflicts.length ? 'Se suprapune cu ' + sh.conflicts.map(function (c) {
        return q(c.name) + ' (' + daysLabel(c.days) + ', ' + c.start + '–' + c.end + ', pe ' + c.tvs.map(function (t) { var d = self.D(t); return d ? 'PC ' + String(d.num).padStart(2, '0') : t; }).join(', ') + ')';
      }).join('; ') + '. În intervalul comun, pe ecran apare programarea care a pornit cel mai recent. Apasă din nou ca să salvezi.' : '';
      return html`<${N.Sheet} title=${sh.editId ? 'Modifică programarea' : 'Pornește pe ecrane'} eyebrow=${sh.editId ? 'Programare' : 'Pasul final'} onClose=${function () { self.setState({ sheet: null }); }}>
        <div className="ps">
          ${D.playlists.length ? html`<${N.Field} label="Ce playlist rulează"><${N.Select} options=${D.playlists.map(function (p) { return { value: p.id, label: p.name }; })} value=${sh.pid} onChange=${function (e) { self.updSheet({ pid: e.target.value }); }} /><//>`
            : html`<${N.Alert} tone="warning">Nu ai încă niciun playlist. Fă unul în „Playlisturi”.<//>`}
          <div className="ps-sec">
            <div className="ps-sec-head"><span className="nx-field-label">Pe ce ecrane</span><button type="button" className="link-btn" onClick=${function () { self.updSheet({ tvs: allOn ? [] : D.devices.map(function (d) { return d.id; }) }); }}>${allOn ? 'Deselectează toate' : 'Selectează toate'}</button></div>
            <div className="tv-pick">${tiles}</div>
          </div>
          <div className="ps-sec">
            <span className="nx-field-label">Când</span>
            <${N.Segmented} label="Când rulează" options=${[{ value: 'now', label: 'Pornește acum' }, { value: 'schedule', label: 'Programează' }]} value=${sh.mode} onChange=${function (v) { self.updSheet({ mode: v }); }} />
            <p className="ps-hint">${sh.mode === 'now' ? 'Pornește imediat și se repetă până îl oprești.' : 'Alege zilele și orele. În afara lor, ecranul revine la ce rula înainte.'}</p>
          </div>
          ${sh.mode === 'schedule' ? html`
            <div className="ps-sec"><div className="two">
              <${N.Field} label="Din data"><${N.Input} type="date" value=${sh.from} onChange=${function (e) { self.updSheet({ from: e.target.value }); }} /><//>
              <${N.Field} label="Până la data (opțional)"><${N.Input} type="date" value=${sh.to} onChange=${function (e) { self.updSheet({ to: e.target.value }); }} /><//>
            </div></div>
            <div className="ps-sec">
              <div className="ps-sec-head"><span className="nx-field-label">În zilele</span><span className="presets"><button type="button" className="link-btn" onClick=${function () { self.updSheet({ days: [1, 2, 3, 4, 5] }); }}>Luni–Vineri</button><button type="button" className="link-btn" onClick=${function () { self.updSheet({ days: [1, 2, 3, 4, 5, 6, 7] }); }}>Toate zilele</button></span></div>
              <div className="days">${DAYS.map(function (w) { var on = sh.days.indexOf(w.n) >= 0; return html`<button key=${w.n} type="button" className="day nx-press" aria-pressed=${on} aria-label=${w.l} onClick=${function () { var a = self.state.sheet.days.slice(), k = a.indexOf(w.n); if (k >= 0) a.splice(k, 1); else a.push(w.n); self.updSheet({ days: a }); }}>${w.s}</button>`; })}</div>
            </div>
            <div className="ps-sec"><div className="two">
              <${N.Field} label="De la ora"><${N.Input} type="time" value=${sh.start} onChange=${function (e) { self.updSheet({ start: e.target.value }); }} /><//>
              <${N.Field} label="Până la ora"><${N.Input} type="time" value=${sh.end} onChange=${function (e) { self.updSheet({ end: e.target.value }); }} /><//>
            </div></div>` : null}
          <div className="ps-summary">${summary}</div>
          ${conflictText ? html`<${N.Alert} tone="warning">${conflictText}<//>` : null}
          ${sh.error ? html`<${N.Alert} tone="danger">${sh.error}<//>` : null}
          <div className="ps-foot">
            <${N.Button} variant="outline" size="lg" onClick=${function () { self.setState({ sheet: null }); }}>Renunță<//>
            <${N.Button} variant="accent" size="lg" disabled=${S.busy} onClick=${function () { self.submitPlay(); }}>${conflictText ? 'Salvează oricum' : (sh.mode === 'now' ? 'Pornește acum' : (sh.editId ? 'Salvează modificările' : 'Salvează programarea'))}<//>
          </div>
        </div>
      <//>`;
    }
    renderPreview() {
      var self = this, sh = this.state.sheet, pm = this.M(sh.mid);
      if (!pm) return null;
      var used = this.playlistsUsing(pm.id).map(function (p) { return q(p.name); });
      var t = this.thumb(pm);
      var isVid = pm.kind === 'video' && pm.status === 'ready';
      if (pm.kind === 'image' && pm.status === 'ready') t = Object.assign({}, t, { src: '/media/' + pm.id + '/view.jpg?v=' + pm.v });
      return html`<${N.Sheet} title=${pm.name} eyebrow=${pm.kind === 'video' ? 'Clip video · ' + fmtLen(pm.len) : 'Imagine'} onClose=${function () { self.setState({ sheet: null }); }}>
        <div className="pv">
          ${isVid ? html`<video className="pv-video" src=${'/media/' + pm.id + '/original'} poster=${'/media/' + pm.id + '/view.jpg?v=' + pm.v} muted=${!pm.sound} controls preload="none"></video>` : html`<${Thumb} cls="r-16" t=${t} len=${true} full=${true} alt=${pm.name} />`}
          <span className="pv-meta">${used.length ? 'Folosit în ' + used.join(', ') + '.' : 'Nu e folosit încă în niciun playlist.'}</span>
          <div className="ps-foot">
            <${N.Button} variant="outline" size="lg" onClick=${function () { self.askDeleteMedia(pm.id); }}>Șterge<//>
            <${N.Button} variant="white" size="lg" onClick=${function () { self.setState({ sheet: { type: 'rename', mid: pm.id, value: pm.name, error: '' } }); }}>Redenumește<//>
          </div>
        </div>
      <//>`;
    }
    renderRename() {
      var self = this, sh = this.state.sheet;
      return html`<${N.Sheet} title="Redenumește" eyebrow="Media" onClose=${function () { self.setState({ sheet: null }); }}>
        <div className="ps">
          <${N.Field} label="Nume nou" error=${sh.error || undefined}><${N.Input} value=${sh.value} onChange=${function (e) { self.setState({ sheet: Object.assign({}, self.state.sheet, { value: e.target.value, error: '' }) }); }} /><//>
          <div className="ps-foot">
            <${N.Button} variant="outline" size="lg" onClick=${function () { self.setState({ sheet: null }); }}>Renunță<//>
            <${N.Button} variant="accent" size="lg" onClick=${function () { self.renameMedia(); }}>Salvează numele<//>
          </div>
        </div>
      <//>`;
    }
    renderConfirm() {
      var self = this, sh = this.state.sheet;
      return html`<${N.Sheet} title=${sh.title} eyebrow="Confirmă" onClose=${function () { self.setState({ sheet: null }); }}>
        <div className="ps">
          <p className="msg">${sh.msg}</p>
          <div className="ps-foot">
            <${N.Button} variant="outline" size="lg" onClick=${function () { self.setState({ sheet: null }); }}>Renunță<//>
            <${N.Button} variant="white" size="lg" disabled=${this.state.busy} onClick=${function () { self.doConfirm(); }}>${sh.label}<//>
          </div>
        </div>
      <//>`;
    }
  }

  /* ======================================================================= */
  /* Administrare: technical monitoring, devices, enrollment, output settings */
  function fmtBytes(b) { if (!b) return '0'; var u = ['B', 'KB', 'MB', 'GB', 'TB'], i = 0; while (b >= 1024 && i < 4) { b /= 1024; i++; } return b.toFixed(i > 1 ? 1 : 0) + ' ' + u[i]; }
  function ago(ts, now) { if (!ts) return 'niciodată'; var s = Math.max(0, Math.round(now - ts)); if (s < 60) return 'acum ' + s + ' s'; if (s < 3600) return 'acum ' + Math.round(s / 60) + ' min'; if (s < 86400) return 'acum ' + Math.round(s / 3600) + ' h'; return isoOf(ts) + ' ' + hmOf(ts); }
  function Spark(p) {
    var v = p.values || [], max = p.max || Math.max.apply(null, v.concat([1])), w = 220, hh = 40;
    var pts = v.map(function (x, i) { return (v.length < 2 ? 0 : i / (v.length - 1) * w).toFixed(1) + ',' + (hh - Math.min(1, x / max) * (hh - 2) - 1).toFixed(1); }).join(' ');
    return html`<svg className="adm-spark" viewBox=${'0 0 ' + w + ' ' + hh} preserveAspectRatio="none" aria-hidden="true"><polyline points=${pts} fill="none" stroke="var(--accent)" strokeWidth="1.6" vectorEffect="non-scaling-stroke" /></svg>`;
  }
  function LivePreview(p) {
    var ref = React.useRef(null);
    React.useEffect(function () {
      var v = ref.current, hls = null, src = '/hls/' + p.dev + '/live.m3u8';
      if (window.Hls && window.Hls.isSupported()) { hls = new window.Hls({ liveSyncDurationCount: 3 }); hls.loadSource(src); hls.attachMedia(v); }
      else if (v.canPlayType('application/vnd.apple.mpegurl')) v.src = src;
      return function () { if (hls) hls.destroy(); };
    }, [p.dev]);
    return html`<video ref=${ref} className="pv-video" muted autoPlay playsInline controls></video>`;
  }
  function loadHls() {
    return new Promise(function (res) {
      if (window.Hls) return res();
      var s = document.createElement('script'); s.src = '/assets/vendor/hls.light.min.js'; s.onload = res; s.onerror = res; document.body.appendChild(s);
    });
  }

  /* ---------- Partajare ecran (laptopuri profesori): previzualizări live + istoric ---------- */
  var fDT = new Intl.DateTimeFormat('ro-RO', { timeZone: TZ, day: '2-digit', month: '2-digit', year: 'numeric', hour: '2-digit', minute: '2-digit', second: '2-digit', hour12: false });
  var fT = new Intl.DateTimeFormat('ro-RO', { timeZone: TZ, hour: '2-digit', minute: '2-digit', second: '2-digit', hour12: false });
  var fDay = new Intl.DateTimeFormat('ro-RO', { timeZone: TZ, weekday: 'long', day: 'numeric', month: 'long', year: 'numeric' });
  function tOf(ts) { return ts ? fT.format(new Date(ts * 1000)) : '—'; }
  function dtOf(ts) { return ts ? fDT.format(new Date(ts * 1000)).replace(',', '') : '—'; }
  function hms(s) { s = Math.max(0, Math.round(s || 0)); var hh = Math.floor(s / 3600), m = Math.floor(s % 3600 / 60), x = s % 60; return (hh ? hh + ' h ' : '') + (hh || m ? m + ' min ' : '') + (hh ? '' : x + ' s'); }
  function nTvs(n) { return n === 1 ? '1 televizor' : n + ' televizoare'; }
  var HEALTH = { good: ['success', 'Bună'], fair: ['warning', 'Acceptabilă'], poor: ['danger', 'Slabă'], connecting: ['neutral', 'Se conectează'] };

  // WHEP: receive the professor's incoming stream from the server (nothing is re-encoded)
  function whepOpen(sid) {
    var pc = new RTCPeerConnection({ bundlePolicy: 'max-bundle' }), stream = new MediaStream(), loc = null, closed = false;
    pc.addTransceiver('video', { direction: 'recvonly' });
    pc.addTransceiver('audio', { direction: 'recvonly' });
    pc.ontrack = function (e) { stream.addTrack(e.track); };
    var close = function () {
      if (closed) return; closed = true;
      try { pc.close(); } catch (e) { /* */ }
      if (loc) fetch(loc, { method: 'DELETE', headers: { 'X-USAMV': '1' }, credentials: 'same-origin' }).catch(function () {});
    };
    var ready = pc.createOffer().then(function (o) { return pc.setLocalDescription(o); }).then(function () {
      return new Promise(function (res) { if (pc.iceGatheringState === 'complete') return res(); var t = setTimeout(res, 1500); pc.addEventListener('icegatheringstatechange', function () { if (pc.iceGatheringState === 'complete') { clearTimeout(t); res(); } }); });
    }).then(function () {
      return fetch('/api/admin/share/' + sid + '/whep', { method: 'POST', credentials: 'same-origin', headers: { 'Content-Type': 'application/sdp', 'X-USAMV': '1' }, body: pc.localDescription.sdp });
    }).then(function (r) {
      if (r.status !== 201) throw new Error('preview ' + r.status);
      loc = r.headers.get('Location');
      return r.text();
    }).then(function (sdp) { if (closed) throw new Error('closed'); return pc.setRemoteDescription({ type: 'answer', sdp: sdp }); })
      .then(function () { return stream; });
    return { ready: ready, close: close, pc: pc, stream: stream };
  }

  // One preview per session; connects only while visible on screen, released when hidden/left
  function SharePreview(p) {
    var box = React.useRef(null), vid = React.useRef(null), conn = React.useRef(null);
    var st = React.useState('idle'), status = st[0], setStatus = st[1];
    React.useEffect(function () {
      var visible = false;
      var stop = function () { if (conn.current) { conn.current.close(); conn.current = null; } if (vid.current) vid.current.srcObject = null; setStatus('idle'); if (p.onStream) p.onStream(null); };
      var start = function () {
        if (conn.current || document.hidden || !visible) return;
        var c = conn.current = whepOpen(p.sid);
        setStatus('loading');
        c.ready.then(function (s) { if (conn.current !== c) return; if (vid.current) vid.current.srcObject = s; setStatus('on'); if (p.onStream) p.onStream(s); })
          .catch(function () { if (conn.current === c) { c.close(); conn.current = null; setStatus('error'); } });
      };
      var io = new IntersectionObserver(function (es) { visible = es[0].isIntersecting; if (visible) start(); else stop(); }, { threshold: 0.15 });
      io.observe(box.current);
      var vis = function () { if (document.hidden) stop(); else start(); };
      document.addEventListener('visibilitychange', vis);
      return function () { io.disconnect(); document.removeEventListener('visibilitychange', vis); stop(); };
    }, [p.sid]);
    return html`<button type="button" ref=${box} className="sh-prev nx-press" onClick=${p.onOpen} aria-label="Mărește previzualizarea">
      <video ref=${vid} muted autoPlay playsInline></video>
      ${status !== 'on' ? html`<span className="sh-prev-state">${status === 'error' ? 'Previzualizarea nu e disponibilă' : 'Se încarcă previzualizarea…'}</span>` : null}
      <span className="sh-prev-zoom"><${N.Icon} name="eye" size=${14} />Mărește</span>
    </button>`;
  }

  function BigPreview(p) {
    var vid = React.useRef(null), own = React.useRef(null);
    var mu = React.useState(true), muted = mu[0], setMuted = mu[1];
    React.useEffect(function () {
      if (p.stream) { vid.current.srcObject = p.stream; return function () {}; }
      var c = own.current = whepOpen(p.sid);    // the small preview was not loaded: open one now
      c.ready.then(function (s) { if (vid.current) vid.current.srcObject = s; }).catch(function () {});
      return function () { c.close(); };
    }, [p.sid]);
    return html`<div className="pv"><video ref=${vid} className="pv-video" muted=${muted} autoPlay playsInline controls></video>
      <div className="adm-actions"><${N.Button} variant="glass" size="sm" onClick=${function () { setMuted(!muted); }}>${muted ? 'Pornește sunetul' : 'Oprește sunetul'}<//><span className="pv-meta">Imaginea primită de televizoare, în timp real. Sunetul e oprit implicit.</span></div></div>`;
  }

  class LiveShares extends React.Component {
    constructor(p) { super(p); this.state = { d: null, err: '' }; this.streams = {}; }
    componentDidMount() { var self = this; this.load(); this.t = setInterval(function () { if (!document.hidden) self.load(); }, 2000); }
    componentWillUnmount() { clearInterval(this.t); }
    load() { var self = this; api('GET', '/api/admin/share/live').then(function (d) { self.setState({ d: d, err: '' }); }).catch(function (e) { if (!self.props.admin.locked(e)) self.setState({ err: e.message }); }); }
    stop(s) {
      var self = this, app = this.props.app;
      if (!window.confirm('Oprești partajarea de pe ' + s.laptop + '? Televizoarele revin imediat la programul lor, iar profesorul vede un mesaj.')) return;
      api('POST', '/api/admin/share/' + s.id + '/stop', {}).then(function () { app.showToast('Partajare oprită. Televizoarele revin la programul lor.'); self.load(); app.refresh(); }).catch(function (e) { app.showToast(e.message); });
    }
    enlarge(s) {
      var self = this, app = this.props.app;
      api('POST', '/api/admin/share/' + s.id + '/preview', {}).catch(function () {});
      app.setState({ sheet: { type: 'admin', render: function () {
        return html`<${N.Sheet} title=${s.laptop + ' · ' + nTvs(s.devices.length)} eyebrow="Partajare live" onClose=${function () { app.setState({ sheet: null }); }}>
          <${BigPreview} sid=${s.id} stream=${self.streams[s.id]} />
        <//>`; } } });
    }
    render() {
      var self = this, d = this.state.d;
      if (!d) return html`<div className="empty">${this.state.err || 'Se încarcă…'}</div>`;
      var head = d.mtx_ok === false ? html`<${N.Alert} tone="danger">Serverul video pentru partajare (MediaMTX) nu răspunde: ${d.mtx_err}<//>` : null;
      if (!d.sessions.length) return html`<div>${head}<div className="empty">Niciun profesor nu partajează acum. Previzualizările apar aici doar cât timp un laptop transmite.</div></div>`;
      return html`<div>${head}<div className="sh-grid">${d.sessions.map(function (s) {
        var hl = HEALTH[s.health] || HEALTH.connecting;
        return html`<div key=${s.id} className="sh-card nx-glass">
          <${SharePreview} sid=${s.id} onOpen=${function () { self.enlarge(s); }} onStream=${function (st) { self.streams[s.id] = st; }} />
          <div className="sh-body">
            <div className="sh-top"><strong className="sh-name">${s.laptop}</strong><${N.Pill} tone=${s.status === 'live' ? 'success' : 'neutral'} icon=${s.status === 'live' ? 'check' : 'clock'}>${s.status === 'live' ? 'Live' : 'Pornește'}<//></div>
            <span className="adm-sub">${s.hostname || ''}${s.user ? ' · ' + s.user : ''} · sesiune ${s.id}</span>
            <div className="sh-kv">
              <span>Început</span><strong>${tOf(s.started || s.created)}</strong>
              <span>Durată</span><strong>${hms(s.duration_s)}</strong>
              <span>Televizoare</span><strong>${s.connected} / ${s.devices.length} conectate</strong>
              <span>Imagine</span><strong>${s.width ? s.width + '×' + s.height : '—'}${s.fps != null ? ' · ' + s.fps + ' cadre/s' : ''}</strong>
              <span>Bitrate</span><strong>${s.kbps != null ? s.kbps + ' kbps' : '—'}${s.target_kbps ? ' / max ' + s.target_kbps : ''}</strong>
              <span>Conexiune</span><strong><span className=${'adm-dot ' + (s.health === 'good' ? 'ok' : s.health === 'fair' ? 'warn' : s.health === 'poor' ? 'bad' : '')}></span>${hl[1]}${s.rtt_ms != null ? ' · ' + s.rtt_ms + ' ms' : ''}${s.ice ? ' · ' + s.ice : ''}</strong>
              <span>Codare</span><strong>${s.encoder || '—'}${s.hw === true ? ' (hardware)' : s.hw === false ? ' (software)' : ''}</strong>
            </div>
            ${s.problems && s.problems.length && s.health !== 'connecting' ? html`<span className="adm-sub sh-warn">${s.problems.join(' · ')}</span>` : null}
            ${s.excluded === 'visible' ? html`<span className="adm-sub sh-warn">Atenție: panoul aplicației apare în imaginea trimisă (excluderea de la captură nu funcționează pe acest laptop).</span>` : null}
            <div className="sh-tvs">${s.devices.map(function (t) { return html`<span key=${t.id} className=${'sh-tv ' + (t.connected ? 'on' : '')}>${t.name}</span>`; })}</div>
            <${N.Button} variant="outline" onClick=${function () { self.stop(s); }}>Oprește partajarea<//>
          </div>
        </div>`;
      })}</div></div>`;
    }
  }

  class ShareHistory extends React.Component {
    constructor(p) { super(p); this.state = { f: { from: '', to: '', laptop: '', tv: '', status: '', q: '', sort: 'start', order: 'desc' }, page: 1, d: null, err: '', busy: false }; }
    componentDidMount() { this.load(); }
    qs(extra) {
      var f = this.state.f, o = Object.assign({}, f, extra || {}), parts = [];
      Object.keys(o).forEach(function (k) { if (o[k] !== '' && o[k] != null) parts.push(k + '=' + encodeURIComponent(o[k])); });
      return parts.join('&');
    }
    load(page) {
      var self = this, pg = page || this.state.page;
      this.setState({ busy: true });
      api('GET', '/api/admin/share/history?' + this.qs({ page: pg, per: 25 })).then(function (d) { self.setState({ d: d, page: pg, busy: false, err: '' }); })
        .catch(function (e) { if (!self.props.admin.locked(e)) self.setState({ err: e.message, busy: false }); });
    }
    set(k, v) { var self = this, f = Object.assign({}, this.state.f); f[k] = v; this.setState({ f: f }, function () { clearTimeout(self.qt); self.qt = setTimeout(function () { self.load(1); }, k === 'q' ? 350 : 0); }); }
    open(id) {
      var app = this.props.app;
      api('GET', '/api/admin/share/session/' + id).then(function (s) {
        var EV = { created: 'Cerere de partajare', publishing: 'Conexiune video acceptată', live: 'Transmisie pornită', tv_connected: 'Televizor conectat', tv_disconnected: 'Televizor deconectat', admin_stop: 'Oprită de administrator', admin_preview: 'Previzualizare mărită', ended: 'Încheiată' };
        app.setState({ sheet: { type: 'admin', render: function () {
          return html`<${N.Sheet} title=${s.laptop_name + ' · ' + dtOf(s.started || s.created).slice(0, 10)} eyebrow=${'Sesiune ' + s.id} onClose=${function () { app.setState({ sheet: null }); }}>
            <div className="ps sh-detail">
              <div className="sh-kv">
                <span>Laptop</span><strong>${s.laptop_name} (${s.laptop_id})${s.hostname ? ' · ' + s.hostname : ''}</strong>
                <span>Utilizator</span><strong>${s.win_user || '—'} <span className="adm-sub">(cont Windows raportat de aplicație)</span></strong>
                <span>Început</span><strong>${dtOf(s.started)}</strong>
                <span>Sfârșit</span><strong>${dtOf(s.ended)}</strong>
                <span>Durată</span><strong>${hms(s.duration_s)}</strong>
                <span>Stare</span><strong>${s.outcome_label}${s.ok === true ? ' · reușită' : s.ok === false ? ' · cu probleme' : ''}</strong>
                <span>Motiv</span><strong>${s.end_reason || '—'}${s.ended_by ? ' (' + s.ended_by + ')' : ''}</strong>
                <span>Imagine</span><strong>${s.stats.width ? s.stats.width + '×' + s.stats.height : '—'}${s.stats.fps ? ' · ' + s.stats.fps + ' cadre/s' : ''}${s.stats.encoder ? ' · ' + s.stats.encoder : ''}</strong>
                <span>Date primite</span><strong>${fmtBytes(s.bytes_in)}</strong>
                <span>IP</span><strong>${s.ip || '—'} · aplicația ${s.app_version || '?'}</strong>
              </div>
              <h3 className="sh-h3">Televizoare</h3>
              ${s.devices.map(function (t) { return html`<div key=${t.id} className="adm-req"><span><strong>${t.name}</strong> <span className="adm-sub">${t.id.toUpperCase()}</span></span><span className="adm-sub">${t.first_connected ? (t.connected_now ? 'conectat din ' + tOf(t.first_connected) : 'conectat ' + tOf(t.first_connected) + ' – ' + tOf(t.last_disconnected) + ' · ' + hms(t.connected_s)) : (s.status === 'ended' ? 'nu s-a conectat' : 'se conectează…')}</span></div>`; })}
              ${s.errors.length ? html`<h3 className="sh-h3">Erori</h3><div className="adm-log">${s.errors.map(function (e, i) { return html`<div key=${i} className="adm-ev adm-ev-warn">${e}</div>`; })}</div>` : null}
              <h3 className="sh-h3">Cronologie</h3>
              <div className="adm-log">${(s.events || []).map(function (e, i) { return html`<div key=${i} className="adm-ev"><span className="adm-sub">${tOf(e.ts)}</span> ${EV[e.event] || e.event}${e.device_id ? ' · ' + e.device_id.toUpperCase() : ''}${e.username ? ' · ' + e.username : ''}${e.detail ? ' · ' + e.detail : ''}</div>`; })}</div>
            </div>
          <//>`; } } });
      }).catch(function (e) { app.showToast(e.message); });
    }
    render() {
      var self = this, S = this.state, d = S.d, f = S.f, app = this.props.app;
      var devs = app.state.data ? app.state.data.devices : [];
      var opt = function (v, l) { return { value: v, label: l }; };
      var filters = html`<div className="sh-filters">
        <${N.Field} label="De la"><input className="nx-input" type="date" value=${f.from} onChange=${function (e) { self.set('from', e.target.value); }} /><//>
        <${N.Field} label="Până la"><input className="nx-input" type="date" value=${f.to} onChange=${function (e) { self.set('to', e.target.value); }} /><//>
        <${N.Field} label="Laptop"><${N.Select} value=${f.laptop} options=${[opt('', 'Toate')].concat((d ? d.laptops : []).map(function (l) { return opt(l.id, l.name + (l.hostname ? ' · ' + l.hostname : '')); }))} onChange=${function (e) { self.set('laptop', e.target.value); }} /><//>
        <${N.Field} label="Televizor"><${N.Select} value=${f.tv} options=${[opt('', 'Toate')].concat(devs.map(function (t) { return opt(t.id, 'PC ' + String(t.num).padStart(2, '0') + ' · ' + t.name); }))} onChange=${function (e) { self.set('tv', e.target.value); }} /><//>
        <${N.Field} label="Stare"><${N.Select} value=${f.status} options=${[opt('', 'Toate'), opt('active', 'Active acum'), opt('ok', 'Reușite'), opt('problem', 'Cu probleme'), opt('completed', 'Încheiate de profesor'), opt('admin', 'Oprite de administrator'), opt('disconnected', 'Deconectate'), opt('failed', 'Nu au pornit'), opt('interrupted', 'Întrerupte (server)')]} onChange=${function (e) { self.set('status', e.target.value); }} /><//>
        <${N.Field} label="Ordonează"><${N.Select} value=${f.sort + ':' + f.order} options=${[opt('start:desc', 'Început, cele mai noi'), opt('start:asc', 'Început, cele mai vechi'), opt('end:desc', 'Sfârșit, cele mai noi'), opt('duration:desc', 'Durată, cele mai lungi'), opt('duration:asc', 'Durată, cele mai scurte')]} onChange=${function (e) { var p = e.target.value.split(':'); var nf = Object.assign({}, self.state.f, { sort: p[0], order: p[1] }); self.setState({ f: nf }, function () { self.load(1); }); }} /><//>
        <${N.Field} label="Caută"><input className="nx-input" type="search" placeholder="laptop, utilizator, televizor, ID…" value=${f.q} onChange=${function (e) { self.set('q', e.target.value); }} /><//>
      </div>`;
      var actions = html`<div className="adm-actions"><${N.Button} variant="glass" href=${'/api/admin/share/history.csv?' + this.qs()} download="">Exportă CSV<//><${N.Button} variant="outline" onClick=${function () { self.setState({ f: { from: '', to: '', laptop: '', tv: '', status: '', q: '', sort: 'start', order: 'desc' } }, function () { self.load(1); }); }}>Șterge filtrele<//>${S.busy ? html`<span className="adm-sub">Se încarcă…</span>` : null}</div>`;
      if (!d) return html`<div className="adm-panel nx-glass">${filters}${actions}<div className="empty">${S.err || 'Se încarcă…'}</div></div>`;
      var groups = [], cur = null, grouped = f.sort === 'start';
      d.items.forEach(function (s) {
        var day = fIso.format(new Date((s.started || s.created) * 1000));
        if (!grouped) { if (!cur) { cur = { day: null, items: [] }; groups.push(cur); } cur.items.push(s); return; }
        if (!cur || cur.day !== day) { cur = { day: day, items: [] }; groups.push(cur); }
        cur.items.push(s);
      });
      var pages = Math.max(1, Math.ceil(d.total / d.per));
      var statusTone = function (s) { return s.status !== 'ended' ? 'success' : (s.ok ? 'neutral' : 'danger'); };
      return html`<div className="adm-panel nx-glass sh-hist">${filters}${actions}
        ${!d.items.length ? html`<div className="empty">Nicio sesiune${f.from || f.to || f.laptop || f.tv || f.status || f.q ? ' pentru filtrele alese' : ' de partajare încă'}.</div>` : null}
        ${groups.map(function (g) {
          var sm = g.day ? d.days[g.day] : null;
          return html`<div key=${g.day || 'all'} className="sh-day">
            ${g.day ? html`<div className="sh-day-head"><strong>${(function (t) { return t.charAt(0).toUpperCase() + t.slice(1); })(fDay.format(new Date((g.items[0].started || g.items[0].created) * 1000)))}</strong>
              ${sm ? html`<span className="adm-sub">${sm.sessions} ${sm.sessions === 1 ? 'sesiune' : 'sesiuni'} · ${hms(sm.total_s)} în total · ${sm.laptops} ${sm.laptops === 1 ? 'laptop' : 'laptopuri'}${sm.top_tvs.length ? ' · cele mai folosite: ' + sm.top_tvs.map(function (x) { return x[0] + ' (' + x[1] + ')'; }).join(', ') : ''}${sm.problems ? ' · ' + sm.problems + ' cu probleme' : ''}</span>` : null}</div>` : null}
            <div className="adm-table-wrap"><table className="adm-table sh-table">
              <thead><tr><th>Data</th><th>Laptop</th><th>Început</th><th>Sfârșit</th><th>Durată</th><th>Televizoare</th><th>Stare</th></tr></thead>
              <tbody>${g.items.map(function (s) {
                return html`<tr key=${s.id} className="sh-row" onClick=${function () { self.open(s.id); }} tabIndex="0" onKeyDown=${function (e) { if (e.key === 'Enter') self.open(s.id); }}>
                  <td>${dtOf(s.started || s.created).slice(0, 10)}</td>
                  <td><strong>${s.laptop_name}</strong><br/><span className="adm-sub">${s.win_user || s.hostname || ''}</span></td>
                  <td>${tOf(s.started)}</td><td>${s.status === 'ended' ? tOf(s.ended) : 'în curs'}</td><td>${s.started ? hms(s.duration_s) : '—'}</td>
                  <td>${s.devices.map(function (t) { return t.name; }).join(', ')}</td>
                  <td><${N.Pill} tone=${statusTone(s)}>${s.outcome_label || 'Activă'}<//>${s.end_reason && !s.ok ? html`<br/><span className="adm-sub">${s.end_reason}</span>` : null}</td>
                </tr>`;
              })}</tbody>
            </table></div>
          </div>`;
        })}
        <div className="adm-actions sh-pages">
          <${N.Button} variant="glass" size="sm" disabled=${S.page <= 1} onClick=${function () { self.load(S.page - 1); }}>Înapoi<//>
          <span className="adm-sub">Pagina ${S.page} din ${pages} · ${d.total} ${d.total === 1 ? 'sesiune' : 'sesiuni'}</span>
          <${N.Button} variant="glass" size="sm" disabled=${S.page >= pages} onClick=${function () { self.load(S.page + 1); }}>Înainte<//>
        </div>
      </div>`;
    }
  }

  class Admin extends React.Component {
    constructor(p) { super(p); this.state = { d: null, err: '', lock: null, pw: '', pwErr: '', busy: false, show: false }; }
    componentDidMount() { var self = this; this.load(); this.t = setInterval(function () { if (!document.hidden && !self.state.lock) self.load(); }, 5000); }
    componentWillUnmount() { clearInterval(this.t); }
    locked(e) {
      if (e && (e.code === 'admin_locked' || e.code === 'admin_not_set')) {
        this.setState({ lock: e.code === 'admin_not_set' ? 'not_set' : 'locked', d: null });
        if (this.props.app.state.sheet && this.props.app.state.sheet.type === 'admin') this.props.app.setState({ sheet: null });
        return true;
      }
      return false;
    }
    load() { var self = this; return api('GET', '/api/admin/overview').then(function (d) { self.setState({ d: d, err: '', lock: null }); }).catch(function (e) { if (!self.locked(e)) self.setState({ err: e.message }); }); }
    act(method, url, body, msg) { var self = this, app = this.props.app; return api(method, url, body).then(function () { if (msg) app.showToast(msg); self.load(); app.refresh(); }).catch(function (e) { if (!self.locked(e)) app.showToast(e.message); }); }
    unlock(e) {
      if (e && e.preventDefault) e.preventDefault();
      var self = this, pw = this.state.pw;
      if (!pw) return this.setState({ pwErr: 'Introdu parola de administrare.' });
      this.setState({ busy: true, pwErr: '' });
      api('POST', '/api/admin/unlock', { password: pw }).then(function () {
        self.setState({ busy: false, pw: '', show: false, lock: null }); self.load();
      }).catch(function (x) { if (!self.locked(x) || x.code === 'admin_not_set') self.setState({ busy: false, pw: '', pwErr: x.code === 'admin_not_set' ? '' : x.message }); else self.setState({ busy: false }); });
    }
    lockNow() { var self = this; api('POST', '/api/admin/lock', {}).then(function () { self.setState({ lock: 'locked', d: null }); self.props.app.showToast('Administrarea a fost blocată.'); }); }
    renderLock() {
      var self = this, S = this.state;
      var head = html`<div className="page-head"><div className="head-words"><span className="nx-eyebrow">Doar pentru administrator</span><h1 className="h1">Administrare</h1><p className="lead">Această secțiune are o parolă separată de login-ul obișnuit.</p></div></div>`;
      if (S.lock === 'not_set') {
        return html`<section className="page adm" aria-label="Administrare">${head}
          <div className="adm-panel nx-glass adm-lock">
            <${N.Alert} tone="warning">Parola de administrare nu a fost setată încă.<//>
            <p className="adm-p">Setează-o pe server, în terminal (SSH), cu comanda de mai jos. Îți cere parola de două ori; nu e trimisă nicăieri altundeva.</p>
            <code className="adm-code">usamv admin-password</code>
            <p className="adm-p">Apoi reîncarcă pagina.</p>
          </div></section>`;
      }
      return html`<section className="page adm" aria-label="Administrare">${head}
        <form className="adm-panel nx-glass adm-lock" onSubmit=${function (e) { self.unlock(e); }} noValidate>
          <${N.Field} label="Parola de administrare" error=${S.pwErr || undefined}>
            <span className="pass-wrap">
              <${N.Input} type=${S.show ? 'text' : 'password'} value=${S.pw} autoComplete="off" placeholder="Parola de administrare" onChange=${function (e) { self.setState({ pw: e.target.value, pwErr: '' }); }} />
              <${PassToggle} on=${S.show} toggle=${function () { self.setState(function (st) { return { show: !st.show }; }); }} />
            </span>
          <//>
          <${N.Button} variant="accent" size="lg" type="submit" disabled=${S.busy}>${S.busy ? 'Se verifică…' : 'Deblochează'}<//>
          <p className="adm-sub">Rămâne deblocată 30 de minute de la ultima folosire. Parola se schimbă pe server cu „usamv admin-password”.</p>
        </form></section>`;
    }
    renderLaptops(d) {
      var self = this, sh = d.share || { laptops: [], requests: [] }, app = this.props.app;
      var open = (sh.enroll_open_until || 0) > d.now;
      return html`<div className="adm-panel nx-glass">
        <p className="adm-p">Aplicația „USAMV · Partajează ecranul” se instalează pe laptopurile profesorilor. Fiecare laptop (și fiecare cont Windows) e aprobat o singură dată. ${open ? 'Înregistrarea automată e deschisă până la ' + hmOf(sh.enroll_open_until) + ': laptopurile instalate acum se aprobă singure.' : 'Un laptop nou apare mai jos cu un cod de 4 cifre, afișat și pe laptop.'}</p>
        <div className="adm-actions">
          ${open ? html`<${N.Button} variant="outline" onClick=${function () { self.act('POST', '/api/admin/laptops/window', { minutes: 0 }, 'Înregistrarea laptopurilor e închisă.'); }}>Închide înregistrarea<//>`
            : html`<${N.Button} variant="accent" onClick=${function () { self.act('POST', '/api/admin/laptops/window', { minutes: 120 }, 'Înregistrare automată a laptopurilor deschisă 2 ore.'); }}>Deschide înregistrarea pentru 2 ore<//>`}
          <${N.Button} variant="glass" href="/screenshare" download="USAMV-ScreenShare-Setup.exe">Descarcă instalatorul pentru laptopuri<//>
          <span className="adm-sub">sau pe laptop: ${location.host}/screenshare</span>
        </div>
        ${sh.requests.map(function (r) { return html`<div key=${r.id} className="adm-req">
          <span><strong>${r.hostname || '?'}</strong> · ${r.win_user || ''} · ${r.ip} · cod <strong>${r.code}</strong></span>
          <span className="adm-actions"><${N.Button} variant="outline" size="sm" onClick=${function () { self.act('POST', '/api/admin/laptops/requests/' + r.id + '/reject', {}, 'Cerere respinsă.'); }}>Respinge<//><${N.Button} variant="accent" size="sm" onClick=${function () { self.act('POST', '/api/admin/laptops/requests/' + r.id + '/approve', {}, 'Laptop aprobat. Aplicația se activează în câteva secunde.'); }}>Aprobă<//></span>
        </div>`; })}
        ${sh.laptops.length ? html`<div className="adm-table-wrap"><table className="adm-table">
          <thead><tr><th>Laptop</th><th>Calculator</th><th>Ultima legătură</th><th>Sesiuni</th><th></th></tr></thead>
          <tbody>${sh.laptops.map(function (l) { return html`<tr key=${l.id}>
            <td><span className=${'adm-dot ' + (l.sharing ? 'ok' : (l.online ? 'ok' : ''))}></span><strong>${l.name}</strong>${l.sharing ? html` <${N.Pill} tone="success">partajează<//>` : null}<br/><span className="adm-sub">${l.id}</span></td>
            <td><span className="adm-sub">${l.hostname || '—'} · ${l.user || ''}${l.ip ? ' · ' + l.ip : ''}${l.version ? ' · v' + l.version : ''}</span></td>
            <td><span className="adm-sub">${l.online ? 'pornit acum' : ago(l.last_seen, d.now)}</span></td>
            <td>${l.sessions}</td>
            <td className="adm-row-actions">
              <${N.Button} variant="glass" size="sm" onClick=${function () { var n = window.prompt('Numele laptopului (de exemplu: Laptop Amfiteatrul A)', l.name); if (n && n.trim()) self.act('POST', '/api/admin/laptops/' + l.id, { name: n.trim() }, 'Salvat.'); }}>Redenumește<//>
              <${N.Button} variant="outline" size="sm" onClick=${function () { if (window.confirm('Revoci accesul pentru ' + l.name + '? Aplicația de pe laptop va cere din nou aprobarea.')) self.act('POST', '/api/admin/laptops/' + l.id + '/revoke', {}, 'Acces revocat.'); }}>Revocă<//>
            </td>
          </tr>`; })}</tbody></table></div>` : html`<div className="empty">Niciun laptop înregistrat încă.</div>`}
      </div>`;
    }
    editDevice(dv) {
      var self = this, app = this.props.app;
      var Form = function () {
        var n = React.useState(dv.name), l = React.useState(dv.loc);
        return html`<${N.Sheet} title=${'PC ' + String(dv.num).padStart(2, '0')} eyebrow="Ecran" onClose=${function () { app.setState({ sheet: null }); }}>
          <div className="ps">
            <${N.Field} label="Nume"><${N.Input} value=${n[0]} onChange=${function (e) { n[1](e.target.value); }} /><//>
            <${N.Field} label="Locație"><${N.Input} value=${l[0]} placeholder="de exemplu: Parter · Hol A" onChange=${function (e) { l[1](e.target.value); }} /><//>
            <div className="ps-foot">
              <${N.Button} variant="outline" size="lg" onClick=${function () { app.setState({ sheet: null }); }}>Renunță<//>
              <${N.Button} variant="accent" size="lg" onClick=${function () { self.act('POST', '/api/admin/devices/' + dv.id, { name: n[0], loc: l[0] }, 'Salvat.'); app.setState({ sheet: null }); }}>Salvează<//>
            </div>
          </div>
        <//>`;
      };
      app.setState({ sheet: { type: 'admin', render: function () { return html`<${Form} />`; } } });
    }
    preview(dv) {
      var app = this.props.app;
      loadHls().then(function () {
        app.setState({ sheet: { type: 'admin', render: function () {
          return html`<${N.Sheet} title=${'PC ' + String(dv.num).padStart(2, '0') + ' · ' + dv.name} eyebrow="Previzualizare live" onClose=${function () { app.setState({ sheet: null }); }}>
            <div className="pv"><${LivePreview} dev=${dv.id} /><span className="pv-meta">Exact fluxul primit de mini PC (cu câteva secunde întârziere).</span></div>
          <//>`; } } });
      });
    }
    render() {
      var self = this, d = this.state.d, app = this.props.app;
      if (this.state.lock) return this.renderLock();
      if (!d) return html`<section className="page"><div className="empty">${this.state.err || 'Se încarcă…'}</div></section>`;
      var m = d.metrics.length ? d.metrics[d.metrics.length - 1] : null, s = d.summary, set = d.settings;
      var enrollOpen = (set.enroll_open_until || 0) > d.now;
      var images = (app.state.data ? app.state.data.media : []).filter(function (x) { return x.kind === 'image' && x.status === 'ready'; });
      var tile = function (label, value, sub, spark) { return html`<div className="adm-tile nx-glass"><span className="adm-label">${label}</span><strong className="adm-value">${value}</strong>${sub ? html`<span className="adm-sub">${sub}</span>` : null}${spark || null}</div>`; };
      var setting = function (key, val, label) { return self.act('POST', '/api/admin/settings', (function () { var o = {}; o[key] = val; return o; })(), label || 'Setare salvată. Playlisturile se pregătesc din nou, ecranele continuă să ruleze între timp.'); };
      return html`<section className="page adm" aria-label="Administrare">
        <div className="page-head"><div className="head-words"><span className="nx-eyebrow">Doar pentru administrator</span><h1 className="h1">Administrare</h1><p className="lead">Starea serverului, a fluxurilor video și a celor 14 mini PC-uri.</p></div>
          <div className="head-actions"><${N.Button} variant="glass" size="lg" onClick=${function () { self.lockNow(); }}>Blochează<//></div></div>
        <div className="adm-grid">
          ${tile('Mini PC-uri conectate', s.connected + ' / 14', s.streaming + ' primesc flux acum')}
          ${tile('Fluxuri distincte', s.unique_streams, 'Encodere live: ' + s.live_encoders + ' (conținut pregătit dinainte)')}
          ${tile('Pregătire playlisturi', s.render_running ? 'Rulează' : 'Liber', s.render_queued + ' în coadă')}
          ${m ? tile('Procesor server', m.cpu + '%', 'Load ' + m.load.map(function (x) { return x.toFixed(2); }).join(' / ') + ' · aplicația ' + m.app_cpu + '%', html`<${Spark} values=${d.metrics.map(function (x) { return x.cpu; })} max=${100} />`) : null}
          ${m ? tile('Memorie RAM', fmtBytes(m.mem_used) + ' / ' + fmtBytes(m.mem_total), 'aplicația web ' + fmtBytes(m.app_mem)) : null}
          ${m ? tile('Trafic video', m.hls_mbps + ' Mbps', 'interfață: ↓ ' + m.net_rx_mbps + ' / ↑ ' + m.net_tx_mbps + ' Mbps', html`<${Spark} values=${d.metrics.map(function (x) { return x.hls_mbps; })} />`) : null}
          ${m ? tile('Spațiu pe disc', fmtBytes(m.disk_free) + ' liber', fmtBytes(m.disk_used) + ' folosit din ' + fmtBytes(m.disk_total)) : null}
          ${tile('GPU', 'Indisponibil', d.gpu.note)}
        </div>

        <h2 className="sec-title">Instalare mini PC-uri</h2>
        <div className="adm-panel nx-glass">
          <p className="adm-p">${enrollOpen ? 'Înregistrarea automată e deschisă până la ' + hmOf(set.enroll_open_until) + '. Un PC instalat acum se aprobă singur dacă numărul lui nu e deja folosit.' : 'Înregistrarea automată e închisă. Un PC nou instalat apare mai jos și așteaptă aprobarea ta.'}</p>
          <div className="adm-actions">
            ${enrollOpen ? html`<${N.Button} variant="outline" onClick=${function () { self.act('POST', '/api/admin/enroll/window', { minutes: 0 }, 'Înregistrarea automată e închisă.'); }}>Închide înregistrarea<//>`
              : html`<${N.Button} variant="accent" onClick=${function () { self.act('POST', '/api/admin/enroll/window', { minutes: 60 }, 'Înregistrare automată deschisă 60 de minute.'); }}>Deschide înregistrarea pentru 60 min<//>`}
            <${N.Button} variant="glass" href="/installer" download="USAMV-Player-Setup.exe">Descarcă instalatorul<//>
            <span className="adm-sub">sau pe mini PC: ${location.host}/installer</span>
          </div>
          ${d.requests.map(function (r) { return html`<div key=${r.id} className="adm-req">
            <span><strong>PC ${r.device_id.slice(2)}</strong> · ${r.hostname || '?'} · ${r.ip} · cod <strong>${r.code}</strong>${r.note ? ' · ' + r.note : ''}</span>
            <span className="adm-actions"><${N.Button} variant="outline" size="sm" onClick=${function () { self.act('POST', '/api/admin/enroll/' + r.id + '/reject', {}, 'Cerere respinsă.'); }}>Respinge<//><${N.Button} variant="accent" size="sm" onClick=${function () { self.act('POST', '/api/admin/enroll/' + r.id + '/approve', {}, 'Aprobat. PC-ul pornește fluxul în câteva secunde.'); }}>Aprobă<//></span>
          </div>`; })}
        </div>

        <h2 className="sec-title">Mini PC-uri și fluxuri</h2>
        <div className="adm-table-wrap nx-glass"><table className="adm-table">
          <thead><tr><th>PC</th><th>Nume</th><th>Stare</th><th>Flux</th><th>Player</th><th>Calculator</th><th></th></tr></thead>
          <tbody>${d.devices.map(function (dv) {
            var hl = dv.health || {};
            var state = !dv.enrolled ? 'neînregistrat' : (dv.online ? (hl.state || 'conectat') : 'deconectat · ' + ago(dv.last_seen, d.now));
            return html`<tr key=${dv.id}>
              <td>${String(dv.num).padStart(2, '0')}</td>
              <td><strong>${dv.name}</strong><br/><span className="adm-sub">${dv.loc}</span></td>
              <td><span className=${'adm-dot ' + (dv.online ? (hl.error ? 'warn' : 'ok') : (dv.enrolled ? 'bad' : ''))}></span>${state}${hl.error ? html`<br/><span className="adm-sub">${hl.error}</span>` : null}</td>
              <td>${dv.share && !dv.share.starting ? 'partajare ecran' : (dv.streaming ? 'primește' : '—')}<br/><span className="adm-sub">${dv.share ? dv.share.laptop : (dv.playlist || 'ecran implicit')} · ${fmtBytes(dv.bytes)}</span></td>
              <td><span className="adm-sub">${hl.hwdec ? 'decodare ' + hl.hwdec : ''}${hl.buffer_s != null ? ' · buffer ' + Number(hl.buffer_s).toFixed(1) + ' s' : ''}${hl.dropped != null ? ' · cadre pierdute ' + hl.dropped : ''}${hl.restarts ? ' · reporniri ' + hl.restarts : ''}${dv.version ? ' · v' + dv.version : ''}${dv.enrolled && !dv.share_capable ? ' · partajarea ecranului cere player 1.1+: rulează din nou instalatorul pe acest PC' : ''}</span></td>
              <td><span className="adm-sub">${dv.hostname || '—'}${dv.ip ? ' · ' + dv.ip : ''}</span></td>
              <td className="adm-row-actions">
                <${N.Button} variant="glass" size="sm" onClick=${function () { self.preview(dv); }}>Vezi live<//>
                <${N.Button} variant="glass" size="sm" onClick=${function () { self.editDevice(dv); }}>Redenumește<//>
                ${dv.enrolled ? html`<${N.Button} variant="outline" size="sm" onClick=${function () { if (window.confirm('Revoci accesul pentru PC ' + dv.num + '? PC-ul va trebui reinstalat sau aprobat din nou.')) self.act('POST', '/api/admin/devices/' + dv.id + '/revoke', {}, 'Acces revocat.'); }}>Revocă<//>` : null}
              </td>
            </tr>`;
          })}</tbody>
        </table></div>

        <h2 className="sec-title">Partajare ecran live</h2>
        <p className="adm-p">Laptopurile profesorilor care transmit acum. Previzualizarea folosește chiar fluxul primit de televizoare (fără codare suplimentară) și se încarcă doar cât timp e vizibilă aici; sunetul e oprit implicit.</p>
        <${LiveShares} app=${app} admin=${this} />

        <h2 className="sec-title">Istoric partajări</h2>
        <${ShareHistory} app=${app} admin=${this} />

        <h2 className="sec-title">Laptopuri (partajare ecran)</h2>
        ${this.renderLaptops(d)}

        <h2 className="sec-title">Ieșire video</h2>
        <div className="adm-panel nx-glass adm-settings">
          <${N.Field} label="Bitrate video"><${N.Select} value=${String(set.bitrate_kbps)} options=${[{ value: '1000', label: '1.000 kbps' }, { value: '1500', label: '1.500 kbps (implicit)' }, { value: '2000', label: '2.000 kbps' }, { value: '2500', label: '2.500 kbps' }, { value: '3000', label: '3.000 kbps' }]} onChange=${function (e) { setting('bitrate_kbps', +e.target.value); }} /><//>
          <${N.Field} label="Cadre pe secundă"><${N.Select} value=${String(set.fps)} options=${[{ value: '30', label: '30 FPS (implicit)' }, { value: '60', label: '60 FPS' }]} onChange=${function (e) { setting('fps', +e.target.value); }} /><//>
          <${N.Field} label="Tranziție (crossfade)"><${N.Select} value=${String(set.transition_s)} options=${['0.5', '1', '1.5', '2', '2.5', '3'].map(function (v) { return { value: v, label: v.replace('.', ',') + ' s' + (v === '1.5' ? ' (implicit)' : '') }; })} onChange=${function (e) { setting('transition_s', +e.target.value); }} /><//>
          <${N.Field} label="Calitate codare (preset x264)"><${N.Select} value=${set.x264_preset} options=${['veryfast', 'faster', 'fast', 'medium', 'slow'].map(function (v) { return { value: v, label: v + (v === 'medium' ? ' (implicit)' : '') }; })} onChange=${function (e) { setting('x264_preset', e.target.value); }} /><//>
          <${N.Field} label="Partajare ecran · bitrate maxim"><${N.Select} value=${String(set.share_bitrate_kbps)} options=${[1000, 1500, 2000, 2500, 3000, 4000].map(function (v) { return { value: String(v), label: v.toLocaleString('ro-RO') + ' kbps' + (v === 2000 ? ' (implicit)' : '') }; })} onChange=${function (e) { setting('share_bitrate_kbps', +e.target.value, 'Salvat. Se aplică de la următoarea partajare.'); }} /><//>
          <${N.Field} label="Partajare ecran · cadre pe secundă"><${N.Select} value=${String(set.share_fps)} options=${[{ value: '30', label: '30 FPS (implicit)' }, { value: '60', label: '60 FPS (laptopuri puternice)' }]} onChange=${function (e) { setting('share_fps', +e.target.value, 'Salvat. Se aplică de la următoarea partajare.'); }} /><//>
          <${N.Field} label="Partajare ecran · sunetul laptopului"><${N.Select} value=${set.share_audio ? '1' : '0'} options=${[{ value: '1', label: 'Da, sunetul prezentărilor (implicit)' }, { value: '0', label: 'Nu, doar imaginea' }]} onChange=${function (e) { setting('share_audio', e.target.value === '1', 'Salvat. Se aplică de la următoarea partajare.'); }} /><//>
          <${N.Field} label="Partajare ecran · eliberează televizoarele după"><${N.Select} value=${String(set.share_timeout_s)} options=${[5, 10, 15, 30, 60].map(function (v) { return { value: String(v), label: v + ' s fără imagine' + (v === 10 ? ' (implicit)' : '') }; })} onChange=${function (e) { setting('share_timeout_s', +e.target.value, 'Salvat.'); }} /><//>
          <${N.Field} label="Istoric partajări · păstrează"><${N.Select} value=${String(set.share_history_days)} options=${[[30, '30 de zile'], [90, '90 de zile'], [180, '6 luni'], [365, '1 an (implicit)'], [730, '2 ani'], [1825, '5 ani']].map(function (v) { return { value: String(v[0]), label: v[1] }; })} onChange=${function (e) { setting('share_history_days', +e.target.value, 'Salvat. Sesiunile mai vechi se șterg automat.'); }} /><//>
          <${N.Field} label="Clipuri video încărcate"><${N.Select} value=${set.video_sound_default ? '1' : '0'} options=${[{ value: '0', label: 'Fără sunet (implicit)' }, { value: '1', label: 'Cu sunet' }]} onChange=${function (e) { setting('video_sound_default', e.target.value === '1', 'Salvat. Se aplică clipurilor încărcate de acum; sunetul se poate porni sau opri pentru fiecare clip în Media.'); }} /><//>
          <${N.Field} label="Ecran implicit (când nu rulează nimic)"><${N.Select} value=${set.default_media || ''} options=${[{ value: '', label: 'Ecranul standard „Ecrane campus”' }].concat(images.map(function (x) { return { value: x.id, label: x.name }; }))} onChange=${function (e) { setting('default_media', e.target.value || null, 'Ecranul implicit a fost schimbat.'); }} /><//>
        </div>

        <h2 className="sec-title">Pregătire playlisturi</h2>
        <div className="adm-panel nx-glass">
          <p className="adm-p">Serverul ${d.renderer && d.renderer.state ? (d.renderer.state === 'busy' ? 'lucrează: ' + (d.renderer.job || '') : 'așteaptă lucru') : 'de pregătire nu răspunde'} · ultimul semnal ${ago(d.renderer && d.renderer.ts, d.now)}</p>
          ${d.jobs.slice(0, 12).map(function (j) { return html`<div key=${j.id} className="adm-req"><span>${j.type === 'render' ? 'Playlist' : 'Fișier'} ${j.key.slice(0, 10)} · ${j.status}${j.status === 'running' ? ' ' + pct(j.progress) : ''}${j.error ? ' · ' + j.error : ''}</span><span className="adm-sub">${ago(j.updated, d.now)}</span></div>`; })}
          <div className="adm-actions"><${N.Button} variant="glass" onClick=${function () { self.act('POST', '/api/admin/retry', {}, 'Elementele cu erori se pregătesc din nou.'); }}>Reîncearcă erorile<//></div>
        </div>

        <h2 className="sec-title">Jurnal</h2>
        <div className="adm-panel nx-glass adm-log">${d.events.map(function (e, i) { return html`<div key=${i} className=${'adm-ev adm-ev-' + e.level}><span className="adm-sub">${isoOf(e.ts).slice(5)} ${hmOf(e.ts)}</span> ${e.message}</div>`; })}</div>
      </section>`;
    }
  }

  ReactDOM.createRoot(document.getElementById('root')).render(h(App));
})();
