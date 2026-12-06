/* USAMV · Partajează ecranul – the panel from the Claude Design file "Partajează ecranul"
   (Share.dc.html): same markup, classes, texts and states; data from the USAMV server. */
(function () {
  'use strict';
  var U = window.usamv, N = window.NXS, h = React.createElement, html = htm.bind(h);

  function nTv(n) { return n === 1 ? '1 televizor' : n + ' televizoare'; }
  var MARK = html`<svg className="ico ico-22" viewBox="0 0 24 24" aria-hidden="true"><rect x="2.5" y="4" width="19" height="13" rx="3"></rect><path d="M8 21h8M12 17v4M9.5 10.5 12 8l2.5 2.5M12 8v5"></path></svg>`;
  var XICO = html`<svg className="ico" viewBox="0 0 24 24" aria-hidden="true"><path d="M6 6l12 12M18 6 6 18"></path></svg>`;
  var WARN = {
    offline: function (n) { return '„' + n + '” nu răspunde acum. Verifică dacă televizorul e pornit sau alege altul.'; },
    busy: function (n) { return '„' + n + '” primește acum ecranul altui profesor. Alege alt televizor.'; },
    update: function (n) { return '„' + n + '” nu poate primi încă ecranul (are nevoie de o actualizare). Anunță administratorul.'; },
    test: function () { return 'Televizoarele sunt în modul test. Încearcă din nou puțin mai târziu.'; },
  };
  var STATUS = { ok: 'Pornit', offline: 'Nu răspunde', busy: 'Ocupat', update: 'Indisponibil', test: 'În test' };

  class App extends React.Component {
    constructor(p) {
      super(p);
      this.state = { open: false, server: 'unknown', tvs: [], selected: [], share: 'idle', sharing: [], connected: [],
        warn: null, warnText: '', toast: '', enrolled: true, enroll: null, settings: null, layout: this.layout() };
      var self = this;
      this.sharer = new window.USAMVSharer({
        onEnded: function (why) { self.setState({ share: 'idle', sharing: [], connected: [], open: false }); self.toast(why + ' Televizoarele revin la programul lor.', 9000); U.refresh(); },
        onStatus: function (hb) { self.setState({ connected: hb.connected || [] }); },
      });
    }
    layout() {
      // design: desk 900 px with a 48 px taskbar -> dock at 300/852 of the work area; the
      // panel's handle (248 px into the panel) sits exactly where the dock was.
      var H = window.innerHeight || 852, dock = Math.round(H * 300 / 852);
      var panelTop = Math.max(12, dock - 248);
      return { dock: dock, panelTop: panelTop, handle: Math.min(dock - panelTop, H - panelTop - 100), toast: Math.max(12, dock - 64) };
    }
    componentDidMount() {
      var self = this;
      U.init().then(function (i) {
        self.info = i;
        var st = { enrolled: i.enrolled, enroll: i.enroll };
        if (i.devices) Object.assign(st, self.fromPayload(i.devices));
        if (i.serverState === 'down') st.server = 'down';
        self.setState(st);
        // a share left over from before a restart/crash is ended, never resumed silently
        if (i.devices && i.devices.session) {
          U.stopSession(i.devices.session.id, 'Aplicația de pe laptop a fost repornită', 'restart');
          self.toast('Partajarea anterioară s-a oprit. Televizoarele revin la programul lor.', 9000);
        }
      });
      U.onDevices(function (p) { self.setState(self.fromPayload(p)); });
      U.onServer(function (s) {
        if (s === 'down' && self.state.server !== 'down') self.setState({ server: self.state.open ? 'down' : 'unknown' });
        if (s === 'ok' && self.state.server === 'down') self.setState({ server: 'ok' });
        self.serverDown = s === 'down';
      });
      U.onEnroll(function (e) { self.setState({ enrolled: !e ? true : false, enroll: e }); if (!e) self.toast('Laptopul a fost aprobat. Poți partaja ecranul.', 6000); });
      U.onPanel(function (what) {
        if (what === 'open') self.open();
        if (what === 'stop-and-quit') self.stop(true);
      });
      window.addEventListener('resize', function () { self.setState({ layout: self.layout() }); });
      // clicks pass through the transparent part of the window; only the visible controls take them
      document.addEventListener('mousemove', function (e) {
        var hit = !!(e.target && e.target.closest && e.target.closest('[data-hit]'));
        if (hit !== self.hit) { self.hit = hit; U.interactive(hit); }
      });
      document.addEventListener('mouseleave', function () { if (self.hit) { self.hit = false; U.interactive(false); } });
    }
    fromPayload(p) {
      var st = { tvs: p.devices || [], settings: p.settings, laptop: p.laptop, server: this.serverDown ? this.state.server : 'ok', enrolled: true };
      if (!p.server_ok) st.server = this.state.open ? 'down' : 'unknown';
      if (this.state.share === 'idle') {   // drop selections that became unavailable
        var ok = {}; (p.devices || []).forEach(function (t) { if (t.state === 'ok') ok[t.id] = 1; });
        st.selected = this.state.selected.filter(function (id) { return ok[id]; });
      }
      return st;
    }
    toast(t, ms) {
      var self = this;
      clearTimeout(this.tt);
      this.setState({ toast: t });
      this.tt = setTimeout(function () { self.setState({ toast: '' }); }, ms || 4000);
    }
    byId(id) { for (var i = 0; i < this.state.tvs.length; i++) if (this.state.tvs[i].id === id) return this.state.tvs[i]; return { name: id }; }
    open() {
      var self = this;
      this.setState({ open: true, toast: '' });
      U.focusable(true);
      if (this.state.server !== 'ok') this.setState({ server: 'connecting' });
      U.refresh().then(function (p) { if (!p && self.state.enrolled && self.state.server !== 'ok') self.setState({ server: 'down' }); });
    }
    close() { this.setState({ open: false, warn: null }); U.focusable(false); }
    retry() {
      var self = this;
      this.setState({ server: 'connecting' });
      setTimeout(function () { U.refresh().then(function (p) { if (!p) self.setState({ server: 'down' }); }); }, 600);
    }
    start() {
      var self = this, S = this.state;
      if (!S.selected.length || S.share !== 'idle') return;
      this.setState({ share: 'starting', warn: null, warnText: '' });
      this.sharer.start(S.selected.slice(), S.settings || {}).then(function (r) {
        self.setState({ share: 'on', sharing: r.devices, open: false, connected: [] });
        U.focusable(false);
      }).catch(function (e) {
        self.setState({ share: 'idle', warnText: e.message });
        U.refresh();
      });
    }
    stop(quitAfter) {
      var self = this, n = this.state.sharing.length;
      if (this.state.share === 'idle') { if (quitAfter) U.quit(); return; }
      this.setState({ share: 'idle', sharing: [], connected: [], open: false });
      U.focusable(false);
      this.toast('Partajarea s-a oprit. Televizoarele revin la programul lor.');
      this.sharer.stop().then(function () { U.refresh(); if (quitAfter) U.quit(); });
      return n;
    }
    tap(t) {
      var S = this.state;
      if (S.share !== 'idle') return;
      if (t.state !== 'ok') { this.setState({ warn: t.id, warnText: '' }); return; }
      this.setState(function (st) {
        var a = st.selected.slice(), k = a.indexOf(t.id);
        if (k >= 0) a.splice(k, 1); else a.push(t.id);
        return { selected: a, warn: null, warnText: '' };
      });
    }

    renderEnroll() {
      var e = this.state.enroll || {};
      return html`<div className="enroll">
        <${N.Alert} tone="warning">${e.status === 'rejected' ? 'Cererea a fost respinsă. Se trimite din nou peste câteva secunde.' : 'Laptopul trebuie aprobat o singură dată de administratorul USAMV (Administrare → Laptopuri). Spune-i acest cod:'}<//>
        ${e.code ? html`<span className="enroll-code">${e.code}</span>` : null}
        <span className="enroll-wait"><span className="spin"></span>Se așteaptă aprobarea…</span>
      </div>`;
    }

    render() {
      var self = this, S = this.state, L = S.layout;
      var on = S.share === 'on', starting = S.share === 'starting';
      var onlineIds = S.tvs.filter(function (t) { return t.state === 'ok'; }).map(function (t) { return t.id; });
      var allOn = onlineIds.length > 0 && onlineIds.every(function (id) { return S.selected.indexOf(id) >= 0; });
      var n = S.selected.length;
      var names = S.selected.map(function (id) { return self.byId(id).name; });
      var poweredOn = S.tvs.filter(function (t) { return t.online; }).length;
      var ready = S.server === 'ok' && S.enrolled;
      var connecting = (S.server === 'connecting' || S.server === 'unknown') && S.enrolled;
      var down = S.server === 'down' && S.enrolled;

      var tvs = S.tvs.map(function (t) {
        var sel = (on ? S.sharing : S.selected).indexOf(t.id) >= 0;
        var off = t.state !== 'ok' && t.state !== 'mine';   // design: unavailable TVs stay dashed, also while sharing
        var cls = (sel ? 'is-on ' : '') + (off ? 'is-off ' : '') + (on ? 'is-locked ' : '') + (S.warn === t.id ? 'is-warned' : '');
        var status = on && sel ? (S.connected.indexOf(t.id) >= 0 ? 'Primește ecranul' : 'Se conectează…') : (t.state === 'mine' ? 'Pornit' : STATUS[t.state] || 'Pornit');
        return html`<button key=${t.id} type="button" className=${'tv nx-press ' + cls} aria-pressed=${sel} aria-disabled=${off} onClick=${function () { self.tap(t); }}>
          <span className="tv-name">${t.name}</span>
          <span className="tv-status"><span className="tv-dot" style=${{ background: off && t.state !== 'busy' && t.state !== 'test' ? 'var(--danger)' : (off ? 'var(--warning)' : 'var(--accent)') }}></span>${status}</span>
          <span className="tv-tick" aria-hidden="true">${sel ? html`<svg className="ico" viewBox="0 0 24 24"><path d="m5 12.5 4.5 4.5L19 7.5"></path></svg>` : null}</span>
        </button>`;
      });
      var warnTv = S.warn ? this.byId(S.warn) : null;
      var warn = S.warnText || (warnTv && !on ? (WARN[warnTv.state] || WARN.offline)(warnTv.name) : '');
      var headSub = !S.enrolled ? 'Prima pornire: aprobare laptop' : (down ? 'Fără legătură cu televizoarele' : (ready ? (on ? 'Se transmite pe ' + nTv(S.sharing.length) : poweredOn + ' din ' + S.tvs.length + ' televizoare pornite') : 'Se încarcă televizoarele…'));
      var pickSum = !ready ? 'Așteaptă o clipă, se încarcă lista.' : (n === 0 ? 'Atinge unul sau mai multe televizoare.' : (n === 1 ? 'Ecranul tău va apărea pe ' + names[0] + '.' : 'Ecranul tău va apărea pe ' + nTv(n) + '.'));
      var vars = { '--dock-top': L.dock + 'px', '--panel-top': L.panelTop + 'px', '--handle-top': L.handle + 'px', '--toast-top': L.toast + 'px' };

      return html`<div className="stage nx-root" style=${vars}>
        ${!S.open && !on ? html`<button type="button" data-hit="1" className="dock nx-menu nx-press" aria-label="Deschide panoul de partajare" onClick=${function () { self.open(); }}>
          <span className="dock-arrow"><${N.Icon} name="chevron-left" size=${16} strokeWidth=${2.5} /></span>
          <span className="dock-mark">${MARK}</span>
          <span className="dock-label">Partajează</span>
        </button>` : null}

        ${!S.open && on ? html`<div className="live nx-menu" data-hit="1" role="status" aria-label="Partajare activă">
          <button type="button" className="live-arrow nx-press" aria-label="Arată televizoarele" onClick=${function () { self.open(); }}><${N.Icon} name="chevron-left" size=${16} strokeWidth=${2.5} /></button>
          <span className="live-words"><span className="live-top"><span className="pulse"></span>Se transmite</span><span className="live-sub">${'pe ' + nTv(S.sharing.length)}</span></span>
          <button type="button" className="stop-x nx-press" aria-label="Oprește partajarea" onClick=${function () { self.stop(); }}>${html`<svg className="ico" viewBox="0 0 24 24" aria-hidden="true"><path d="M6 6l12 12M18 6 6 18"></path></svg>`}</button>
        </div>` : null}

        ${S.open ? html`<section className="panel nx-menu" data-hit="1" aria-label="Partajează ecranul">
          <button type="button" className="handle nx-menu nx-press" data-hit="1" aria-label="Restrânge panoul" onClick=${function () { self.close(); }}><${N.Icon} name="chevron-right" size=${16} strokeWidth=${2.5} /></button>
          <div className="p-head">
            <span className="p-mark">${MARK}</span>
            <div className="p-words">
              <h1 className="p-title">Partajează ecranul</h1>
              <span className="p-sub">${connecting ? html`<span className="spin"></span>` : null}${headSub}</span>
            </div>
          </div>

          ${!S.enrolled ? this.renderEnroll() : null}

          ${down ? html`<div className="down">
            <${N.Alert} tone="danger">Nu găsim lista de televizoare. Verifică dacă laptopul e conectat la rețeaua USAMV, apoi încearcă din nou.<//>
            <${N.Button} variant="white" size="lg" block=${true} onClick=${function () { self.retry(); }}>Încearcă din nou<//>
          </div>` : null}

          ${S.enrolled && !down ? html`<div className="p-row">
            <span className="nx-eyebrow">${on ? 'Primesc ecranul tău' : 'Alege televizoarele'}</span>
            ${ready && !on ? html`<button type="button" className="link-btn" onClick=${function () { self.setState({ selected: allOn ? [] : onlineIds.slice(), warn: null, warnText: '' }); }}>${allOn ? 'Deselectează toate' : 'Selectează toate'}</button>` : null}
          </div>` : null}
          ${connecting ? html`<div className="tvs" aria-label="Se încarcă televizoarele">${[0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13].map(function (k) { return html`<span key=${k} className="tv-skel"></span>`; })}</div>` : null}
          ${ready ? html`<div className="tvs-scroll"><div className="tvs">${tvs}</div></div>` : null}
          ${warn && S.enrolled ? html`<${N.Alert} tone="warning">${warn}<//>` : null}

          ${S.enrolled ? html`<div className="p-foot">
            ${on ? html`<span className="p-sum">${'Ecranul tău apare pe ' + nTv(S.sharing.length) + ': ' + S.sharing.map(function (id) { return self.byId(id).name; }).join(', ') + '.'}</span>
              <span className="p-note"><${N.Icon} name="eye" size=${14} />Televizoarele văd tot ecranul tău, fără acest panou.</span>
              <button type="button" className="btn-stop nx-press" onClick=${function () { self.stop(); }}>${XICO}Oprește partajarea</button>`
            : html`<span className="p-sum">${pickSum}</span>
              <${N.Button} variant="accent" size="xl" block=${true} icon="check" disabled=${!ready || n === 0 || starting} onClick=${function () { self.start(); }}>${starting ? 'Se pornește…' : 'Începe partajarea'}<//>
              <span className="p-note"><${N.Icon} name="eye" size=${14} />Administratorii USAMV pot vedea ecranul cât timp îl partajezi.</span>`}
          </div>` : null}
        </section>` : null}

        ${S.toast ? html`<div className="toast-wrap" data-hit="1"><${N.Toast} closeLabel="OK" onClose=${function () { self.setState({ toast: '' }); }}>${S.toast}<//></div>` : null}
      </div>`;
    }
  }

  ReactDOM.createRoot(document.getElementById('root')).render(h(App));
})();
