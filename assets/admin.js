(function () {
  'use strict';

  var API = (window.ZENITH_API_BASE || 'https://zenith-boost-api.onrender.com').replace(/\/$/, '');
  var $ = function (id) { return document.getElementById(id); };

  /* ---------- helpers ---------- */
  function esc(s) {
    return String(s == null ? '' : s).replace(/[&<>"']/g, function (c) {
      return { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c];
    });
  }
  function money(n) {
    if (n == null || n === '' || isNaN(Number(n))) return '—';
    return '₦' + Number(n).toLocaleString('en-NG', { minimumFractionDigits: 2, maximumFractionDigits: 2 });
  }
  function dt(v) {
    if (!v) return '—';
    var d = new Date(v);
    if (isNaN(d)) return esc(v);
    return d.toLocaleString('en-NG', { day: '2-digit', month: 'short', hour: '2-digit', minute: '2-digit' });
  }
  function until(v) {
    if (!v) return '';
    var ms = new Date(v) - Date.now();
    if (isNaN(ms)) return '';
    if (ms <= 0) return 'expired';
    var m = Math.round(ms / 60000);
    return m >= 60 ? 'in ' + Math.floor(m / 60) + 'h ' + (m % 60) + 'm' : 'in ' + m + 'm';
  }
  var TONE = {
    ok: ['verified', 'completed', 'refunded', 'delivered', 'complete', 'success'],
    info: ['active', 'ready', 'processing', 'pending', 'in progress', 'submitting', 'submitting to provider'],
    warn: ['submitted', 'payment submitted', 'awaiting payment', 'awaiting payment verification', 'review required', 'partial', 'payment verified - submitting'],
    bad: ['rejected', 'failed', 'submission uncertain', 'payment rejected', 'submission failed', 'provider rejected'],
    neutral: ['cancelled', 'canceled', 'expired', 'none', 'archived']
  };
  function badge(text, prefix) {
    if (text == null || text === '') return '<span class="badge">—</span>';
    var t = String(text).toLowerCase(), tone = '';
    Object.keys(TONE).some(function (k) { if (TONE[k].indexOf(t) > -1) { tone = k === 'neutral' ? '' : k; return true; } });
    return '<span class="badge ' + tone + '">' + esc((prefix || '') + text) + '</span>';
  }
  var ICON = {
    home: '<path d="M3 11l9-8 9 8M5 10v10h5v-6h4v6h5V10"/>',
    users: '<circle cx="9" cy="8" r="3.5"/><path d="M2.5 20c.6-3.6 3.2-5.5 6.5-5.5s5.9 1.9 6.5 5.5M16 4.8a3.5 3.5 0 010 6.4M18 14.8c2 .6 3.3 2.3 3.7 5.2"/>',
    card: '<rect x="3" y="5" width="18" height="14" rx="2.5"/><path d="M3 10h18M7 15h4"/>',
    phone: '<rect x="7" y="2.5" width="10" height="19" rx="2.5"/><path d="M11 18.5h2"/>',
    list: '<path d="M8 6h12M8 12h12M8 18h12M4 6h.01M4 12h.01M4 18h.01"/>',
    pulse: '<path d="M3 12h4l2.5-6 4 12 2.5-6H21"/>',
    scale: '<path d="M12 3v18M5 7h14M5 7l-3 7a3.5 3.5 0 006 0L5 7zM19 7l-3 7a3.5 3.5 0 006 0l-3-7z"/>',
    tag: '<path d="M3 12V4h8l10 10-8 8L3 12z"/><circle cx="7.5" cy="8.5" r="1.2"/>',
    cart: '<path d="M3 4h2.5l2 11h10l2-8H7"/><circle cx="9" cy="19.5" r="1.4"/><circle cx="17" cy="19.5" r="1.4"/>',
    wallet: '<rect x="3" y="6" width="18" height="13" rx="2.5"/><path d="M3 10h18M16 14.5h2"/>',
    mega: '<path d="M4 10v4h3l7 4V6L7 10H4zM17.5 9a4 4 0 010 6"/>',
    gear: '<circle cx="12" cy="12" r="3"/><path d="M12 2.5v3M12 18.5v3M2.5 12h3M18.5 12h3M5.3 5.3l2.1 2.1M16.6 16.6l2.1 2.1M18.7 5.3l-2.1 2.1M7.4 16.6l-2.1 2.1"/>',
    info: '<circle cx="12" cy="12" r="9"/><path d="M12 11v5M12 8h.01"/>',
    warn: '<path d="M12 3l10 18H2L12 3zM12 10v5M12 18h.01"/>'
  };
  function icon(name, size) {
    size = size || 18;
    return '<svg viewBox="0 0 24 24" width="' + size + '" height="' + size + '" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">' + ICON[name] + '</svg>';
  }

  /* ---------- API ---------- */
  function api(path, opts) {
    opts = opts || {};
    var ctrl = new AbortController();
    var timer = setTimeout(function () { ctrl.abort(); }, opts.timeout || 25000);
    var init = { method: opts.method || 'GET', credentials: 'include', signal: ctrl.signal, headers: { 'Content-Type': 'application/json' } };
    if (opts.body !== undefined) init.body = JSON.stringify(opts.body);
    return fetch(API + path, init).then(function (r) {
      return r.text().then(function (txt) {
        var d = {};
        try { d = txt ? JSON.parse(txt) : {}; } catch (e) { d = {}; }
        if (!r.ok) {
          var err = new Error(d.message || d.error || 'Request failed (' + r.status + ').');
          err.status = r.status; err.data = d;
          throw err;
        }
        return d;
      });
    }).catch(function (e) {
      if (e.name === 'AbortError') {
        var t = new Error('The server is taking too long to respond (it may be waking up). Please try again in a moment.');
        t.status = 0; throw t;
      }
      if (e instanceof TypeError) {
        var n = new Error('Could not reach the server. Check your connection and try again.');
        n.status = 0; throw n;
      }
      throw e;
    }).then(function (d) { clearTimeout(timer); return d; }, function (e) { clearTimeout(timer); throw e; });
  }
  function post(path, body) { return api(path, { method: 'POST', body: body || {} }); }

  /* ---------- toasts / busy ---------- */
  function toast(msg, kind) {
    var t = document.createElement('div');
    t.className = 'toast ' + (kind || '');
    t.textContent = msg;
    $('toasts').appendChild(t);
    setTimeout(function () { t.classList.add('out'); setTimeout(function () { t.remove(); }, 220); }, kind === 'err' ? 6500 : 3800);
  }
  function busy(btn, promise) {
    if (btn) btn.classList.add('is-busy');
    var done = function () { if (btn) btn.classList.remove('is-busy'); };
    promise.then(done, done);
    return promise;
  }
  function fail(e) { toast(e && e.message ? e.message : 'Something went wrong.', 'err'); }

  /* ---------- modal ---------- */
  function modal(cfg) {
    return new Promise(function (resolve) {
      var root = $('modalRoot');
      var prevFocus = document.activeElement;
      var fields = (cfg.fields || []).map(function (f) {
        var id = 'mf_' + f.name;
        var input = f.type === 'textarea'
          ? '<textarea id="' + id + '" name="' + esc(f.name) + '" placeholder="' + esc(f.placeholder || '') + '">' + esc(f.value || '') + '</textarea>'
          : '<input id="' + id + '" name="' + esc(f.name) + '" type="' + (f.type || 'text') + '" ' + (f.step ? 'step="' + f.step + '" ' : '') + 'value="' + esc(f.value == null ? '' : f.value) + '" placeholder="' + esc(f.placeholder || '') + '" autocomplete="off">';
        return '<label class="field"><span>' + esc(f.label) + (f.required ? '' : '<em class="hint">optional</em>') + '</span>' + input + '</label>';
      }).join('');
      root.innerHTML = '<div class="modal-bg" role="presentation"><form class="modal" role="dialog" aria-modal="true" aria-labelledby="mTitle" novalidate>' +
        '<h2 id="mTitle">' + esc(cfg.title) + '</h2>' +
        (cfg.body ? '<p class="body ' + (cfg.strong ? 'strong' : '') + '">' + cfg.body + '</p>' : '') +
        fields + '<p class="form-msg" id="mErr" role="alert"></p>' +
        '<div class="modal-actions"><button type="button" class="btn" data-m="cancel">Cancel</button>' +
        '<button type="submit" class="btn ' + (cfg.tone === 'danger' ? 'danger solid' : cfg.tone === 'ok' ? 'ok' : 'primary') + '">' + esc(cfg.confirm || 'Confirm') + '</button></div></form></div>';
      var form = root.querySelector('form');
      var first = form.querySelector('input,textarea');
      setTimeout(function () { (first || form.querySelector('[type=submit]')).focus(); }, 30);
      function close(v) {
        document.removeEventListener('keydown', onKey, true);
        root.innerHTML = '';
        if (prevFocus && prevFocus.focus) { try { prevFocus.focus(); } catch (e) {} }
        resolve(v);
      }
      function onKey(e) { if (e.key === 'Escape') { e.stopPropagation(); close(null); } }
      document.addEventListener('keydown', onKey, true);
      root.querySelector('.modal-bg').addEventListener('mousedown', function (e) { if (e.target.classList.contains('modal-bg')) close(null); });
      form.querySelector('[data-m=cancel]').onclick = function () { close(null); };
      form.onsubmit = function (e) {
        e.preventDefault();
        var out = {};
        for (var i = 0; i < (cfg.fields || []).length; i++) {
          var f = cfg.fields[i], el = form.elements[f.name], v = (el.value || '').trim();
          if (f.required && !v) { $('mErr').textContent = f.label + ' is required.'; el.focus(); return; }
          out[f.name] = v;
        }
        if (cfg.validate) { var m = cfg.validate(out); if (m) { $('mErr').textContent = m; return; } }
        close(out);
      };
    });
  }

  /* ---------- drawer ---------- */
  var drawerKeyHandler = null;
  function openDrawer(title) {
    var root = $('drawerRoot');
    root.innerHTML = '<div class="drawer-bg"></div><aside class="drawer" role="dialog" aria-modal="true" aria-labelledby="dTitle"><div class="drawer-head"><h2 id="dTitle">' + esc(title) + '</h2>' +
      '<button class="icon-btn" type="button" id="dClose" aria-label="Close">' + '<svg viewBox="0 0 24 24" width="20" height="20" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"><path d="M6 6l12 12M18 6L6 18"/></svg></button></div><div class="drawer-body" id="dBody"></div></aside>';
    root.querySelector('.drawer-bg').onclick = closeDrawer;
    $('dClose').onclick = closeDrawer;
    drawerKeyHandler = function (e) { if (e.key === 'Escape' && !$('modalRoot').firstChild) closeDrawer(); };
    document.addEventListener('keydown', drawerKeyHandler);
    $('dClose').focus();
    return $('dBody');
  }
  function closeDrawer() {
    $('drawerRoot').innerHTML = '';
    if (drawerKeyHandler) document.removeEventListener('keydown', drawerKeyHandler);
    drawerKeyHandler = null;
  }

  /* ---------- rendering helpers ---------- */
  function skeleton() {
    return '<div class="view"><div class="skel line" style="width:220px;height:26px"></div><div class="skel line" style="width:320px;max-width:100%"></div><div class="grid stats" style="margin-top:22px">' +
      '<div class="skel block"></div><div class="skel block"></div><div class="skel block"></div><div class="skel block"></div></div>' +
      '<div class="skel block" style="height:220px;margin-top:18px"></div></div>';
  }
  function tableSkeleton() {
    return '<div class="card card-pad"><div class="skel line"></div><div class="skel line" style="width:92%"></div><div class="skel line" style="width:96%"></div><div class="skel line" style="width:88%"></div><div class="skel line" style="width:94%"></div></div>';
  }
  function head(title, desc, actions) {
    return '<div class="page-head"><div><h1>' + esc(title) + '</h1>' + (desc ? '<p>' + desc + '</p>' : '') + '</div><div class="head-actions">' + (actions || '') +
      '<button class="btn small" type="button" data-act="refresh">Refresh</button></div></div>';
  }
  function emptyBox(title, text) { return '<div class="card empty"><strong>' + esc(title) + '</strong>' + esc(text || '') + '</div>'; }
  function errorBox(e) {
    return '<div class="view">' + '<div class="banner bad">' + icon('warn', 18) + '<div><strong>Could not load this section.</strong><br>' + esc(e.message || 'Unknown error') +
      '<div style="margin-top:10px"><button class="btn small" type="button" data-act="refresh">Try again</button></div></div></div></div>';
  }
  function banner(kind, html) { return '<div class="banner ' + kind + '">' + icon(kind === 'info' ? 'info' : 'warn', 18) + '<div>' + html + '</div></div>'; }

  function table(cols, rows, key) {
    if (!rows.length) return '';
    var h = cols.map(function (c) { return '<th class="' + (c.cls || '') + '">' + esc(c.label) + '</th>'; }).join('');
    var b = rows.map(function (r) {
      return '<tr>' + cols.map(function (c) {
        var cls = (c.cls || '') + (c.actions ? ' cell-actions' : '');
        return '<td class="' + cls + '" data-label="' + esc(c.label) + '">' + c.render(r) + '</td>';
      }).join('') + '</tr>';
    }).join('');
    return '<div class="card table-wrap scroll-x"><table class="tbl"><thead><tr>' + h + '</tr></thead><tbody>' + b + '</tbody></table></div>';
  }
  function debounce(fn, ms) { var t; return function () { var a = arguments, s = this; clearTimeout(t); t = setTimeout(function () { fn.apply(s, a); }, ms); }; }
  function who(r) { return esc(r.customer || r.email || '') + (r.username ? '<span class="sub">' + esc(r.username) + '</span>' : ''); }

  /* ---------- state ---------- */
  var S = {
    me: null, route: 'overview', view: {}, counts: {}, rows: {},
    v: function (id, init) { return (S.view[id] = S.view[id] || init); }
  };
  var main;

  /* ---------- sections ---------- */
  var SECTIONS = [
    { id: 'overview', title: 'Overview', icon: 'home', group: '' },
    { group: 'Virtual numbers' },
    { id: 'num-payments', title: 'Number payments', icon: 'card', badge: 'vn_pending_payments' },
    { id: 'num-catalog', title: 'Numbers on/off', icon: 'phone' },
    { id: 'num-orders', title: 'Number orders', icon: 'phone', badge: 'vn_awaiting_get_number', badgeTone: 'quiet' },
    { id: 'activations', title: 'Active activations', icon: 'pulse' },
    { id: 'reconcile', title: 'Reconciliation', icon: 'scale', badge: 'vn_uncertain' },
    { group: 'Social boosting (Lytax)' },
    { id: 'lytax-payments', title: 'Lytax payments', icon: 'card', badge: 'pending_payments' },
    { id: 'lytax-orders', title: 'Lytax orders', icon: 'cart' },
    { id: 'lytax-services', title: 'Lytax services', icon: 'tag' },
    { group: 'Manage' },
    { id: 'customers', title: 'Customers', icon: 'users' },
    { id: 'announcements', title: 'Announcements', icon: 'mega' },
    { id: 'settings', title: 'Settings', icon: 'gear' }
  ];
  var RENDER = {};

  function buildNav() {
    $('nav').innerHTML = SECTIONS.map(function (s) {
      if (s.group) return '<div class="nav-group">' + esc(s.group) + '</div>';
      return '<a href="#/' + s.id + '" data-nav="' + s.id + '">' + icon(s.icon) + '<span>' + esc(s.title) + '</span>' + (s.badge ? '<span class="count hidden" data-badge="' + s.badge + '"></span>' : '') + '</a>';
    }).join('');
  }
  function paintBadges() {
    document.querySelectorAll('[data-badge]').forEach(function (el) {
      var n = Number(S.counts[el.dataset.badge] || 0);
      el.textContent = n > 99 ? '99+' : n;
      el.classList.toggle('hidden', !n);
    });
  }
  function currentSection() { return SECTIONS.filter(function (s) { return s.id === S.route; })[0] || SECTIONS[0]; }

  function route() {
    var id = (location.hash.replace(/^#\/?/, '') || 'overview').split('?')[0];
    if (!RENDER[id]) id = 'overview';
    S.route = id;
    var sec = currentSection();
    document.querySelectorAll('[data-nav]').forEach(function (a) {
      if (a.dataset.nav === id) a.setAttribute('aria-current', 'page'); else a.removeAttribute('aria-current');
    });
    $('topTitle').textContent = sec.title;
    document.title = sec.title + ' · ZENITH BOOST Admin';
    closeNav();
    load();
  }
  var loadToken = 0;
  function load() {
    var token = ++loadToken, id = S.route;
    main.innerHTML = skeleton();
    Promise.resolve().then(function () { return RENDER[id](); }).then(function (html) {
      if (token !== loadToken) return;
      main.innerHTML = '<div class="view">' + html + '</div>';
      var after = RENDER[id].after; if (after) after();
    }).catch(function (e) {
      if (token !== loadToken) return;
      if (e.status === 401 || e.status === 403) { showAuth(e.status === 403 ? 'denied' : 'login'); return; }
      main.innerHTML = errorBox(e);
    });
  }

  /* Overview */
  RENDER.overview = function () {
    return api('/api/admin/overview').then(function (d) {
      S.counts = d; paintBadges();
      function stat(label, value, href, sub, alert) {
        return '<a class="card stat' + (alert && value > 0 ? ' alert' : '') + '" href="' + href + '"><span class="label">' + esc(label) + '</span><div class="value">' + Number(value || 0).toLocaleString() + '</div>' + (sub ? '<div class="sub">' + esc(sub) + '</div>' : '') + '</a>';
      }
      var att = [];
      if (d.vn_pending_payments) att.push(['Number payments waiting for verification', d.vn_pending_payments, '#/num-payments']);
      if (d.vn_uncertain) att.push(['Number orders with an uncertain provider submission', d.vn_uncertain, '#/reconcile']);
      if (d.pending_payments) att.push(['Lytax payments waiting for verification', d.pending_payments, '#/lytax-payments']);
      if (d.vn_awaiting_get_number) att.push(['Paid number orders waiting for the customer to tap Get Number', d.vn_awaiting_get_number, '#/num-orders']);
      return head('Overview', 'What needs attention right now.') +
        '<div class="section-label" style="margin-top:0">Virtual numbers</div><div class="grid stats">' +
        stat('Payments to verify', d.vn_pending_payments, '#/num-payments', 'Submitted by customers', true) +
        stat('Awaiting Get Number', d.vn_awaiting_get_number, '#/num-orders', 'Paid, not yet requested') +
        stat('Active activations', d.vn_active, '#/activations', 'Numbers in use') +
        stat('Submission uncertain', d.vn_uncertain, '#/reconcile', 'Needs reconciliation', true) + '</div>' +
        '<div class="section-label">Social boosting (Lytax)</div><div class="grid stats">' +
        stat('Payments to verify', d.pending_payments, '#/lytax-payments', 'Submitted by customers', true) +
        stat('Orders', d.orders, '#/lytax-orders', 'All time') + '</div>' +
        '<div class="section-label">Customers</div><div class="grid stats">' + stat('Registered customers', d.customers, '#/customers', '') + '</div>' +
        '<div class="section-label">Needs attention</div><div class="card card-pad">' +
        (att.length ? '<ul class="attention">' + att.map(function (a) {
          return '<li><span>' + esc(a[0]) + '</span><a class="btn small" href="' + a[2] + '">' + a[1] + ' &middot; Open</a></li>';
        }).join('') + '</ul>' : '<div class="muted">Nothing is waiting on you.</div>') + '</div>';
    });
  };

  /* Customers */
  RENDER.customers = function () {
    var v = S.v('customers', { q: '' });
    return api('/api/admin/customers?q=' + encodeURIComponent(v.q)).then(function (d) {
      var rows = d.customers || [];
      return head('Customers', 'Registered accounts. Accounts are never deleted from here.') +
        '<div class="toolbar"><input class="search" type="search" id="custQ" placeholder="Search username or email" value="' + esc(v.q) + '" aria-label="Search customers"></div>' +
        (rows.length ? table([
          { label: 'ID', render: function (r) { return r.id; }, cls: 'num' },
          { label: 'Username', render: function (r) { return esc(r.username); } },
          { label: 'Email', render: function (r) { return esc(r.email); } },
          { label: 'Role', render: function (r) { return r.is_admin ? '<span class="badge info">Admin</span>' : 'Customer'; } },
          { label: 'Joined', render: function (r) { return dt(r.created_at); }, cls: 'nowrap' }
        ], rows) : emptyBox('No customers found', v.q ? 'Try a different search.' : ''));
    });
  };
  RENDER.customers.after = function () { bindSearch('custQ', 'customers'); };

  function bindSearch(id, viewKey, extra) {
    var el = $(id); if (!el) return;
    el.addEventListener('input', debounce(function () {
      S.v(viewKey).q = el.value.trim();
      if (extra) extra(); else load();
    }, 350));
    if (document.activeElement === document.body) { var l = el.value.length; el.focus(); el.setSelectionRange(l, l); }
  }

  /* Lytax services */
  RENDER['lytax-services'] = function () {
    var v = S.v('lytax-services', { q: '', all: false });
    return api('/api/services').then(function (d) {
      S.rows.services = d.services || [];
      return head('Lytax services', 'The social-boosting catalogue customers can order. Prices shown are customer prices at the fixed 50% markup (1.5&times; provider price).',
        '<button class="btn small primary" type="button" data-act="svc-refresh">Refresh from provider</button>') +
        '<div class="toolbar"><input class="search" type="search" id="svcQ" placeholder="Search platform, category or service" value="' + esc(v.q) + '" aria-label="Search services"></div><div id="svcTable"></div>';
    });
  };
  RENDER['lytax-services'].after = function () {
    var v = S.v('lytax-services');
    function draw() {
      var q = v.q.toLowerCase();
      var rows = S.rows.services.filter(function (s) { return !q || (s.platform + ' ' + s.category + ' ' + s.name).toLowerCase().indexOf(q) > -1; });
      var shown = v.all ? rows : rows.slice(0, 200);
      var html = rows.length ? table([
        { label: 'Platform', render: function (s) { return esc(s.platform); } },
        { label: 'Category', render: function (s) { return esc(s.category); } },
        { label: 'Service', render: function (s) { return esc(s.name) + '<span class="sub">ID ' + esc(s.id) + '</span>'; } },
        { label: 'Per 1,000', cls: 'num right', render: function (s) { return money(s.price_per_1000); } },
        { label: 'Min / Max', cls: 'num', render: function (s) { return Number(s.min).toLocaleString() + ' / ' + Number(s.max).toLocaleString(); } },
        { label: 'Refill', render: function (s) { return s.refill ? 'Yes' : 'No'; } }
      ], shown) : emptyBox('No services match', 'Try a different search, or refresh from the provider.');
      if (rows.length > shown.length) html += '<div class="more-row"><button class="btn small" data-act="svc-more">Show all ' + rows.length + ' services</button></div>';
      $('svcTable').innerHTML = html;
    }
    $('svcQ').addEventListener('input', debounce(function () { v.q = $('svcQ').value.trim(); draw(); }, 200));
    draw();
  };

  /* Lytax orders */
  RENDER['lytax-orders'] = function () {
    var v = S.v('lytax-orders', { q: '' });
    return api('/api/admin/orders?q=' + encodeURIComponent(v.q)).then(function (d) {
      var rows = d.orders || [];
      S.rows.lorders = {}; rows.forEach(function (r) { S.rows.lorders[r.id] = r; });
      return head('Lytax orders', 'Social-boosting orders only. Virtual number orders are managed separately.',
        '<a class="btn small" href="' + API + '/api/admin/orders.csv" target="_blank" rel="noopener">Download CSV</a>') +
        '<div class="toolbar"><input class="search" type="search" id="loQ" placeholder="Search service, status, customer or provider order" value="' + esc(v.q) + '" aria-label="Search orders"></div>' +
        (rows.length ? table([
          { label: 'Order', cls: 'num', render: function (r) { return '#' + r.id + (r.upstream_id ? '<span class="sub">Provider ' + esc(r.upstream_id) + '</span>' : ''); } },
          { label: 'Customer', render: function (r) { return esc(r.customer || ''); } },
          { label: 'Service', render: function (r) { return esc(r.service) + '<span class="sub">' + esc(r.platform) + ' &middot; Qty ' + Number(r.quantity).toLocaleString() + '</span>'; } },
          { label: 'Total', cls: 'num right', render: function (r) { return money(r.customer_total); } },
          { label: 'Payment', render: function (r) { return badge(r.payment ? r.payment.status : '—'); } },
          { label: 'Status', render: function (r) { return badge(r.status); } },
          { label: 'Created', cls: 'nowrap', render: function (r) { return dt(r.created_at); } },
          { label: 'Actions', actions: true, render: function (r) {
            var canRetry = r.payment && r.payment.status === 'Verified' && !r.upstream_id;
            return canRetry ? '<button class="btn small" data-act="lo-retry" data-id="' + r.id + '">Retry provider</button>' : '<span class="muted small">—</span>';
          } }
        ], rows) : emptyBox('No orders found', v.q ? 'Try a different search.' : 'Orders will appear here once customers place them.'));
    });
  };
  RENDER['lytax-orders'].after = function () { bindSearch('loQ', 'lytax-orders'); };

  /* Lytax payments */
  var LP_FILTERS = ['Submitted', 'Pending', 'Verified', 'Rejected', 'All'];
  RENDER['lytax-payments'] = function () {
    var v = S.v('lytax-payments', { status: 'Submitted' });
    return api('/api/admin/payments').then(function (d) {
      var all = d.payments || [];
      S.rows.lpay = {}; all.forEach(function (p) { S.rows.lpay[p.id] = p; });
      var rows = v.status === 'All' ? all : all.filter(function (p) { return p.status === v.status; });
      return head('Lytax payments', 'Bank-transfer payments for social-boosting orders. Confirming a payment submits the order to the provider.') +
        banner('info', 'Verify the credit in OPay before confirming.') +
        '<div class="toolbar" style="margin-top:14px"><div class="chips" role="group" aria-label="Filter payments">' + LP_FILTERS.map(function (f) {
          var n = f === 'All' ? all.length : all.filter(function (p) { return p.status === f; }).length;
          return '<button class="chip" type="button" data-act="lp-filter" data-v="' + f + '" aria-pressed="' + (v.status === f) + '">' + f + '<span class="n' + (f === 'Submitted' && n ? ' hot' : '') + '">' + n + '</span></button>';
        }).join('') + '</div></div>' +
        (rows.length ? table([
          { label: 'Order', cls: 'num', render: function (p) { return '#' + p.order_id; } },
          { label: 'Customer', render: function (p) { return who(p); } },
          { label: 'Service', render: function (p) { return esc(p.service) + '<span class="sub">Qty ' + Number(p.quantity).toLocaleString() + '</span>'; } },
          { label: 'Amount', cls: 'num right', render: function (p) { return '<strong>' + money(p.amount) + '</strong>'; } },
          { label: 'Code', render: function (p) { return '<span class="mono">' + esc(p.payment_code) + '</span>'; } },
          { label: 'Payment details', render: function (p) { return p.payment_reference ? 'Ref: <span class="mono">' + esc(p.payment_reference) + '</span><span class="sub">Sender: ' + esc(p.sender_name || '—') + '</span>' + (p.payment_note ? '<span class="sub">Note: ' + esc(p.payment_note) + '</span>' : '') : '<span class="muted">Not submitted</span>'; } },
          { label: 'Status', render: function (p) { return badge(p.status) + '<span class="sub">' + esc(p.order_status) + '</span>'; } },
          { label: 'Submitted', cls: 'nowrap', render: function (p) { return dt(p.submitted_at); } },
          { label: 'Actions', actions: true, render: function (p) {
            return p.status === 'Submitted' ? '<div class="actions"><button class="btn small ok" data-act="lp-confirm" data-id="' + p.id + '">Confirm</button><button class="btn small danger" data-act="lp-reject" data-id="' + p.id + '">Reject</button></div>' : '<span class="muted small">—</span>';
          } }
        ], rows) : emptyBox('No ' + (v.status === 'All' ? '' : v.status.toLowerCase() + ' ') + 'payments', 'Nothing to show for this filter.'));
    });
  };

  /* Number payments */
  var NP_FILTERS = [['Submitted', 'Submitted'], ['Pending', 'Awaiting transfer'], ['Verified', 'Verified'], ['Rejected', 'Rejected'], ['', 'All']];
  RENDER['num-payments'] = function () {
    var v = S.v('num-payments', { status: 'Submitted' });
    return api('/api/admin/virtual-numbers/payments' + (v.status ? '?status=' + encodeURIComponent(v.status) : '')).then(function (d) {
      var rows = d.payments || [];
      S.rows.npay = {}; rows.forEach(function (p) { S.rows.npay[p.id] = p; });
      return head('Number payments', 'Bank-transfer payments for virtual number orders.') +
        banner('warn', '<strong>Verify the credit in OPay before confirming.</strong> Confirming does NOT buy a number: the customer must still tap Get Number.') +
        '<div class="toolbar" style="margin-top:14px"><div class="chips" role="group" aria-label="Filter payments">' + NP_FILTERS.map(function (f) {
          return '<button class="chip" type="button" data-act="np-filter" data-v="' + f[0] + '" aria-pressed="' + (v.status === f[0]) + '">' + f[1] + '</button>';
        }).join('') + '</div></div>' +
        (rows.length ? table([
          { label: 'Order', cls: 'num', render: function (p) { return '<a href="#/num-orders" data-act="open-num" data-id="' + p.order_id + '">#' + p.order_id + '</a>'; } },
          { label: 'Customer', render: function (p) { return who(p); } },
          { label: 'Service', render: function (p) { return esc(p.service_name) + (p.country ? '<span class="sub">' + esc(p.country) + '</span>' : ''); } },
          { label: 'Amount', cls: 'num right', render: function (p) { return '<strong>' + money(p.amount_ngn) + '</strong>'; } },
          { label: 'Code', render: function (p) { return '<span class="mono">' + esc(p.payment_code) + '</span>'; } },
          { label: 'Payment details', render: function (p) { return p.payment_reference ? 'Ref: <span class="mono">' + esc(p.payment_reference) + '</span><span class="sub">Sender: ' + esc(p.sender_name || '—') + '</span>' + (p.payment_note ? '<span class="sub">Note: ' + esc(p.payment_note) + '</span>' : '') : '<span class="muted">Not submitted</span>'; } },
          { label: 'Status', render: function (p) { return badge(p.status) + '<span class="sub">' + esc(p.order_status) + '</span>' + (p.status === 'Rejected' && p.admin_note ? '<span class="sub">Reason: ' + esc(p.admin_note) + '</span>' : ''); } },
          { label: 'Submitted', cls: 'nowrap', render: function (p) { return dt(p.submitted_at); } },
          { label: 'Actions', actions: true, render: function (p) {
            return p.status === 'Submitted' ? '<div class="actions"><button class="btn small ok" data-act="np-confirm" data-id="' + p.id + '">Confirm</button><button class="btn small danger" data-act="np-reject" data-id="' + p.id + '">Reject</button></div>' : '<span class="muted small">—</span>';
          } }
        ], rows) : emptyBox('No payments here', 'Nothing to show for this filter.'));
    });
  };

  /* Number orders / activations */
  var NO_STATES = [['all', 'All'], ['pending_payment', 'Pending payment'], ['submitted', 'Payment submitted'], ['awaiting_get_number', 'Awaiting Get Number'], ['active', 'Active'], ['completed', 'Completed'], ['failed', 'Failed'], ['uncertain', 'Uncertain'], ['cancelled', 'Cancelled'], ['expired', 'Expired'], ['rejected', 'Payment rejected'], ['refund_review', 'Refund review']];

  function numOrderCols(extra) {
    return [
      { label: 'Order', cls: 'num', render: function (o) { return '#' + o.id; } },
      { label: 'Customer', render: function (o) { return who(o); } },
      { label: 'Service', render: function (o) { return esc(o.service_name) + (o.country ? '<span class="sub">' + esc(o.country) + '</span>' : ''); } },
      { label: 'Price', cls: 'num right', render: function (o) { return money(o.customer_price_ngn); } },
      { label: 'Payment', render: function (o) { return badge(o.payment_status); } },
      { label: 'Status', render: function (o) { return badge(o.order_status) + (o.refund_status && o.refund_status !== 'None' ? '<span class="sub">Refund: ' + esc(o.refund_status) + '</span>' : ''); } }
    ].concat(extra || []);
  }

  function statusCounts() {
    return api('/api/admin/virtual-numbers/status').then(function (s) { return s; }, function () { return { counts: {} }; });
  }

  RENDER['num-catalog'] = function () {
    var v = S.v('num-catalog', { scope: 'usa', country: '' });
    var qs = '?scope=' + v.scope + (v.country ? '&country=' + encodeURIComponent(v.country) : '') + (v.fresh ? '&refresh=1' : '');
    v.fresh = false;
    return api('/api/admin/virtual-numbers/switch').then(function (sw) {
      return api('/api/admin/virtual-numbers/catalog' + qs).then(function (c) { return [sw, c, null]; }, function (er) { return [sw, null, er]; });
    }).then(function (res) {
      var sw = res[0], c = res[1], er = res[2], on = !!sw.enabled;
      var top = head('Numbers on/off', 'Switch the customer Numbers tab on or off, and see what the supplier lists with prices.') +
        '<div class="card card-pad" style="display:flex;align-items:center;justify-content:space-between;gap:16px;flex-wrap:wrap;margin-bottom:16px">' +
        '<div><h2 style="margin:0 0 4px">Numbers are ' + (on ? '<span style="color:var(--ok)">ON</span>' : '<span style="color:var(--bad)">OFF</span>') + '</h2>' +
        '<p class="muted small" style="margin:0">' + (on ? 'Customers can browse and order numbers.' : 'Customers see: &ldquo;Numbers are not currently available.&rdquo; Paid orders are kept safe.') + '</p></div>' +
        '<button type="button" class="switch' + (on ? ' on' : '') + '" role="switch" aria-checked="' + on + '" data-act="nc-toggle" data-on="' + (on ? '0' : '1') + '" aria-label="Numbers on or off"><span></span></button></div>';
      var bar = '<div class="toolbar"><div class="chips" role="group" aria-label="Catalogue">' +
        '<button class="chip" type="button" data-act="nc-scope" data-v="usa" aria-pressed="' + (v.scope === 'usa') + '">USA</button>' +
        '<button class="chip" type="button" data-act="nc-scope" data-v="global" aria-pressed="' + (v.scope === 'global') + '">Global</button>' +
        (v.scope === 'global' && c ? '<select id="ncCountry" class="search" aria-label="Country" style="max-width:220px"><option value="">Choose country</option>' + (c.countries || []).map(function (k) { return '<option value="' + esc(k.value) + '"' + (k.value === v.country ? ' selected' : '') + '>' + esc(k.label) + '</option>'; }).join('') + '</select>' : '') +
        '</div><div style="display:flex;gap:8px"><button class="btn small" type="button" data-act="nc-refresh">Refresh from supplier</button>' +
        (c && c.new_count ? '<button class="btn small" type="button" data-act="nc-seen">Mark all as seen</button>' : '') + '</div></div>';
      if (er) return top + bar + banner('warn', esc(er.message || 'Could not load the supplier catalogue.'));
      var rows = c.services || [];
      var note = c.new_count ? banner('info', '<strong>' + c.new_count + ' new</strong> since you last marked this list as seen. New items are shown first.') : '';
      return top + bar + note + (rows.length ? table([
        { label: 'Service', render: function (r) { return esc(r.name) + (r.is_new ? ' <span class="badge ok">New</span>' : ''); } },
        { label: 'Country', render: function (r) { return esc(r.country || '—'); } },
        { label: 'Stock', cls: 'nowrap', render: function (r) { return r.stock == null ? '—' : esc(r.stock); } },
        { label: 'Supplier price', cls: 'nowrap', render: function (r) { return money(r.provider_price_ngn); } },
        { label: 'Customer price', cls: 'nowrap', render: function (r) { return '<strong>' + money(r.price_ngn) + '</strong>'; } },
        { label: 'Status', render: function (r) { return r.available ? '<span class="badge ok">Available</span>' : '<span class="badge bad">Out of stock</span>'; } }
      ], rows) : emptyBox(v.scope === 'global' && !v.country ? 'Choose a country' : 'Nothing listed', v.scope === 'global' && !v.country ? 'The global list needs a country picked above.' : 'The supplier returned no numbers.'));
    });
  };
  RENDER['num-catalog'].after = function () {
    var sel = $('ncCountry');
    if (sel) sel.addEventListener('change', function () { S.v('num-catalog').country = sel.value; softReload(); });
  };

  RENDER['num-orders'] = function () {
    var v = S.v('num-orders', { state: 'all', q: '' });
    var qs = '?state=' + encodeURIComponent(v.state) + (v.q ? '&q=' + encodeURIComponent(v.q) : '');
    return Promise.all([api('/api/admin/virtual-numbers/orders' + qs), statusCounts()]).then(function (res) {
      var rows = res[0].orders || [], counts = res[1].counts || {};
      S.rows.norders = {}; rows.forEach(function (o) { S.rows.norders[o.id] = o; });
      return head('Number orders', 'Virtual number orders from payment to activation.') +
        '<div class="toolbar"><div class="chips" role="group" aria-label="Filter by state">' + NO_STATES.map(function (s) {
          var n = s[0] === 'all' ? res[1].total : counts[s[0]];
          var hot = n && ['uncertain', 'submitted', 'refund_review'].indexOf(s[0]) > -1;
          return '<button class="chip" type="button" data-act="no-state" data-v="' + s[0] + '" aria-pressed="' + (v.state === s[0]) + '">' + s[1] + (n != null ? '<span class="n' + (hot ? ' hot' : '') + '">' + n + '</span>' : '') + '</button>';
        }).join('') + '</div></div>' +
        '<div class="toolbar"><input class="search" type="search" id="noQ" placeholder="Search service, email, phone or provider order" value="' + esc(v.q) + '" aria-label="Search number orders"></div>' +
        (rows.length ? table(numOrderCols([
          { label: 'Phone', render: function (o) { return o.phone_number ? '<span class="mono">' + esc(o.phone_number) + '</span>' : '<span class="muted">—</span>'; } },
          { label: 'Created', cls: 'nowrap', render: function (o) { return dt(o.created_at); } },
          { label: 'Actions', actions: true, render: function (o) { return '<button class="btn small" data-act="no-open" data-id="' + o.id + '">Inspect</button>'; } }
        ]), rows) : emptyBox('No number orders', 'No orders match this filter.'));
    });
  };
  RENDER['num-orders'].after = function () { bindSearch('noQ', 'num-orders'); };

  RENDER.activations = function () {
    return api('/api/admin/virtual-numbers/orders?state=active').then(function (d) {
      var rows = d.orders || [];
      S.rows.norders = {}; rows.forEach(function (o) { S.rows.norders[o.id] = o; });
      RENDER.activations._rows = rows;
      return head('Active activations', 'Numbers currently handed out to customers. Expiry times come from the supplier.') +
        (rows.length ? table([
          { label: 'Order', cls: 'num', render: function (o) { return '#' + o.id; } },
          { label: 'Customer', render: function (o) { return who(o); } },
          { label: 'Service', render: function (o) { return esc(o.service_name) + (o.country ? '<span class="sub">' + esc(o.country) + '</span>' : ''); } },
          { label: 'Phone', render: function (o) { return o.phone_number ? '<span class="mono">' + esc(o.phone_number) + '</span>' : '—'; } },
          { label: 'Status', render: function (o) { return badge(o.activation_status || o.order_status); } },
          { label: 'Expires', cls: 'nowrap', render: function (o) { return o.expires_at ? dt(o.expires_at) + '<span class="sub">' + esc(until(o.expires_at)) + '</span>' : '<span class="muted">Not provided</span>'; } },
          { label: 'Last message', render: function (o) { return '<span data-last="' + o.id + '" class="muted">Loading&hellip;</span>'; } },
          { label: 'Actions', actions: true, render: function (o) { return '<button class="btn small" data-act="no-open" data-id="' + o.id + '">Inspect</button>'; } }
        ], rows) : emptyBox('No active activations', 'Active numbers will appear here.'));
    });
  };
  RENDER.activations.after = function () {
    (RENDER.activations._rows || []).slice(0, 15).forEach(function (o) {
      api('/api/admin/virtual-numbers/orders/' + o.id).then(function (d) {
        var el = document.querySelector('[data-last="' + o.id + '"]'); if (!el) return;
        var m = (d.order.messages || [])[0];
        el.className = ''; el.innerHTML = m ? (m.otp ? '<span class="mono">' + esc(m.otp) + '</span> ' : '') + '<span class="sub">' + esc((m.text || '').slice(0, 80)) + '</span>' : '<span class="muted">None yet</span>';
      }, function () { var el = document.querySelector('[data-last="' + o.id + '"]'); if (el) el.textContent = '—'; });
    });
  };

  /* Reconciliation */
  RENDER.reconcile = function () {
    return Promise.all([
      api('/api/admin/virtual-numbers/status'),
      api('/api/admin/virtual-numbers/orders?state=uncertain'),
      api('/api/admin/virtual-numbers/orders?state=refund_review')
    ]).then(function (r) {
      var st = r[0], unc = r[1].orders || [], ref = r[2].orders || [];
      S.rows.norders = {}; unc.concat(ref).forEach(function (o) { S.rows.norders[o.id] = o; });
      var rec = S.v('reconcile', { provider: null, lookup: null });
      var act = [{ label: 'Actions', actions: true, render: function (o) { return '<button class="btn small" data-act="no-open" data-id="' + o.id + '">Inspect</button>'; } }];
      return head('Provider reconciliation', 'Compare local number orders with the supplier&rsquo;s records and resolve uncertain submissions.') +
        '<div class="grid two"><div class="card card-pad"><h2>Supplier connection</h2><dl class="kv"><dt>Status</dt><dd>' + (st.live_ready ? '<span class="badge ok">Live and ready</span>' : '<span class="badge bad">Not ready</span>') +
        '</dd><dt>Mode</dt><dd>' + esc(st.mode) + '</dd><dt>Key configured</dt><dd>' + (st.configured ? 'Yes' : 'No') + '</dd><dt>Markup</dt><dd>' + esc(st.markup_percent) + '% (' + esc(st.multiplier) + '&times;)</dd></dl><p class="muted small" style="margin:10px 0 12px">' + esc(st.message || '') +
        '</p><button class="btn small" data-act="vn-refresh">Refresh number catalogue</button></div>' +
        '<div class="card card-pad"><h2>Look up one provider order</h2><form id="lookupForm" novalidate><label class="field"><span>Provider order number</span><input type="text" id="lookupNo" placeholder="e.g. MC260913ABCDEF" autocomplete="off"></label><button class="btn small primary" type="submit">Look up</button></form><div id="lookupOut" style="margin-top:12px">' + (rec.lookup ? lookupHtml(rec.lookup) : '') + '</div></div></div>' +
        '<div class="section-label">Uncertain submissions (' + unc.length + ')</div>' +
        banner('warn', '<strong>Check the provider order list/dashboard.</strong> Only mark &ldquo;not purchased&rdquo; when you are sure nothing was bought; otherwise link the provider order. Never ask the customer to pay again.') +
        '<div style="margin-top:12px">' + (unc.length ? table(numOrderCols([{ label: 'Detail', render: function (o) { return o.last_error ? '<span class="sub">' + esc(o.last_error) + '</span>' : '—'; } }, { label: 'Updated', cls: 'nowrap', render: function (o) { return dt(o.updated_at); } }]), unc) : emptyBox('No uncertain orders', 'Everything submitted to the supplier has a known outcome.')) + '</div>' +
        '<div class="section-label">Refund review (' + ref.length + ')</div>' +
        (ref.length ? table(numOrderCols(act), ref) : emptyBox('No refunds to review', '')) +
        '<div class="section-label">Provider order list</div>' +
        '<div class="card card-pad"><p class="muted small" style="margin:0 0 12px">Fetches the supplier&rsquo;s own order list. Orders shown as &ldquo;not linked&rdquo; do not match any local order.</p><button class="btn small primary" data-act="rc-list">Load provider orders</button><div id="providerList" style="margin-top:14px">' + (rec.provider ? providerListHtml(rec.provider) : '') + '</div></div>';
    });
  };
  function lookupHtml(o) {
    var rows = Object.keys(o).filter(function (k) { return typeof o[k] !== 'object' || o[k] === null; }).map(function (k) { return '<dt>' + esc(k) + '</dt><dd>' + esc(o[k]) + '</dd>'; }).join('');
    return '<dl class="kv">' + rows + '</dl><details class="fold"><summary>Raw response</summary><pre class="raw">' + esc(JSON.stringify(o, null, 2)) + '</pre></details>';
  }
  function providerListHtml(list) {
    if (!list.length) return emptyBox('No provider orders returned', '');
    return table([
      { label: 'Number', render: function (r) { return '<span class="mono">' + esc(r.number) + '</span>'; } },
      { label: 'Status', render: function (r) { return badge(r.status); } },
      { label: 'Type', render: function (r) { return esc(r.type || '—'); } },
      { label: 'Total', cls: 'num right', render: function (r) { return money(r.total_ngn); } },
      { label: 'Created', cls: 'nowrap', render: function (r) { return dt(r.created_at); } },
      { label: 'Local link', render: function (r) { return r.linked ? '<span class="badge ok">Linked</span>' : '<span class="badge warn">Not linked</span>'; } },
      { label: 'Actions', actions: true, render: function (r) { return r.linked ? '<span class="muted small">—</span>' : '<button class="btn small" data-act="rc-link" data-no="' + esc(r.number) + '">Link to order</button>'; } }
    ], list);
  }
  RENDER.reconcile.after = function () {
    var f = $('lookupForm');
    if (f) f.addEventListener('submit', function (e) {
      e.preventDefault();
      var no = $('lookupNo').value.trim(), btn = f.querySelector('button');
      if (!no) { toast('Enter a provider order number.', 'err'); return; }
      busy(btn, post('/api/admin/virtual-numbers/reconcile', { provider_order_number: no }).then(function (d) {
        S.v('reconcile').lookup = d.provider_order || {};
        $('lookupOut').innerHTML = lookupHtml(S.v('reconcile').lookup);
      }, fail));
    });
  };

  /* Announcements */
  RENDER.announcements = function () {
    return api('/api/admin/announcements').then(function (d) {
      var rows = d.announcements || [];
      return head('Announcements', 'Shown to customers on their dashboard. Publishing also sends a Telegram alert if configured.') +
        '<div class="grid two"><div class="card card-pad"><h2>New announcement</h2><form id="annForm" novalidate><label class="field"><span>Title</span><input type="text" id="annTitle" maxlength="160" required></label>' +
        '<label class="field"><span>Message</span><textarea id="annBody" maxlength="5000" required></textarea></label><p class="form-msg" id="annMsg" role="alert"></p><button class="btn primary" type="submit">Publish</button></form></div>' +
        '<div>' + (rows.length ? rows.map(function (a) {
          return '<div class="card card-pad" style="margin-bottom:12px"><div style="display:flex;justify-content:space-between;gap:10px;align-items:flex-start"><div><strong>' + esc(a.title) + '</strong><div class="muted small">' + dt(a.created_at) + ' &middot; ' + (a.active ? '<span class="badge ok">Visible</span>' : '<span class="badge">Hidden</span>') + '</div></div>' +
            '<button class="btn small" data-act="ann-toggle" data-id="' + a.id + '">' + (a.active ? 'Hide' : 'Show') + '</button></div><p style="white-space:pre-wrap;margin:10px 0 0">' + esc(a.body) + '</p></div>';
        }).join('') : emptyBox('No announcements', 'Published announcements will be listed here.')) + '</div></div>';
    });
  };
  RENDER.announcements.after = function () {
    var f = $('annForm'); if (!f) return;
    f.addEventListener('submit', function (e) {
      e.preventDefault();
      var t = $('annTitle').value.trim(), b = $('annBody').value.trim();
      if (!t || !b) { $('annMsg').textContent = 'Enter a title and a message.'; return; }
      $('annMsg').textContent = '';
      busy(f.querySelector('button'), post('/api/admin/announcements', { title: t, body: b }).then(function (d) { toast(d.message || 'Published.', 'ok'); load(); }, function (er) { $('annMsg').textContent = er.message; }));
    });
  };

  /* Settings */
  RENDER.settings = function () {
    return statusCounts().then(function (st) {
      return head('Settings', 'Read-only pricing and connection information. Secrets are never shown here.') +
        '<div class="grid two"><div class="card card-pad"><h2>Pricing</h2><dl class="kv"><dt>Lytax (social boosting)</dt><dd>Fixed 50% markup (1.5&times; provider price)</dd><dt>Virtual numbers</dt><dd>Fixed 100% markup (2&times; provider price)</dd></dl><p class="muted small" style="margin:12px 0 0">The two are calculated separately on the server and cannot be changed from the browser.</p></div>' +
        '<div class="card card-pad"><h2>Number supplier</h2><dl class="kv"><dt>Connection</dt><dd>' + (st.live_ready ? '<span class="badge ok">Live and ready</span>' : '<span class="badge bad">Not ready</span>') + '</dd><dt>Mode</dt><dd>' + esc(st.mode || '—') + '</dd><dt>Key configured</dt><dd>' + (st.configured ? 'Yes' : 'No') + '</dd></dl></div>' +
        '<div class="card card-pad"><h2>Lytax provider balance</h2><p class="muted small" style="margin:0 0 12px">The funds held with the social-boosting provider. Visible to administrators only.</p><div id="balOut" style="margin-bottom:12px"></div><button class="btn small" data-act="bal">Check balance</button></div>' +
        '<div class="card card-pad"><h2>Telegram</h2><p class="muted small" style="margin:0 0 12px">Registers the customer-support webhook. Requires the Telegram variables on the API service.</p><button class="btn small" data-act="tg-webhook">Set up support webhook</button></div></div>' +
        '<div class="section-label">Environment checklist</div><div class="card card-pad"><p class="muted small" style="margin:0 0 10px">Variables the API service expects (names only). Set them in your hosting dashboard.</p>' +
        '<dl class="kv"><dt class="mono">SECRET_KEY</dt><dd>Session signing key</dd><dt class="mono">DATABASE_URL</dt><dd>PostgreSQL connection</dd><dt class="mono">API_KEY</dt><dd>Lytax provider key</dd><dt class="mono">MONEYCODES_KEY</dt><dd>Number supplier key</dd><dt class="mono">MONEYCODES_MODE</dt><dd>Must be <span class="mono">live</span></dd>' +
        '<dt class="mono">BANK_NAME</dt><dd>Payment instructions</dd><dt class="mono">BANK_ACCOUNT_NAME</dt><dd>Payment instructions</dd><dt class="mono">BANK_ACCOUNT_NUMBER</dt><dd>Payment instructions</dd><dt class="mono">ADMIN_EMAIL</dt><dd>Account promoted to administrator</dd>' +
        '<dt class="mono">TELEGRAM_BOT_TOKEN</dt><dd>Optional alerts and support</dd><dt class="mono">TELEGRAM_CHAT_ID</dt><dd>Optional alerts and support</dd></dl></div>';
    });
  };

  /* ---------- number order drawer ---------- */
  function openNumOrder(id) {
    var body = openDrawer('Number order #' + id);
    body.innerHTML = tableSkeleton();
    loadNumOrder(id, body);
  }
  function loadNumOrder(id, body) {
    api('/api/admin/virtual-numbers/orders/' + id).then(function (d) {
      var o = d.order, p = o.payment;
      S.rows.detail = o;
      var raw = '';
      if (o.provider_response) { try { raw = JSON.stringify(JSON.parse(o.provider_response), null, 2); } catch (e) { raw = o.provider_response; } }
      var canNotPurchased = (o.order_status === 'Submission Uncertain' || o.order_status === 'Failed') && !o.provider_session_id;
      var canFail = ['Active', 'Completed'].indexOf(o.order_status) === -1;
      var canLink = ['Submission Uncertain', 'Failed'].indexOf(o.order_status) > -1;
      var canRefund = o.payment_status === 'Verified';
      body.innerHTML =
        '<div class="block"><div style="display:flex;gap:8px;flex-wrap:wrap;margin-bottom:12px">' + badge(o.order_status) + badge(o.payment_status, 'Payment: ') + (o.refund_status && o.refund_status !== 'None' ? badge(o.refund_status, 'Refund: ') : '') + '</div>' +
        '<dl class="kv"><dt>Customer</dt><dd>' + esc(o.customer) + '<span class="sub muted small" style="display:block">' + esc(o.username) + '</span></dd><dt>Service</dt><dd>' + esc(o.service_name) + (o.country ? ' &middot; ' + esc(o.country) : '') + '</dd>' +
        '<dt>Customer price</dt><dd>' + money(o.customer_price_ngn) + '</dd><dt>Provider price</dt><dd>' + money(o.provider_price_ngn) + '</dd>' +
        '<dt>Phone</dt><dd>' + (o.phone_number ? '<span class="mono">' + esc(o.phone_number) + '</span>' : '—') + '</dd><dt>Activation</dt><dd>' + esc(o.activation_status || '—') + '</dd>' +
        '<dt>Expires</dt><dd>' + (o.expires_at ? dt(o.expires_at) + ' <span class="muted small">' + esc(until(o.expires_at)) + '</span>' : 'Not provided by supplier') + '</dd><dt>Created</dt><dd>' + dt(o.created_at) + '</dd></dl></div>' +
        (o.last_error ? '<div class="block">' + banner('bad', '<strong>Last error</strong><br>' + esc(o.last_error)) + '</div>' : '') +
        '<div class="block"><h3>Payment</h3>' + (p ? '<dl class="kv"><dt>Status</dt><dd>' + badge(p.status) + '</dd><dt>Amount</dt><dd>' + money(p.amount_ngn) + '</dd><dt>Code</dt><dd class="mono">' + esc(p.payment_code) + '</dd><dt>Reference</dt><dd class="mono">' + esc(p.payment_reference || '—') + '</dd><dt>Sender</dt><dd>' + esc(p.sender_name || '—') + '</dd>' +
          (p.payment_note ? '<dt>Note</dt><dd>' + esc(p.payment_note) + '</dd>' : '') + '<dt>Submitted</dt><dd>' + dt(p.submitted_at) + '</dd><dt>Verified</dt><dd>' + dt(p.verified_at) + '</dd>' + (p.admin_note ? '<dt>Admin note</dt><dd>' + esc(p.admin_note) + '</dd>' : '') + '</dl>' : '<span class="muted">No payment record.</span>') + '</div>' +
        '<div class="block"><h3>Messages (' + (o.messages || []).length + ')</h3>' + ((o.messages || []).length ? '<ul class="msgs">' + o.messages.map(function (m) { return '<li>' + (m.otp ? '<div class="otp">' + esc(m.otp) + '</div>' : '') + '<div>' + esc(m.text) + '</div><div class="muted small">' + dt(m.received_at) + '</div></li>'; }).join('') + '</ul>' : '<span class="muted">No messages received.</span>') + '</div>' +
        '<div class="block"><h3>Supplier details</h3><dl class="kv"><dt>Service ID</dt><dd class="mono">' + esc(o.provider_service_id) + '</dd><dt>Session ID</dt><dd class="mono">' + esc(o.provider_session_id || '—') + '</dd><dt>Order number</dt><dd class="mono">' + esc(o.provider_order_number || '—') + '</dd></dl>' +
        (o.provider_order_number ? '<div style="margin-top:10px"><button class="btn small" data-act="dr-lookup" data-no="' + esc(o.provider_order_number) + '">Check provider order status</button><div id="drLookup" style="margin-top:10px"></div></div>' : '') +
        (raw ? '<details class="fold"><summary>Raw supplier response</summary><pre class="raw">' + esc(raw) + '</pre></details>' : '') + '</div>' +
        '<div class="block"><h3>Admin notes</h3>' + (o.admin_note ? '<pre class="note">' + esc(o.admin_note) + '</pre>' : '<span class="muted">No notes yet.</span>') + '<div style="margin-top:10px"><button class="btn small" data-act="dr-note">Add note</button></div></div>' +
        '<div class="block"><h3>Actions</h3><div class="actions" style="display:flex;gap:8px;flex-wrap:wrap">' +
        (canRefund ? '<button class="btn small" data-act="dr-refund">Record manual refund</button>' : '') +
        (canLink ? '<button class="btn small" data-act="dr-link">Link provider order</button>' : '') +
        (canNotPurchased ? '<button class="btn small" data-act="dr-notpurchased">Mark not purchased</button>' : '') +
        (canFail ? '<button class="btn small danger" data-act="dr-fail">Mark failed</button>' : '') + '</div>' +
        '<p class="muted small" style="margin:10px 0 0">Refunds recorded here are payments you already made manually. This dashboard moves no money.</p></div>';
      body.dataset.id = id;
    }).catch(function (e) { body.innerHTML = '<div class="banner bad">' + icon('warn', 18) + '<div>' + esc(e.message) + '</div></div>'; });
  }
  function refreshDrawer() { var b = $('dBody'); if (b && b.dataset.id) loadNumOrder(b.dataset.id, b); }
  function afterChange() { refreshDrawer(); if (!/^(num-orders|activations|reconcile|num-payments)$/.test(S.route)) return; softReload(); }
  function softReload() {
    var token = ++loadToken, id = S.route;
    Promise.resolve(RENDER[id]()).then(function (html) {
      if (token !== loadToken) return;
      main.innerHTML = '<div class="view">' + html + '</div>';
      if (RENDER[id].after) RENDER[id].after();
    }).catch(function () {});
  }

  /* ---------- actions ---------- */
  var ACT = {
    refresh: function () { load(); },
    'lp-filter': function (d) { S.v('lytax-payments').status = d.v; softReload(); },
    'np-filter': function (d) { S.v('num-payments').status = d.v; softReload(); },
    'nc-toggle': function (d, btn) {
      var turnOn = d.on === '1';
      busy(btn, post('/api/admin/virtual-numbers/switch', { enabled: turnOn }).then(function (r) { toast(turnOn ? 'Numbers are now ON.' : 'Numbers are now OFF.', 'ok'); softReload(); }, fail));
    },
    'nc-scope': function (d) { var v = S.v('num-catalog'); v.scope = d.v; v.country = ''; softReload(); },
    'nc-refresh': function (d, btn) { S.v('num-catalog').fresh = true; softReload(); },
    'nc-seen': function (d, btn) {
      var v = S.v('num-catalog');
      busy(btn, post('/api/admin/virtual-numbers/catalog/seen?scope=' + v.scope + (v.country ? '&country=' + encodeURIComponent(v.country) : '')).then(function () { toast('Marked as seen.', 'ok'); softReload(); }, fail));
    },
    'no-state': function (d) { S.v('num-orders').state = d.v; softReload(); },
    'svc-more': function () { S.v('lytax-services').all = true; RENDER['lytax-services'].after(); },
    'svc-refresh': function (d, btn) {
      busy(btn, post('/api/admin/services/refresh').then(function (r) { toast((r.message || 'Catalogue refreshed.') + (r.count ? ' ' + r.count + ' services.' : ''), 'ok'); load(); }, fail));
    },
    'vn-refresh': function (d, btn) {
      busy(btn, post('/api/admin/virtual-numbers/refresh?scope=global').then(function (r) { toast((r.message || 'Refreshed.') + ' ' + (r.services_loaded != null ? r.services_loaded + ' services loaded.' : ''), 'ok'); }, fail));
    },
    'lo-retry': function (d, btn) {
      var o = S.rows.lorders[d.id]; if (!o) return;
      var uncertain = /uncertain/i.test(o.status);
      modal({
        title: 'Retry provider submission for order #' + o.id,
        body: (uncertain ? '<strong>Warning: the previous attempt may have succeeded.</strong> Check the provider&rsquo;s own order list first. Retrying an order that already exists will buy it twice and cannot be undone. ' : 'This sends the paid order to the provider. ') + 'Continue only if you have confirmed it is not already there.',
        strong: true, tone: 'danger', confirm: 'Retry submission'
      }).then(function (v) {
        if (!v) return;
        busy(btn, post('/api/admin/orders/' + o.id + '/retry-provider').then(function (r) { toast(r.message || 'Submitted.', 'ok'); load(); }, function (e) { fail(e); load(); }));
      });
    },
    'lp-confirm': function (d, btn) {
      var p = S.rows.lpay[d.id]; if (!p) return;
      modal({ title: 'Confirm payment', body: 'Confirm <strong>' + money(p.amount) + '</strong> from <strong>' + esc(p.sender_name || 'sender') + '</strong> (ref <span class="mono">' + esc(p.payment_reference) + '</span>) for order #' + p.order_id + '? Only confirm after seeing the credit in OPay. The order will then be sent to the provider.', strong: true, confirm: 'Confirm payment', tone: 'ok',
        fields: [{ name: 'admin_note', label: 'Note', type: 'text' }] }).then(function (v) {
        if (!v) return;
        busy(btn, post('/api/admin/payments/' + p.id + '/confirm', { admin_note: v.admin_note }).then(function (r) { toast(r.message || 'Confirmed.', 'ok'); load(); }, function (e) { fail(e); load(); }));
      });
    },
    'lp-reject': function (d, btn) {
      var p = S.rows.lpay[d.id]; if (!p) return;
      modal({ title: 'Reject payment', body: 'Reject the payment for order #' + p.order_id + '? The customer will see the order as payment rejected.', confirm: 'Reject payment', tone: 'danger',
        fields: [{ name: 'admin_note', label: 'Reason', type: 'textarea', required: true }] }).then(function (v) {
        if (!v) return;
        busy(btn, post('/api/admin/payments/' + p.id + '/reject', { admin_note: v.admin_note }).then(function (r) { toast(r.message || 'Rejected.', 'ok'); load(); }, function (e) { fail(e); load(); }));
      });
    },
    'np-confirm': function (d, btn) {
      var p = S.rows.npay[d.id]; if (!p) return;
      modal({ title: 'Confirm number payment', body: 'Confirm <strong>' + money(p.amount_ngn) + '</strong> from <strong>' + esc(p.sender_name || 'sender') + '</strong> (ref <span class="mono">' + esc(p.payment_reference) + '</span>) for number order #' + p.order_id + '?<br><br>Confirm only after you have seen this credit in OPay. This does <strong>not</strong> buy a number; the customer taps Get Number when ready.', strong: true, confirm: 'Confirm payment', tone: 'ok',
        fields: [{ name: 'admin_note', label: 'Note', type: 'text' }] }).then(function (v) {
        if (!v) return;
        busy(btn, post('/api/admin/virtual-numbers/payments/' + p.id + '/confirm', { admin_note: v.admin_note }).then(function (r) { toast(r.message || 'Payment verified.', 'ok'); softReload(); }, function (e) { fail(e); softReload(); }));
      });
    },
    'np-reject': function (d, btn) {
      var p = S.rows.npay[d.id]; if (!p) return;
      modal({ title: 'Reject number payment', body: 'Reject the payment for number order #' + p.order_id + '? The customer will see your reason.', confirm: 'Reject payment', tone: 'danger',
        fields: [{ name: 'admin_note', label: 'Reason shown to customer', type: 'textarea', required: true }],
        validate: function (v) { return v.admin_note.length < 3 ? 'Enter a reason of at least 3 characters.' : ''; } }).then(function (v) {
        if (!v) return;
        busy(btn, post('/api/admin/virtual-numbers/payments/' + p.id + '/reject', { admin_note: v.admin_note }).then(function (r) { toast(r.message || 'Rejected.', 'ok'); softReload(); }, function (e) { fail(e); softReload(); }));
      });
    },
    'open-num': function (d, btn, ev) { ev.preventDefault(); openNumOrder(d.id); },
    'no-open': function (d) { openNumOrder(d.id); },
    'dr-note': function (d, btn) {
      var id = $('dBody').dataset.id;
      modal({ title: 'Add admin note', confirm: 'Save note', fields: [{ name: 'note', label: 'Note', type: 'textarea', required: true }] }).then(function (v) {
        if (!v) return;
        busy(btn, post('/api/admin/virtual-numbers/orders/' + id + '/note', { note: v.note }).then(function () { toast('Note added.', 'ok'); refreshDrawer(); }, fail));
      });
    },
    'dr-refund': function (d, btn) {
      var o = S.rows.detail, id = o.id;
      modal({ title: 'Record manual refund', body: 'Records a refund you already paid manually; moves no money.', confirm: 'Record refund', tone: 'danger',
        fields: [{ name: 'amount_ngn', label: 'Amount refunded (₦)', type: 'number', step: '0.01', value: o.customer_price_ngn, required: true }, { name: 'note', label: 'Note (how it was paid)', type: 'textarea' }],
        validate: function (v) { var n = Number(v.amount_ngn); return !(n > 0) || n > o.customer_price_ngn ? 'Enter an amount between 0 and ' + money(o.customer_price_ngn) + '.' : ''; } }).then(function (v) {
        if (!v) return;
        busy(btn, post('/api/admin/virtual-numbers/orders/' + id + '/refund', { amount_ngn: Number(v.amount_ngn), note: v.note }).then(function (r) { toast(r.message || 'Refund recorded.', 'ok'); afterChange(); }, fail));
      });
    },
    'dr-notpurchased': function (d, btn) {
      var id = S.rows.detail.id;
      modal({ title: 'Mark as not purchased', body: '<strong>Only do this if you have checked the supplier&rsquo;s order list and nothing was bought for this order.</strong> The customer will be able to tap Get Number again, which buys a number. If a number was bought, link it instead.', strong: true, confirm: 'Mark not purchased', tone: 'danger',
        fields: [{ name: 'note', label: 'How did you confirm this?', type: 'textarea', required: true }] }).then(function (v) {
        if (!v) return;
        busy(btn, post('/api/admin/virtual-numbers/orders/' + id + '/resolve', { action: 'not_purchased', note: v.note }).then(function (r) { toast(r.message || 'Updated.', 'ok'); afterChange(); }, fail));
      });
    },
    'dr-fail': function (d, btn) {
      var id = S.rows.detail.id;
      modal({ title: 'Mark order as failed', body: 'The order will be closed as failed and flagged for refund review. This does not refund anything by itself.', confirm: 'Mark failed', tone: 'danger',
        fields: [{ name: 'note', label: 'Reason', type: 'textarea', required: true }] }).then(function (v) {
        if (!v) return;
        busy(btn, post('/api/admin/virtual-numbers/orders/' + id + '/resolve', { action: 'mark_failed', note: v.note }).then(function (r) { toast(r.message || 'Updated.', 'ok'); afterChange(); }, fail));
      });
    },
    'dr-link': function (d, btn) { linkDialog(S.rows.detail.id, S.rows.detail.provider_order_number || '', btn); },
    'dr-lookup': function (d, btn) {
      busy(btn, post('/api/admin/virtual-numbers/reconcile', { provider_order_number: d.no }).then(function (r) { $('drLookup').innerHTML = lookupHtml(r.provider_order || {}); }, fail));
    },
    'rc-list': function (d, btn) {
      busy(btn, post('/api/admin/virtual-numbers/reconcile', {}).then(function (r) {
        S.v('reconcile').provider = r.provider_orders || [];
        $('providerList').innerHTML = providerListHtml(S.v('reconcile').provider);
      }, fail));
    },
    'rc-link': function (d, btn) {
      modal({ title: 'Link provider order ' + d.no, body: 'Attach this supplier order to a local number order. The supplier order is checked first.', confirm: 'Continue',
        fields: [{ name: 'order_id', label: 'Local number order ID', type: 'number', required: true }],
        validate: function (v) { return !/^\d+$/.test(v.order_id) ? 'Enter the local order number, e.g. 42.' : ''; } }).then(function (v) {
        if (v) linkDialog(Number(v.order_id), d.no, btn);
      });
    },
    'ann-toggle': function (d, btn) {
      busy(btn, post('/api/admin/announcements/' + d.id).then(function (r) { toast(r.message || 'Updated.', 'ok'); load(); }, fail));
    },
    bal: function (d, btn) {
      busy(btn, api('/api/wallet').then(function (r) { $('balOut').innerHTML = '<div style="font-size:24px;font-weight:700">' + (r.currency === 'NGN' || !r.currency ? money(r.balance) : esc(r.balance) + ' ' + esc(r.currency)) + '</div>'; }, fail));
    },
    'tg-webhook': function (d, btn) {
      busy(btn, post('/api/admin/telegram/setup-webhook').then(function (r) { toast(r.message || 'Done.', 'ok'); }, fail));
    }
  };
  function linkDialog(orderId, number, btn) {
    modal({ title: 'Link provider order to #' + orderId, body: 'Enter what the supplier shows for this purchase. If you also give the session ID and phone number, the order becomes Active and the customer sees their number.', confirm: 'Link order',
      fields: [{ name: 'provider_order_number', label: 'Provider order number', value: number, required: true }, { name: 'provider_session_id', label: 'Provider session ID', type: 'text' }, { name: 'phone_number', label: 'Phone number', type: 'text' }, { name: 'note', label: 'Note', type: 'text' }] }).then(function (v) {
      if (!v) return;
      var body = { action: 'link_provider', provider_order_number: v.provider_order_number, note: v.note };
      if (v.provider_session_id) body.provider_session_id = v.provider_session_id;
      if (v.phone_number) body.phone_number = v.phone_number;
      busy(btn, post('/api/admin/virtual-numbers/orders/' + orderId + '/resolve', body).then(function (r) { toast(r.message || 'Linked.', 'ok'); afterChange(); }, fail));
    });
  }

  document.addEventListener('click', function (e) {
    var el = e.target.closest('[data-act]');
    if (!el || !ACT[el.dataset.act]) return;
    if (el.classList.contains('is-busy')) return;
    ACT[el.dataset.act](el.dataset, el, e);
  });

  /* ---------- nav drawer (mobile) ---------- */
  function openNav() { $('sidebar').classList.add('open'); $('scrim').classList.add('show'); }
  function closeNav() { $('sidebar').classList.remove('open'); $('scrim').classList.remove('show'); }

  /* ---------- auth ---------- */
  function showAuth(mode, user) {
    $('boot').classList.add('hidden');
    $('app').classList.add('hidden');
    $('auth').classList.remove('hidden');
    var denied = mode === 'denied';
    $('loginForm').classList.toggle('hidden', denied);
    $('denied').classList.toggle('hidden', !denied);
    $('authTitle').textContent = denied ? 'Access denied' : 'Admin sign in';
    $('authLead').classList.toggle('hidden', denied);
    if (denied) $('deniedUser').textContent = (user || S.me || {}).email || 'this account';
    else setTimeout(function () { $('loginEmail').focus(); }, 30);
  }
  function showApp() {
    $('boot').classList.add('hidden');
    $('auth').classList.add('hidden');
    $('app').classList.remove('hidden');
    $('whoName').textContent = S.me.username || S.me.email;
    if (!location.hash) location.hash = '#/overview';
    route();
    // keep sidebar badges fresh without blocking the page
    if (S.route !== 'overview') api('/api/admin/overview').then(function (d) { S.counts = d; paintBadges(); }, function () {});
  }
  function gate(user) {
    S.me = user;
    if (!user.is_admin) { showAuth('denied', user); return; }
    showApp();
  }
  function logout() {
    post('/api/logout').catch(function () {}).then(function () { S.me = null; S.view = {}; S.counts = {}; paintBadges(); $('loginPassword').value = ''; showAuth('login'); });
  }

  function init() {
    main = $('main');
    buildNav();
    function logoFallback(img, fb) { img.addEventListener('error', function () { img.classList.add('hidden'); if (fb) fb.classList.remove('hidden'); }); }
    logoFallback($('sideLogo'), $('sideLogoFallback'));
    $('authLogo').addEventListener('error', function () { this.outerHTML = '<span class="logo-fallback">ZENITH <b>BOOST</b></span>'; });
    $('menuBtn').onclick = openNav; $('sideClose').onclick = closeNav; $('scrim').onclick = closeNav;
    $('logoutBtn').onclick = logout; $('deniedLogout').onclick = logout;
    window.addEventListener('hashchange', function () { if (S.me && S.me.is_admin) route(); });
    $('loginForm').addEventListener('submit', function (e) {
      e.preventDefault();
      var email = $('loginEmail').value.trim(), pw = $('loginPassword').value;
      if (!email || !pw) { $('loginMsg').textContent = 'Enter your email and password.'; $('loginMsg').classList.add('show'); return; }
      $('loginMsg').textContent = '';
      busy($('loginBtn'), post('/api/login', { email: email, password: pw }).then(function (d) {
        return d.user ? d.user : api('/api/me');
      }).then(gate, function (er) { $('loginMsg').textContent = er.message; $('loginMsg').classList.add('show'); }));
    });
    api('/api/me', { timeout: 30000 }).then(gate, function (e) {
      if (e.status === 401) showAuth('login');
      else { showAuth('login'); $('loginMsg').textContent = e.message; $('loginMsg').classList.add('show'); }
    });
  }
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', init); else init();
})();
