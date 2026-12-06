/* @ds-bundle: {"format":4,"namespace":"NXS","components":[{"name":"Button"},{"name":"IconButton"},{"name":"Fab"},{"name":"Icon"},{"name":"Pill"},{"name":"Avatar"},{"name":"Brand"},{"name":"TopNav"},{"name":"TabBar"},{"name":"Menu"},{"name":"DayStrip"},{"name":"SearchField"},{"name":"Field"},{"name":"MultiSelect"},{"name":"Checkbox"},{"name":"ToggleChip"},{"name":"Segmented"},{"name":"StatPill"},{"name":"Panel"},{"name":"TimelineBar"},{"name":"CalendarChip"},{"name":"ScheduleBlock"},{"name":"Alert"},{"name":"Toast"},{"name":"Sheet"},{"name":"IssueCard"},{"name":"Backdrop"}]} */
(function () {
  var React = window.React;
  var h = React.createElement;
  var LOGO = '/_blob/0cc33fb3b7908346a8907d57ee7649e1';

  function cx() { var out = []; for (var i = 0; i < arguments.length; i++) if (arguments[i]) out.push(arguments[i]); return out.join(' '); }
  function rgba(hex, a) { var n = parseInt(String(hex).replace('#', ''), 16); return 'rgba(' + ((n >> 16) & 255) + ',' + ((n >> 8) & 255) + ',' + (n & 255) + ',' + a + ')'; }
  function omit(p, keys) { var o = {}; for (var k in p) if (keys.indexOf(k) < 0) o[k] = p[k]; return o; }

  /* ---------- Icon: setul desenat în paginile NXS (24×24, contur 2, capete rotunde) ---------- */
  var PATHS = {
    calendar: [['rect', { x: 3, y: 4.5, width: 18, height: 16, rx: 3 }], ['path', { d: 'M3 9.5h18M8 2.5v4M16 2.5v4' }]],
    'calendar-grid': [['rect', { x: 3, y: 4.5, width: 18, height: 16, rx: 3 }], ['path', { d: 'M3 9.5h18M8 2.5v4M16 2.5v4M7.5 13.5h.01M12 13.5h.01M16.5 13.5h.01M7.5 17h.01M12 17h.01' }]],
    timeline: [['rect', { x: 3, y: 4, width: 10, height: 4, rx: 2 }], ['rect', { x: 8, y: 10, width: 13, height: 4, rx: 2 }], ['rect', { x: 5, y: 16, width: 8, height: 4, rx: 2 }]],
    clock: [['circle', { cx: 12, cy: 12, r: 9 }], ['path', { d: 'M12 7v5l3 2' }]],
    team: [['circle', { cx: 9, cy: 8, r: 3.5 }], ['path', { d: 'M2.5 20c.8-3.6 3.4-5.5 6.5-5.5s5.7 1.9 6.5 5.5M16 4.8a3.5 3.5 0 0 1 0 6.4M18 14.8c1.9.8 3 2.6 3.5 5.2' }]],
    alert: [['path', { d: 'M12 3.5 2.5 20h19L12 3.5z' }], ['path', { d: 'M12 10v4.5M12 17.5v.01' }]],
    exclaim: [['path', { d: 'M12 7v6M12 17v.01' }]],
    bell: [['path', { d: 'M6 16v-5a6 6 0 1 1 12 0v5l1.5 2h-15L6 16z' }], ['path', { d: 'M10 20.5a2 2 0 0 0 4 0' }]],
    'chevron-down': [['path', { d: 'm6 9 6 6 6-6' }]],
    'chevron-left': [['path', { d: 'm15 6-6 6 6 6' }]],
    'chevron-right': [['path', { d: 'm9 6 6 6-6 6' }]],
    back: [['path', { d: 'M15 5l-7 7 7 7' }]],
    plus: [['path', { d: 'M12 5v14M5 12h14' }]],
    close: [['path', { d: 'M6 6l12 12M18 6 6 18' }]],
    search: [['circle', { cx: 11, cy: 11, r: 7 }], ['path', { d: 'm20 20-4-4' }]],
    check: [['path', { d: 'm5 12.5 4.5 4.5L19 7.5' }]],
    eye: [['path', { d: 'M2 12s3.6-7 10-7 10 7 10 7-3.6 7-10 7S2 12 2 12z' }], ['circle', { cx: 12, cy: 12, r: 3 }]],
    logout: [['path', { d: 'M15 4h3a2 2 0 0 1 2 2v12a2 2 0 0 1-2 2h-3M10 16l-4-4 4-4M6 12h10' }]],
    'arrow-right': [['path', { d: 'M5 12h14M13 6l6 6-6 6' }]]
  };
  function Icon(p) {
    var parts = PATHS[p.name] || PATHS.plus, size = p.size || 14;
    return h('svg', { width: size, height: size, viewBox: '0 0 24 24', fill: 'none', stroke: p.color || 'currentColor', strokeWidth: p.strokeWidth || 2,
      strokeLinecap: 'round', strokeLinejoin: 'round', 'aria-hidden': 'true', className: p.className, style: p.style },
      parts.map(function (q, i) { return h(q[0], Object.assign({ key: i }, q[1])); }));
  }
  Icon.names = Object.keys(PATHS);

  /* ---------- Acțiuni ---------- */
  function Button(p) {
    var v = p.variant || 'glass', s = p.size || 'md';
    var rest = omit(p, ['variant', 'size', 'icon', 'iconRight', 'block', 'href', 'children', 'className']);
    var kids = [p.icon ? h(Icon, { key: 'i', name: p.icon, size: s === 'sm' ? 10 : (v === 'calendar' ? 16 : 12), strokeWidth: v === 'accent' && p.icon === 'plus' ? 3 : 2.4 }) : null, p.children,
      p.iconRight ? h(Icon, { key: 'r', name: p.iconRight, size: 14, strokeWidth: 2.4 }) : null];
    var cls = cx('nx-btn', 'nx-press', 'nx-btn-' + v, s !== 'md' && 'nx-btn-' + s, p.block && 'nx-btn-block', p.className);
    if (p.href) return h('a', Object.assign({ href: p.href, className: cls }, rest), kids);
    return h('button', Object.assign({ type: 'button', className: cls }, rest), kids);
  }
  function IconButton(p) {
    var size = p.size || 44, v = p.variant || 'glass';
    var rest = omit(p, ['variant', 'size', 'icon', 'label', 'iconSize', 'className', 'style']);
    return h('button', Object.assign({ type: 'button', 'aria-label': p.label, className: cx('nx-icon-btn', 'nx-press', 'nx-icon-btn-' + v, p.className),
      style: Object.assign({ width: size, height: size }, p.style) }, rest),
      h(Icon, { name: p.icon || 'close', size: p.iconSize || (size >= 44 ? 16 : 14), strokeWidth: 2.4 }));
  }
  function Fab(p) {
    var rest = omit(p, ['label', 'className']);
    return h('button', Object.assign({ type: 'button', 'aria-label': p.label || 'Adaugă', 'aria-haspopup': 'dialog', className: cx('nx-fab', 'nx-press', p.className) }, rest),
      h(Icon, { name: 'plus', size: 24, strokeWidth: 2.8 }));
  }

  /* ---------- Afișare ---------- */
  function CountBadge(p) {
    return h('span', { className: cx('nx-count', p.large && 'nx-count-lg'), 'aria-label': p.label || (p.count + ' probleme') }, p.count);
  }
  function Pill(p) {
    return h('span', { className: cx('nx-pill', 'nx-pill-' + (p.tone || 'neutral'), p.large && 'nx-pill-lg') },
      p.icon ? h(Icon, { name: p.icon, size: 12, strokeWidth: 3 }) : null,
      p.dot ? h('span', { className: 'nx-dot', style: { width: 7, height: 7, background: p.dot } }) : null, p.children);
  }
  function MetaChip(p) {
    return h('span', { className: 'nx-meta' },
      p.icon ? h(Icon, { name: p.icon, size: 10, strokeWidth: 2.4 }) : null,
      p.dot ? h('span', { className: 'nx-dot', style: { width: 7, height: 7, background: p.dot } }) : null,
      h('span', { className: 'nx-num' }, p.children));
  }
  function Avatar(p) {
    var size = p.size || 28;
    return h('span', { className: 'nx-avatar', title: p.name, style: { width: size, height: size, background: p.color || '#a63232', fontSize: Math.max(8, Math.round(size * 0.34)) } }, p.initials);
  }
  function AvatarStack(p) {
    var list = (p.people || []).slice(0, p.max || 3);
    return h('span', { className: 'nx-avatar-stack' }, list.map(function (x, i) { return h(Avatar, Object.assign({ key: i, size: p.size || 24 }, x)); }));
  }
  function PersonChip(p) {
    return h('span', { className: 'nx-person' }, h(Avatar, { initials: p.initials, color: p.color, size: 20 }), p.name);
  }
  function Brand(p) {
    return h(p.href ? 'a' : 'span', { href: p.href, className: 'nx-brand', 'aria-label': 'Nexus Production' },
      h('img', { src: p.logoSrc || LOGO, alt: '' }),
      h('span', { className: 'nx-brand-words' }, h('span', { className: 'nx-brand-name' }, 'Nexus'), h('span', { className: 'nx-brand-sub' }, 'PRODUCTION')));
  }

  /* ---------- Navigare ---------- */
  function navIcon(it, size) {
    return h('span', { className: 'nx-navicon' }, h(Icon, { name: it.icon, size: size }), it.badge ? h(CountBadge, { count: it.badge }) : null);
  }
  function TopNav(p) {
    return h('nav', { 'aria-label': p.label || 'Navigare principală', className: cx('nx-topnav', 'nx-glass', 'nx-noscroll') },
      (p.items || []).map(function (it, i) {
        return h('a', { key: i, href: it.href || '#', className: 'nx-navlink nx-press', 'aria-current': it.current ? 'page' : undefined, onClick: it.onClick }, navIcon(it, 14), it.label);
      }));
  }
  function TabBar(p) {
    return h('nav', { 'aria-label': p.label || 'Navigare', className: cx('nx-tabbar', p.fixed && 'nx-tabbar-fixed') },
      (p.items || []).map(function (it, i) {
        return h('a', { key: i, href: it.href || '#', className: 'nx-tab nx-press', 'aria-current': it.current ? 'page' : undefined, onClick: it.onClick }, navIcon(it, 20), it.short || it.label);
      }));
  }
  function ProfileButton(p) {
    return h('button', { type: 'button', className: 'nx-profile nx-press', onClick: p.onClick, 'aria-haspopup': 'true', 'aria-expanded': p.open ? 'true' : 'false' },
      h('span', { className: 'nx-profile-words' }, h('span', { className: 'nx-profile-name' }, p.name), h('span', { className: 'nx-profile-role' }, p.role)),
      h(Icon, { name: 'chevron-down', size: 10, strokeWidth: 2.5, color: 'rgba(255,255,255,0.6)', className: cx('nx-chev', p.open && 'nx-chev-open') }));
  }
  function Menu(p) {
    return h('div', { role: p.role || 'menu', 'aria-label': p.label || p.title, className: cx('nx-menu', p.align === 'left' && 'nx-menu-left'), style: Object.assign({ width: p.width || 260 }, p.style) },
      p.title ? h('span', { className: 'nx-menu-title' }, p.title) : null, p.children);
  }
  function MenuItem(p) {
    var Tag = p.href ? 'a' : 'button';
    if (p.separator) return h('span', { className: 'nx-menu-sep', 'aria-hidden': 'true' });
    return h(Tag, { href: p.href, type: p.href ? undefined : 'button', onClick: p.onClick, 'aria-current': p.current ? 'page' : undefined,
      className: cx('nx-menu-item', 'nx-press', p.tone === 'danger' && 'nx-menu-item-danger') },
      p.icon ? h(Icon, { name: p.icon, size: 18 }) : null, p.children, p.badge ? h(CountBadge, { count: p.badge, large: true }) : null);
  }

  /* ---------- Banda de zile ---------- */
  function DayStrip(p) {
    var ref = React.useRef(null), days = p.days || [];
    React.useEffect(function () {
      var el = ref.current; if (!el) return;
      var c = el.querySelector('[data-day="' + p.value + '"]'); if (!c) return;
      el.scrollLeft = c.offsetLeft - (el.clientWidth - c.offsetWidth) / 2;
    }, [p.value]);
    return h('div', { className: cx('nx-strip', 'nx-glass') },
      h('button', { type: 'button', className: 'nx-icon-btn nx-icon-btn-glass nx-strip-arrow nx-press', 'aria-label': 'Ziua anterioară', onClick: p.onPrev }, h(Icon, { name: 'chevron-left', size: 16, strokeWidth: 2.4 })),
      h('div', { ref: ref, role: 'group', 'aria-label': p.label || 'Alege ziua', className: 'nx-strip-days nx-noscroll' },
        days.map(function (d) {
          var on = d.num === p.value;
          return h('button', { key: d.num, type: 'button', 'data-day': d.num, 'aria-pressed': on ? 'true' : 'false', 'aria-label': d.aria,
            className: cx('nx-day', 'nx-press', d.today && 'nx-day-today'), onClick: function () { p.onChange && p.onChange(d.num); } },
            h('span', { className: 'nx-day-dow' }, d.today ? 'AZI' : d.dow),
            h('span', { className: 'nx-day-num' }, d.num),
            h('span', { className: 'nx-day-dots' }, (d.dots || []).map(function (c, i) { return h('span', { key: i, style: { background: c } }); })));
        })),
      h('button', { type: 'button', className: 'nx-icon-btn nx-icon-btn-white nx-strip-arrow nx-press', 'aria-label': 'Ziua următoare', onClick: p.onNext }, h(Icon, { name: 'chevron-right', size: 16, strokeWidth: 2.4 })));
  }

  /* ---------- Câmpuri ---------- */
  function SearchField(p) {
    var rest = omit(p, ['label', 'className', 'style']);
    return h('label', { className: cx('nx-search', 'nx-glass-chip', p.className), style: p.style },
      h(Icon, { name: 'search', size: 15 }), h('span', { className: 'nx-sr' }, p.label || 'Caută'),
      h('input', Object.assign({ type: 'search' }, rest)));
  }
  function Field(p) {
    return h('label', { className: 'nx-field', htmlFor: p.htmlFor },
      h('span', { className: 'nx-field-label' }, p.label), p.children,
      p.error ? h('span', { className: 'nx-field-error', role: 'alert' }, p.error) : null);
  }
  function Input(p) { return h('input', Object.assign({ type: 'text' }, omit(p, ['auth', 'className']), { className: cx('nx-input', p.auth && 'nx-input-auth', p.className) })); }
  function Select(p) {
    return h('select', Object.assign({}, omit(p, ['options', 'className']), { className: cx('nx-input', p.className) }),
      (p.options || []).map(function (o) { return typeof o === 'string' ? h('option', { key: o, value: o }, o) : h('option', { key: o.value, value: o.value }, o.label); }));
  }
  function Textarea(p) { return h('textarea', Object.assign({ rows: 3 }, omit(p, ['className']), { className: cx('nx-input', p.className) })); }

  function Checkbox(p) {
    return h('span', { className: cx('nx-check', p.checked && 'nx-check-on'), 'aria-hidden': 'true' },
      p.checked ? h(Icon, { name: 'check', size: 11, strokeWidth: 3.5, color: '#000000' }) : null);
  }
  function CheckItem(p) {
    return h('button', { type: 'button', className: 'nx-ck', 'aria-pressed': p.done ? 'true' : 'false', onClick: p.onToggle },
      h('span', { className: 'nx-ck-box' }, p.done ? h(Icon, { name: 'check', size: 9, strokeWidth: 4, color: '#ffffff' }) : null),
      h('span', { className: 'nx-ck-text' }, p.children));
  }

  function MultiSelect(p) {
    var st = React.useState(!!p.defaultOpen), open = st[0], setOpen = st[1];
    var items = p.items || [], sel = p.value || [], all = sel.length === 0;
    function set(n) { p.onChange && p.onChange(n.length >= items.length ? [] : n); }
    var chosen = all ? items : items.filter(function (it) { return sel.indexOf(it.id) >= 0; });
    var label = all ? (p.allLabel || 'Toate') : (chosen.length === 1 ? chosen[0].n : chosen.length + ' ' + (p.unitPlural || 'selectate'));
    var opts = [{ id: null, n: p.allLabel || 'Toate', on: all }].concat(items.map(function (it) { return Object.assign({ on: !all && sel.indexOf(it.id) >= 0 }, it); }));
    return h('div', { className: 'nx-dd' },
      h('button', { type: 'button', className: 'nx-dd-btn nx-glass-chip nx-press', 'aria-haspopup': 'true', 'aria-expanded': open ? 'true' : 'false', onClick: function () { setOpen(!open); } },
        h('span', { className: 'nx-dd-dots' }, chosen.slice(0, 4).map(function (it, i) { return h('span', { key: i, className: 'nx-dot', style: { background: it.c } }); })),
        label, h(Icon, { name: 'chevron-down', size: 10, strokeWidth: 2.6, color: 'rgba(255,255,255,0.7)', className: cx('nx-chev', open && 'nx-chev-open') })),
      open ? h('div', { role: 'dialog', 'aria-label': p.title, className: 'nx-menu nx-menu-left nx-dd-pop' },
        h('span', { className: 'nx-menu-title' }, p.title),
        opts.map(function (o, i) {
          return h('button', { key: i, type: 'button', className: 'nx-opt', 'aria-pressed': o.on ? 'true' : 'false',
            onClick: function () { if (o.id === null) set([]); else set(sel.indexOf(o.id) >= 0 ? sel.filter(function (x) { return x !== o.id; }) : sel.concat([o.id])); } },
            h(Checkbox, { checked: o.on }), h('span', { className: 'nx-dot', style: { background: o.c || 'transparent' } }),
            h('span', { className: 'nx-opt-name' }, o.n), o.meta ? h('span', { className: 'nx-opt-meta' }, o.meta) : null);
        }),
        h(Button, { variant: 'white', size: 'sm', className: 'nx-dd-done', onClick: function () { setOpen(false); } }, 'Gata')) : null);
  }

  function ToggleChip(p) {
    return h('button', { type: 'button', className: 'nx-toggle nx-press', 'aria-pressed': p.pressed ? 'true' : 'false', onClick: p.onClick },
      h('span', { className: 'nx-dot', style: { background: p.dot || 'var(--info)' } }), p.children);
  }
  function Segmented(p) {
    return h('div', { role: 'group', 'aria-label': p.label, className: 'nx-seg' },
      (p.options || []).map(function (o) {
        var on = o.value === p.value;
        return h('button', { key: o.value, type: 'button', className: 'nx-press', 'aria-pressed': on ? 'true' : 'false', onClick: function () { p.onChange && p.onChange(o.value); } }, o.label);
      }));
  }
  function StatPill(p) {
    var tone = p.tone || 'neutral', dot = tone === 'warning' ? 'var(--warning)' : (tone === 'danger' ? 'var(--danger)' : null);
    return h(p.href ? 'a' : 'span', { href: p.href, className: cx('nx-stat', tone !== 'neutral' && 'nx-stat-' + tone) },
      dot ? h('span', { className: 'nx-dot', style: { width: 7, height: 7, background: dot } }) : null,
      h('strong', null, p.value), p.label);
  }

  /* ---------- Panouri și timeline ---------- */
  function Panel(p) {
    return h('section', { 'aria-label': p.label || p.title, className: cx('nx-panel', 'nx-glass', p.className), style: p.style },
      p.title || p.date || p.aside ? h('div', { className: 'nx-panel-head' },
        h('div', { style: { display: 'flex', flexDirection: 'column', gap: 5 } }, h('span', { className: 'nx-panel-title' }, p.title), p.badge || null),
        p.date ? h('span', { className: 'nx-panel-date' }, p.date) : null,
        p.aside ? h('span', { style: { fontSize: 12, color: 'var(--label-field)' } }, p.aside) : null) : null,
      p.padded ? h('div', { className: 'nx-panel-body' }, p.children) : p.children);
  }
  function pct(v, a, b) { return ((v - a) / (b - a) * 100).toFixed(3) + '%'; }
  function HourAxis(p) {
    var from = p.from == null ? 0 : p.from, to = p.to == null ? 24 : p.to, cols = [];
    for (var i = from; i < to; i++) {
      var now = p.now != null && Math.floor(p.now) === i;
      cols.push(h('span', { key: i, className: now ? 'nx-hour-now nx-num' : 'nx-num', style: { left: pct(i, from, to), width: pct(from + 1, from, to) } }, String(i).padStart(2, '0')));
    }
    return h('div', { className: 'nx-hours', 'aria-hidden': 'true' }, cols);
  }
  function TimelineBar(p) {
    var kind = p.kind || 'task', c = p.color || '#ff7373';
    var pos = { left: p.left, width: p.width };
    if (kind === 'conflict') return h('span', { className: 'nx-bar-conflict', style: pos, 'aria-label': p.label || 'Suprapunere' });
    if (kind === 'uncovered') return h('span', { className: 'nx-bar nx-bar-uncovered', style: pos },
      h('span', { className: 'nx-dot', style: { width: 7, height: 7, background: 'var(--warning)' } }), h('span', { className: 'nx-bar-title', style: { fontSize: 11 } }, p.title), h('span', { className: 'nx-bar-time nx-num' }, p.time));
    if (kind === 'event') return h('span', { className: 'nx-bar nx-bar-event', style: Object.assign({ background: rgba(c, 0.10), border: '1px solid ' + rgba(c, 0.45) }, pos) },
      h('span', { className: 'nx-bar-title' }, p.title), h('span', { className: 'nx-bar-time nx-num' }, p.time),
      p.mine ? h(Pill, { tone: 'info' }, p.mine + ' pentru tine') : null);
    var border = p.selected ? '1.5px solid var(--accent)' : (p.mine ? '1.5px solid var(--info)' : '1px solid ' + rgba(c, 0.6));
    return h('button', { type: 'button', className: 'nx-bar nx-bar-task nx-press', 'aria-pressed': p.selected ? 'true' : 'false', onClick: p.onClick,
      'aria-label': p.title + ', ' + p.time + (p.total ? ', ' + p.done + ' din ' + p.total + ' bifate' : ''),
      style: Object.assign({ background: rgba(c, p.selected ? 0.36 : 0.22), border: border }, pos) },
      p.people ? h(AvatarStack, { people: p.people, size: 24 }) : null,
      h('span', { className: 'nx-bar-title', style: { paddingLeft: 8 } }, p.title),
      p.total ? h('span', { className: 'nx-bar-progress' }, p.done + '/' + p.total) : null);
  }
  function CalendarChip(p) {
    var c = p.color || '#ff7373';
    return h('button', { type: 'button', title: p.children, onClick: p.onClick, className: cx('nx-cal-chip', p.mine && 'nx-cal-chip-mine'),
      style: { background: p.mine ? c : rgba(c, 0.14), border: '1px solid ' + rgba(c, p.mine ? 1 : 0.65) } }, p.children);
  }
  function ScheduleBlock(p) {
    var c = p.color || '#ff7373', hh = p.hourHeight || 60, s = Math.max(0, p.start), e = Math.min(24, Math.max(p.end, p.start + 0.25)), dur = e - s;
    var lanes = p.lanes || 1, lane = p.lane || 0, tall = dur >= 0.75;
    var style = p.top != null ? {} : {
      top: (s * hh + 1) + 'px', height: Math.max(22, dur * hh - 3) + 'px',
      left: 'calc(68px + (100% - 68px) * ' + lane + ' / ' + lanes + ')', width: 'calc((100% - 68px) / ' + lanes + ' - 4px)'
    };
    return h('button', { type: 'button', onClick: p.onClick, 'aria-label': p.title + ', ' + p.time + (p.meta ? ', ' + p.meta : ''),
      className: cx('nx-block', !tall && 'nx-block-short', p.focus && 'nx-block-focus'),
      style: Object.assign(style, { background: rgba(c, p.mine ? 0.52 : 0.16), border: '1px solid ' + rgba(c, p.mine ? 0.95 : 0.45), borderLeft: '4px solid ' + c }, p.style) },
      h('span', { className: 'nx-block-sticky' },
        h('span', { className: 'nx-block-title', style: { whiteSpace: tall && lanes > 1 ? 'normal' : 'nowrap' } }, tall ? p.title : p.title + ' · ' + String(p.time).split('–')[0]),
        tall ? h('span', { className: 'nx-block-line nx-num' }, p.time) : null,
        tall && p.meta ? h('span', { className: 'nx-block-line' }, p.meta) : null));
  }
  function NowLine(p) {
    return h('div', { className: 'nx-nowline', 'aria-hidden': 'true', style: { top: p.top } },
      h('span', { className: 'nx-nowline-pill' }, p.time), h('span', { className: 'nx-nowline-dot' }), h('span', { className: 'nx-nowline-line' }));
  }

  /* ---------- Feedback ---------- */
  function Alert(p) {
    var tone = p.tone || 'danger';
    return h('div', { role: 'status', className: cx('nx-alert', 'nx-alert-' + tone) },
      h(Icon, { name: 'alert', size: 16, color: tone === 'danger' ? 'var(--danger-text)' : 'var(--warning-text)' }), h('span', null, p.children));
  }
  function Toast(p) {
    return h('div', { role: 'status', className: cx('nx-toast', p.fixed && 'nx-toast-fixed') },
      h('span', { className: 'nx-toast-icon' }, h(Icon, { name: 'check', size: 12, strokeWidth: 3 })),
      h('span', { className: 'nx-toast-text' }, p.children),
      h('button', { type: 'button', className: 'nx-toast-ok nx-press', onClick: p.onClose }, p.closeLabel || 'OK'));
  }
  function Sheet(p) {
    var body = h(p.onSubmit ? 'form' : 'div', { role: 'dialog', 'aria-modal': p.inline ? undefined : 'true', 'aria-label': p.title, noValidate: true,
      onSubmit: p.onSubmit, className: 'nx-sheet nx-menu', style: { padding: 'var(--gap-22)', gap: 'var(--gap-16)', borderRadius: 'var(--radius-card)' } },
      h('div', { className: 'nx-sheet-head' },
        h('div', { style: { minWidth: 0 } }, p.eyebrow ? h('span', { className: 'nx-eyebrow' }, p.eyebrow) : null, h('h2', { className: 'nx-sheet-title' }, p.title)),
        p.onClose ? h(IconButton, { variant: 'subtle', size: 40, icon: 'close', iconSize: 14, label: 'Închide', onClick: p.onClose }) : null),
      p.children, p.footer ? h('div', { className: 'nx-sheet-foot' }, p.footer) : null);
    if (p.inline) return body;
    return h('div', { className: 'nx-sheet-wrap' },
      h('button', { type: 'button', 'aria-label': 'Închide', tabIndex: -1, onClick: p.onClose, style: { position: 'absolute', inset: 0, border: 0, padding: 0, background: 'transparent', cursor: 'default' } }), body);
  }
  var ISSUE = { overlap: { c: 'var(--danger)', t: 'Suprapunere', border: 'rgba(255,69,58,0.45)' }, missing: { c: 'var(--warning)', t: 'Rol neacoperit', border: 'rgba(255,159,10,0.45)' }, request: { c: 'var(--info)', t: 'Cerere', border: 'var(--hairline)' } };
  function IssueCard(p) {
    var k = ISSUE[p.kind || 'overlap'];
    return h('article', { className: 'nx-issue nx-glass', style: { borderColor: p.resolved ? 'var(--hairline)' : k.border, opacity: p.resolved ? 0.7 : 1 } },
      h('div', { className: 'nx-issue-head' },
        h('span', { className: 'nx-issue-icon', style: { background: k.c } }, h(Icon, { name: 'exclaim', size: 16, strokeWidth: 2.6 })),
        h('div', { className: 'nx-issue-words' },
          h('span', { className: 'nx-issue-kind', style: { color: k.c } }, p.kindLabel || k.t),
          h('h2', { className: 'nx-issue-title' }, p.title), p.meta ? h('span', { className: 'nx-issue-meta' }, p.meta) : null),
        p.resolved ? h(Pill, { tone: 'success', icon: 'check', large: true }, p.resolved) : null),
      p.message ? h('p', { className: 'nx-bubble' }, p.message) : null, p.children);
  }
  function Backdrop(p) {
    return h('div', { className: 'nx-backdrop', 'aria-hidden': 'true' },
      p.logo === false ? null : h('img', { src: p.logoSrc || LOGO, alt: '' }),
      h('span', { style: { left: -46, top: 818, width: 340, height: 358, background: 'var(--glow-teal)' } }),
      h('span', { style: { left: '19%', top: -72, width: '62%', height: 239, background: 'var(--glow-teal)' } }),
      h('span', { style: { right: -86, top: -72, width: 306, height: 239, background: 'var(--glow-blue)' } }),
      h('span', { style: { right: -69, top: 1100, width: 306, height: 239, background: 'var(--glow-white)' } }));
  }

  var NXS = { Button: Button, IconButton: IconButton, Fab: Fab, Icon: Icon, CountBadge: CountBadge, Pill: Pill, MetaChip: MetaChip, Avatar: Avatar, AvatarStack: AvatarStack,
    PersonChip: PersonChip, Brand: Brand, TopNav: TopNav, TabBar: TabBar, ProfileButton: ProfileButton, Menu: Menu, MenuItem: MenuItem, DayStrip: DayStrip,
    SearchField: SearchField, Field: Field, Input: Input, Select: Select, Textarea: Textarea, MultiSelect: MultiSelect, Checkbox: Checkbox, CheckItem: CheckItem,
    ToggleChip: ToggleChip, Segmented: Segmented, StatPill: StatPill, Panel: Panel, HourAxis: HourAxis, TimelineBar: TimelineBar, CalendarChip: CalendarChip,
    ScheduleBlock: ScheduleBlock, NowLine: NowLine, Alert: Alert, Toast: Toast, Sheet: Sheet, IssueCard: IssueCard, Backdrop: Backdrop,
    util: { rgba: rgba, pct: pct } };
  window.NXS = Object.assign(window.NXS || {}, NXS);
})();
