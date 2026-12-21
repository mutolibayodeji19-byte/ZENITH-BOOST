/* ZENITH BOOST customer site (hash-routed single page app, no dependencies). */
(() => {
'use strict';

const API = String(window.ZENITH_API_BASE || 'https://zenith-boost-api.onrender.com').replace(/\/$/, '');
const $ = (s, r = document) => r.querySelector(s);
const $$ = (s, r = document) => [...r.querySelectorAll(s)];
const esc = s => String(s ?? '').replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
const ngn = n => '₦' + Number(n || 0).toLocaleString('en-NG', { minimumFractionDigits: 2, maximumFractionDigits: 2 });
const num = n => Number(n || 0).toLocaleString('en-NG');
const uuid = () => (crypto.randomUUID ? crypto.randomUUID() : 'xxxxxxxx-xxxx-4xxx-8xxx-xxxxxxxxxxxx'.replace(/[x]/g, () => (Math.random() * 16 | 0).toString(16)));
const fdate = s => { const d = new Date(s); return isNaN(d) ? '' : d.toLocaleDateString('en-NG', { day: 'numeric', month: 'short', year: 'numeric' }); };
const ftime = s => { const d = new Date(s); return isNaN(d) ? '' : d.toLocaleString('en-NG', { day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit' }); };

/* ---------- icons (simple stroke set) ---------- */
const ICONS = {
  home: '<path d="M3 11l9-7 9 7v9a1 1 0 0 1-1 1h-5v-6h-6v6H4a1 1 0 0 1-1-1z"/>',
  orders: '<path d="M7 3h8l4 4v13a1 1 0 0 1-1 1H7a1 1 0 0 1-1-1V4a1 1 0 0 1 1-1z"/><path d="M14 3v5h5M9 13h6M9 17h6"/>',
  bag: '<path d="M5 8h14l-1 12H6z"/><path d="M9 8V6a3 3 0 0 1 6 0v2"/>',
  layers: '<path d="M12 3l9 5-9 5-9-5z"/><path d="M3 13l9 5 9-5"/>',
  phone: '<rect x="7" y="2.5" width="10" height="19" rx="2.5"/><path d="M11 18.5h2"/>',
  user: '<circle cx="12" cy="8" r="4"/><path d="M4 21c1-4 4-6 8-6s7 2 8 6"/>',
  copy: '<rect x="9" y="9" width="11" height="11" rx="2"/><path d="M5 15V6a2 2 0 0 1 2-2h9"/>',
  card: '<rect x="3" y="5" width="18" height="14" rx="2.5"/><path d="M3 10h18M7 15h4"/>',
  bell: '<path d="M6 17V11a6 6 0 0 1 12 0v6l1.5 2h-15z"/><path d="M10 21h4"/>',
  help: '<circle cx="12" cy="12" r="9"/><path d="M9.5 9.5a2.5 2.5 0 1 1 3.5 2.3c-.7.4-1 1-1 1.7M12 17h.01"/>',
  out: '<path d="M10 4H5a1 1 0 0 0-1 1v14a1 1 0 0 0 1 1h5M15 8l4 4-4 4M19 12H9"/>',
  chev: '<path d="M9 6l6 6-6 6"/>',
  check: '<path d="M5 12.5l4.5 4.5L19 7.5"/>'
};
const ic = n => `<svg class="i" viewBox="0 0 24 24" aria-hidden="true">${ICONS[n] || ''}</svg>`;

/* ---------- state ---------- */
let me = null;
const cache = new Map();      // path -> {t, data}
const inflight = new Map();   // path -> Promise (GET de-duplication)
let timers = [];              // intervals/timeouts owned by the current view
let renderTok = 0;
let config = null;
const store = { get(k) { try { return localStorage.getItem(k); } catch { return null; } }, set(k, v) { try { v == null ? localStorage.removeItem(k) : localStorage.setItem(k, v); } catch { /* storage may be blocked */ } } };

/* ---------- API ---------- */
class ApiError extends Error { constructor(m, status, data) { super(m); this.status = status; this.data = data || {}; } }

async function api(path, opt = {}) {
  const method = opt.method || 'GET';
  const isGet = method === 'GET';
  if (isGet && opt.ttl) {
    const hit = cache.get(path);
    if (hit && Date.now() - hit.t < opt.ttl) return hit.data;
  }
  if (isGet && inflight.has(path)) return inflight.get(path);
  const run = (async () => {
    const ctl = new AbortController();
    const to = setTimeout(() => ctl.abort(), opt.timeout || 15000);
    let res, data = {};
    try {
      res = await fetch(API + path, { method, credentials: 'include', signal: ctl.signal, headers: { 'Content-Type': 'application/json' }, body: opt.body !== undefined ? JSON.stringify(opt.body) : undefined });
      try { data = await res.json(); } catch { data = {}; }
    } catch (e) {
      throw new ApiError(e.name === 'AbortError' ? 'This is taking longer than expected. Please try again.' : "Can't reach the server. Check your connection and try again.", 0);
    } finally { clearTimeout(to); }
    if (!res.ok) {
      if (res.status === 401 && !opt.noAuthRedirect) sessionLost();
      throw new ApiError(data.message || data.error || 'Something went wrong. Please try again.', res.status, data);
    }
    if (isGet && opt.ttl) cache.set(path, { t: Date.now(), data });
    return data;
  })();
  if (isGet) { inflight.set(path, run); run.finally(() => inflight.delete(path)).catch(() => {}); }
  return run;
}
const bust = (...prefixes) => { for (const k of [...cache.keys()]) if (prefixes.some(p => k.startsWith(p))) cache.delete(k); };

function sessionLost() {
  if (!me) return;
  me = null; store.set('zb_u', null); cache.clear();
  toast('Your session ended. Please log in again.', 'bad');
  go('/login');
}

/* ---------- toasts & sheets ---------- */
function toast(msg, type = '') {
  const t = document.createElement('div');
  t.className = 'toast ' + type; t.textContent = msg;
  $('#toasts').appendChild(t);
  setTimeout(() => { t.classList.add('out'); setTimeout(() => t.remove(), 250); }, 3200);
}
function sheet(html, onMount) {
  closeSheet();
  const root = $('#sheetRoot');
  root.innerHTML = `<div class="scrim" data-act="scrim"><div class="sheet" role="dialog" aria-modal="true">${html}</div></div>`;
  const first = root.querySelector('button,input'); if (first) first.focus();
  if (onMount) onMount(root);
}
function closeSheet() { $('#sheetRoot').innerHTML = ''; }
async function copy(text) {
  try { await navigator.clipboard.writeText(text); }
  catch { const t = document.createElement('textarea'); t.value = text; document.body.appendChild(t); t.select(); try { document.execCommand('copy'); } catch { /* ignore */ } t.remove(); }
  toast('Copied', 'ok');
}

/* ---------- routing ---------- */
const go = p => { if (location.hash === '#' + p) route(); else location.hash = p; };
function parseHash() {
  const raw = location.hash.replace(/^#/, '') || '/';
  const [path, qs = ''] = raw.split('?');
  return { path: path.replace(/\/+$/, '') || '/', q: Object.fromEntries(new URLSearchParams(qs)) };
}
function clearTimers() { timers.forEach(t => { clearInterval(t); clearTimeout(t); }); timers = []; }
const every = (fn, ms) => { const t = setInterval(() => { if (!document.hidden) fn(); }, ms); timers.push(t); return t; };

const PRIVATE = /^\/(home|orders|new-order|services|numbers|payment|account|announcements)/;
async function route() {
  const tok = ++renderTok;
  clearTimers(); closeSheet();
  const { path, q } = parseHash();
  let view;
  if (PRIVATE.test(path) && !me) { go('/login'); return; }
  if (me && (path === '/' || path === '/login' || path === '/register')) { go('/home'); return; }
  if (path === '/') view = landingView;
  else if (path === '/login') view = loginView;
  else if (path === '/register') view = registerView;
  else if (path === '/home') view = homeView;
  else if (path === '/services') view = servicesView;
  else if (path === '/new-order') view = newOrderView;
  else if (path === '/orders') view = ordersView;
  else if (/^\/orders\/\d+$/.test(path)) view = (q, alive) => lytaxOrderView(path.split('/')[2], alive);
  else if (path === '/numbers') view = numbersView;
  else if (/^\/numbers\/order\/\d+$/.test(path)) view = (q, alive) => numberOrderView(path.split('/')[3], alive);
  else if (path === '/payment') view = paymentView;
  else if (path === '/account') view = accountView;
  else if (path === '/announcements') view = announcementsView;
  else view = notFoundView;
  setChrome(path);
  try { await view(q, () => tok === renderTok); }
  catch (e) { if (tok === renderTok) failView(e, route); }
  if (tok === renderTok) window.scrollTo(0, 0);
}
function mount(html) { $('#view').innerHTML = `<div class="view">${html}</div>`; }
function failView(e, retry) {
  mount(`<div class="card empty"><h3>Couldn't load this page</h3><p>${esc(e.message || 'Please try again.')}</p><button class="btn primary" data-act="retry">Try again</button></div>`);
  retryFn = retry;
}
let retryFn = null;
const skeleton = (n = 3) => Array.from({ length: n }, () => '<div class="card" style="margin-bottom:12px"><div class="sk line w60"></div><div class="sk line"></div><div class="sk line w40"></div></div>').join('');

function setChrome(path) {
  document.body.classList.toggle('out', !me);
  const items = [['/home', 'Home', 'home'], ['/new-order', 'New order', 'bag'], ['/services', 'Services', 'layers'], ['/numbers', 'Numbers', 'phone'], ['/orders', 'Orders', 'orders']];
  const on = h => path === h || (h === '/orders' && path.startsWith('/orders')) || (h === '/numbers' && path.startsWith('/numbers'));
  const dn = $('#dnav');
  dn.classList.toggle('hidden', !me);
  dn.innerHTML = me ? items.map(([h, l]) => `<a href="#${h}" class="${on(h) ? 'on' : ''}">${l}</a>`).join('') : '';
  const tb = [['/home', 'Home', 'home'], ['/orders', 'Orders', 'orders'], ['/new-order', 'New order', 'bag', 'mid'], ['/services', 'Services', 'layers'], ['/numbers', 'Numbers', 'phone']];
  $('#tabbar').innerHTML = me ? tb.map(([h, l, i, m]) => m
    ? `<a href="#${h}" class="mid ${on(h) ? 'on' : ''}"><span class="fab">${ic(i)}</span><em>${l}</em></a>`
    : `<a href="#${h}" class="${on(h) ? 'on' : ''}">${ic(i)}<span>${l}</span></a>`).join('') : '';
  $('#topRight').innerHTML = me
    ? `<div class="who"><a class="av" href="#/account" aria-label="Account">${esc((me.username || '?')[0].toUpperCase())}</a></div>`
    : `<div class="row" style="gap:8px"><a class="btn ghost" href="#/login">Log in</a><a class="btn primary" href="#/register">Sign up</a></div>`;
}

/* ---------- shared bits ---------- */
function badge(text, kind) {
  const s = String(text || '').toLowerCase();
  kind = kind || (/(complete|verified|active|success|done|accepted)/.test(s) ? 'green'
    : /(reject|fail|cancel|expire|declin)/.test(s) ? 'red'
    : /(uncertain|review|partial)/.test(s) ? 'amber'
    : /(pending|submitted|awaiting|ready|process|progress|submitting)/.test(s) ? 'blue' : '');
  return `<span class="badge ${kind}">${esc(text || '—')}</span>`;
}
function stepper(labels, done, fail = -1) {
  return `<ol class="steps">${labels.map((l, i) => `<li class="${i === fail ? 'fail' : i < done ? 'done' : i === done ? 'now' : ''}">${esc(l)}</li>`).join('')}</ol>`;
}
function copyRow(label, value, mono) {
  return `<div class="copy-row"><div><div class="l">${esc(label)}</div><div class="v ${mono ? 'mono' : ''}">${esc(value)}</div></div><button class="btn sm" type="button" data-act="copy" data-v="${esc(value)}" aria-label="Copy ${esc(label)}">${ic('copy')}</button></div>`;
}
const loading = (btn, on, label) => { if (!btn) return; if (on) { btn.dataset.l = btn.innerHTML; btn.disabled = true; btn.innerHTML = `<span class="spin"></span> ${esc(label || 'Please wait')}`; } else { btn.disabled = false; if (btn.dataset.l) btn.innerHTML = btn.dataset.l; } };
const payLabel = s => ({ Verified: 'Verified', Rejected: 'Rejected', Submitted: 'Checking payment', Pending: 'Awaiting payment' }[s] || s || '—');

async function getConfig() {
  if (config) return config;
  try { config = await api('/api/config', { ttl: 300000, noAuthRedirect: true }); } catch { config = { support: {} }; }
  return config;
}
function supportLinks(c, cls = 'btn') {
  const s = (c && c.support) || {};
  const out = [];
  if (s.whatsapp) out.push(`<a class="${cls}" href="${esc(s.whatsapp)}" target="_blank" rel="noopener">WhatsApp</a>`);
  if (s.telegram) out.push(`<a class="${cls}" href="${esc(s.telegram)}" target="_blank" rel="noopener">Telegram</a>`);
  if (s.email) out.push(`<a class="${cls}" href="mailto:${esc(s.email)}">Email</a>`);
  return out;
}
async function loadAnnouncements() { return (await api('/api/announcements', { ttl: 120000, noAuthRedirect: true })).announcements || []; }

/* ---------- landing / auth ---------- */
async function landingView() {
  mount(`
  <section class="navy-card hero card enter" style="border:0">
    <h1>Verification numbers and social media growth, in one place.</h1>
    <p>Pay in naira by bank transfer. We check every payment by hand before anything is bought, so you always know where your money is.</p>
    <div class="row"><a class="btn primary big" href="#/register">Create account</a><a class="btn ghost big" href="#/login">Log in</a></div>
  </section>
  <div class="two" style="margin-top:16px">
    <article class="card enter" style="--i:1"><div class="tile"><span class="ic">${ic('phone')}</span><div><h3>Virtual numbers</h3><p class="muted small">Pick an app and country, pay, then tap Get Number. Your code appears on the same page.</p></div></div></article>
    <article class="card enter" style="--i:2"><div class="tile"><span class="ic">${ic('layers')}</span><div><h3>Social media boosting</h3><p class="muted small">Followers, likes and views for the big platforms, priced per 1,000 in naira.</p></div></div></article>
  </div>
  <h2 style="margin:28px 0 12px">How it works</h2>
  <div class="three">
    <div class="card enter" style="--i:3"><div class="step-n">1</div><h3>Choose</h3><p class="muted small">Browse numbers or boosting services and place an order. You see the exact price first.</p></div>
    <div class="card enter" style="--i:4"><div class="step-n">2</div><h3>Pay by transfer</h3><p class="muted small">Send the exact amount to our account, then submit your transfer reference.</p></div>
    <div class="card enter" style="--i:5"><div class="step-n">3</div><h3>We verify, you receive</h3><p class="muted small">Once we confirm your transfer, your order goes ahead. Track it from your orders page.</p></div>
  </div>
  <div class="foot"><span>© ZENITH BOOST</span><span id="lpSupport" class="row" style="gap:12px"></span></div>`);
  getConfig().then(c => { const el = $('#lpSupport'); if (el) { const l = supportLinks(c, ''); el.innerHTML = l.length ? 'Support: ' + l.join(' · ') : ''; } });
}

function authShell(title, sub, inner) { mount(`<div class="auth"><div class="card enter"><h1>${title}</h1><p class="muted" style="margin-bottom:18px">${sub}</p>${inner}</div></div>`); }
async function loginView() {
  authShell('Welcome back', 'Log in to your account.', `
  <form data-form="login" novalidate>
    <div class="field"><label for="le">Email</label><input id="le" name="email" type="email" autocomplete="email" required></div>
    <div class="field"><label for="lp">Password</label><input id="lp" name="password" type="password" autocomplete="current-password" required></div>
    <div id="fm" class="notice bad hidden" role="alert"></div>
    <button class="btn primary block big" type="submit" style="margin-top:12px">Log in</button>
  </form>
  <p class="muted small" style="margin-top:16px;text-align:center">New here? <a href="#/register">Create an account</a></p>`);
}
async function registerView() {
  authShell('Create your account', 'It takes a minute.', `
  <form data-form="register" novalidate>
    <div class="field"><label for="ru">Username</label><input id="ru" name="username" autocomplete="username" minlength="3" maxlength="40" required></div>
    <div class="field"><label for="re">Email</label><input id="re" name="email" type="email" autocomplete="email" required></div>
    <div class="field"><label for="rp">Password</label><input id="rp" name="password" type="password" autocomplete="new-password" minlength="10" required><div class="hint">At least 10 characters.</div></div>
    <div class="field"><label for="rc">Confirm password</label><input id="rc" name="confirm" type="password" autocomplete="new-password" required></div>
    <div id="fm" class="notice bad hidden" role="alert"></div>
    <button class="btn primary block big" type="submit" style="margin-top:12px">Create account</button>
  </form>
  <p class="muted small" style="margin-top:16px;text-align:center">Already registered? <a href="#/login">Log in</a></p>`);
}
function formError(msg) { const el = $('#fm'); if (el) { el.textContent = msg; el.classList.remove('hidden'); } }
async function submitAuth(kind, form) {
  const d = Object.fromEntries(new FormData(form));
  const btn = $('button[type=submit]', form);
  if (kind === 'register' && d.password !== d.confirm) return formError('Passwords do not match.');
  if (!d.email || !d.password) return formError('Enter your email and password.');
  loading(btn, true, kind === 'login' ? 'Logging in' : 'Creating account');
  try {
    const body = kind === 'login' ? { email: d.email, password: d.password } : { username: d.username, email: d.email, password: d.password };
    const r = await api(kind === 'login' ? '/api/login' : '/api/register', { method: 'POST', body, noAuthRedirect: true });
    // The login response carries the user, so we go straight to the dashboard (no /api/me round trip).
    me = r.user || await api('/api/me');
    store.set('zb_u', JSON.stringify(me));
    go('/home');
  } catch (e) { formError(e.message); loading(btn, false); }
}
async function logout() {
  try { await api('/api/logout', { method: 'POST', noAuthRedirect: true }); } catch { /* leaving anyway */ }
  me = null; store.set('zb_u', null); cache.clear(); go('/');
}

/* ---------- home ---------- */
async function homeView(_q, alive) {
  mount(`
  <div class="page-h"><div><h1>Hi, ${esc(me.username)}</h1><p>What would you like to do?</p></div></div>
  <div class="two">
    <a class="card tile enter" href="#/numbers"><span class="ic">${ic('phone')}</span><div style="flex:1"><h3>Get a virtual number</h3><p class="muted small">Receive verification codes</p></div>${ic('chev')}</a>
    <a class="card tile enter" style="--i:1" href="#/new-order"><span class="ic">${ic('bag')}</span><div style="flex:1"><h3>Boost social media</h3><p class="muted small">Followers, likes, views</p></div>${ic('chev')}</a>
  </div>
  <div id="ann"></div>
  <div class="card enter" style="--i:2;margin-top:16px"><div class="row between" style="margin-bottom:6px"><h2>Recent orders</h2><a href="#/orders" class="small">View all</a></div><div id="recent">${'<div class="sk line"></div>'.repeat(4)}</div></div>
  <div class="two" style="margin-top:16px">
    <a class="card tile" href="#/payment"><span class="ic">${ic('card')}</span><div style="flex:1"><h3>How to pay</h3><p class="muted small">Bank transfer details</p></div>${ic('chev')}</a>
    <a class="card tile" href="#/account"><span class="ic">${ic('help')}</span><div style="flex:1"><h3>Help and account</h3><p class="muted small">Support and settings</p></div>${ic('chev')}</a>
  </div>`);
  // Announcements: fetched lazily, once per 2 minutes (cached).
  loadAnnouncements().then(list => {
    if (!alive() || !list.length) return;
    const a = list[0];
    $('#ann').innerHTML = `<a class="card tile enter" style="margin-top:16px" href="#/announcements"><span class="ic">${ic('bell')}</span><div style="flex:1;min-width:0"><div class="tag">Announcement</div><h3>${esc(a.title)}</h3><p class="muted small" style="overflow:hidden;text-overflow:ellipsis;white-space:nowrap">${esc(a.body)}</p></div></a>`;
  }).catch(() => {});
  const [b, n] = await Promise.allSettled([api('/api/orders', { ttl: 20000 }), api('/api/virtual-numbers/orders', { ttl: 20000 })]);
  if (!alive()) return;
  const rows = [];
  if (b.status === 'fulfilled') b.value.orders.forEach(o => rows.push({ k: 'Boost', t: o.service, s: o.status, amt: o.customer_total, at: o.created_at, href: '#/orders/' + o.id }));
  if (n.status === 'fulfilled') n.value.orders.forEach(o => rows.push({ k: 'Number', t: o.service_name + (o.country ? ' · ' + o.country : ''), s: o.order_status, amt: o.price_ngn, at: o.created_at, href: '#/numbers/order/' + o.id }));
  rows.sort((x, y) => new Date(y.at) - new Date(x.at));
  const el = $('#recent');
  if (b.status === 'rejected' && n.status === 'rejected') { el.innerHTML = `<p class="muted small">Couldn't load your orders. <button class="link-btn" data-act="retry">Retry</button></p>`; retryFn = route; return; }
  el.innerHTML = rows.length ? `<ul class="list">${rows.slice(0, 5).map(r => `<li><a class="item" href="${r.href}"><div class="main"><div class="tag">${r.k}</div><div class="t">${esc(r.t)}</div><div class="s">${esc(fdate(r.at))}</div></div><div class="end">${badge(r.s)}<div class="small" style="margin-top:4px;font-weight:650">${ngn(r.amt)}</div></div></a></li>`).join('')}</ul>`
    : `<div class="empty" style="padding:20px 0"><p>No orders yet.</p></div>`;
}

/* ---------- Lytax services ---------- */
async function loadServices() { return (await api('/api/services', { ttl: 300000, timeout: 25000 })).services || []; }
let sv = { platform: '', q: '', cat: '', limit: 60 };

async function servicesView(_q, alive) {
  mount(`<div class="page-h"><div><h1>Services</h1><p>Social media boosting, priced per 1,000.</p></div></div><div id="svBody">${skeleton(4)}</div>`);
  const list = await loadServices();
  if (!alive()) return;
  sv = { platform: '', q: '', cat: '', limit: 60 };
  const platforms = [...new Set(list.map(s => s.platform))].sort();
  $('#svBody').innerHTML = `
    <div class="chips" id="svChips"><button class="chip on" data-act="svplat" data-v="">All</button>${platforms.map(p => `<button class="chip" data-act="svplat" data-v="${esc(p)}">${esc(p)}</button>`).join('')}</div>
    <div class="search" style="margin:8px 0 14px"><input id="svq" type="search" placeholder="Search services" aria-label="Search services"><select id="svcat" aria-label="Category"><option value="">All categories</option></select></div>
    <div id="svList" class="grid"></div><div id="svMore" style="text-align:center;margin-top:14px"></div>`;
  const draw = () => {
    const cats = [...new Set(list.filter(s => !sv.platform || s.platform === sv.platform).map(s => s.category))].sort();
    const sel = $('#svcat'); if (sel.dataset.p !== sv.platform) { sel.dataset.p = sv.platform; sel.innerHTML = '<option value="">All categories</option>' + cats.map(c => `<option>${esc(c)}</option>`).join(''); sv.cat = ''; }
    const q = sv.q.toLowerCase();
    const rows = list.filter(s => (!sv.platform || s.platform === sv.platform) && (!sv.cat || s.category === sv.cat) && (!q || `${s.name} ${s.category} ${s.platform}`.toLowerCase().includes(q)));
    $('#svList').innerHTML = rows.length ? rows.slice(0, sv.limit).map((s, i) => `<article class="card svc-card enter" style="--i:${Math.min(i, 8)}">
      <div class="top"><div><div class="tag">${esc(s.platform)} · ${esc(s.category)}</div><div class="nm">${esc(s.name)}</div></div></div>
      <div class="small muted">Min ${num(s.min)} · Max ${num(s.max)} · ${s.refill ? 'Refill available' : 'No refill'}</div>
      <div class="bottom"><div><span class="price">${ngn(s.price_per_1000)}</span> <span class="muted small">/ 1,000</span></div><a class="btn primary sm" href="#/new-order?service=${encodeURIComponent(s.id)}">Order</a></div></article>`).join('')
      : '<div class="card empty" style="grid-column:1/-1"><h3>No matching services</h3><p>Try a different platform or search.</p></div>';
    $('#svMore').innerHTML = rows.length > sv.limit ? `<button class="btn" data-act="svmore">Show more (${rows.length - sv.limit} left)</button>` : '';
  };
  svDraw = draw; draw();
}
let svDraw = () => {};

let pendingOrder = null;
async function newOrderView(q, alive) {
  mount(`<div class="page-h"><div><h1>New order</h1><p>Choose a service, add your link and quantity.</p></div></div><div id="noBody">${skeleton(2)}</div>`);
  const list = await loadServices();
  if (!alive()) return;
  const pre = list.find(s => String(s.id) === String(q.service || ''));
  const platforms = [...new Set(list.map(s => s.platform))].sort();
  $('#noBody').innerHTML = `<div class="card enter"><form data-form="lytax-order" novalidate>
    <div class="field"><label for="op">Platform</label><select id="op" name="platform"><option value="">Select platform</option>${platforms.map(p => `<option ${pre && pre.platform === p ? 'selected' : ''}>${esc(p)}</option>`).join('')}</select></div>
    <div class="field"><label for="os">Service</label><select id="os" name="service" required><option value="">Select service</option></select></div>
    <div id="oinfo" class="small muted" style="margin:-6px 0 14px"></div>
    <div class="field"><label for="ol">Link</label><input id="ol" name="link" type="url" inputmode="url" placeholder="https://" required maxlength="1000"></div>
    <div class="field"><label for="oq">Quantity</label><input id="oq" name="quantity" type="number" inputmode="numeric" min="1" step="1" required></div>
    <div class="field"><label for="oc">Comments (optional)</label><textarea id="oc" name="comments" maxlength="1000"></textarea></div>
    <div class="row between" style="margin:4px 0 14px"><span class="muted">Total</span><span class="price" id="oprice">—</span></div>
    <div id="fm" class="notice bad hidden" role="alert"></div>
    <button class="btn primary block big" type="submit" style="margin-top:12px">Place order</button></form></div><div id="noPay"></div>`;
  const op = $('#op'), os = $('#os'), oq = $('#oq');
  const fill = () => { os.innerHTML = '<option value="">Select service</option>' + list.filter(s => s.platform === op.value).map(s => `<option value="${esc(s.id)}">${esc(s.name)}</option>`).join(''); };
  const price = () => {
    const s = list.find(x => String(x.id) === os.value), n = Number(oq.value);
    $('#oinfo').textContent = s ? `${ngn(s.price_per_1000)} per 1,000 · min ${num(s.min)} · max ${num(s.max)}` : '';
    $('#oprice').textContent = s && Number.isInteger(n) && n >= 1 ? ngn(s.price_per_1000 * n / 1000) : '—';
  };
  op.onchange = () => { fill(); price(); }; os.onchange = price; oq.oninput = price;
  if (pre) { fill(); os.value = String(pre.id); price(); }
}
async function submitLytaxOrder(form) {
  const d = Object.fromEntries(new FormData(form));
  const n = Number(d.quantity);
  if (!d.service) return formError('Choose a service.');
  if (!/^https?:\/\//i.test(d.link || '')) return formError('Enter a full link starting with https://');
  if (!Number.isSafeInteger(n) || n < 1) return formError('Quantity must be a whole number of at least 1.');
  const fields = { service: d.service, link: d.link.trim(), quantity: n, comments: (d.comments || '').trim() };
  const sig = JSON.stringify(fields);
  if (!pendingOrder || pendingOrder.sig !== sig) pendingOrder = { sig, id: uuid() };   // same tap retried => same request id (no duplicate order)
  const btn = $('button[type=submit]', form);
  loading(btn, true, 'Placing order');
  try {
    const r = await api('/api/orders', { method: 'POST', body: { ...fields, request_id: pendingOrder.id }, timeout: 20000 });
    pendingOrder = null; bust('/api/orders');
    toast(r.message || 'Order created', 'ok');
    form.closest('.card').classList.add('hidden');
    $('#noPay').innerHTML = lytaxPayCard(r.order_id, r.customer_total, r.payment, r.payment_instructions);
    window.scrollTo(0, 0);
  } catch (e) { formError(e.message); loading(btn, false); }
}
function lytaxPayCard(id, amount, pay, bank) {
  if (pay && pay.status && pay.status !== 'Pending') return `<div class="card"><div class="notice">${pay.status === 'Submitted' ? 'Your payment details are with us. We will confirm your transfer shortly.' : 'Payment status: ' + esc(payLabel(pay.status))}</div></div>`;
  return `<div class="card enter stack">
    <div><h2>Pay for order #${id}</h2><p class="muted small">Transfer exactly the amount below, then tell us the reference. Nothing is processed until we confirm the transfer.</p></div>
    <div class="notice"><div class="small">Amount to transfer</div><div class="price" style="font-size:26px">${ngn(amount)}</div></div>
    ${bank ? `<div>${copyRow('Bank', bank.bank_name)}${copyRow('Account name', bank.account_name)}${copyRow('Account number', bank.account_number, 1)}${pay ? copyRow('Payment code', pay.payment_code, 1) : ''}</div>`
      : '<div class="notice warn">Bank details are not available yet. Please try again shortly.</div>'}
    <p class="muted small">If your bank app has a narration or remark field, put the payment code there.</p>
    <form data-form="lytax-pay" data-id="${id}" novalidate>
      <div class="field"><label>Sender account name</label><input name="sender_name" required maxlength="120"></div>
      <div class="field"><label>Transfer reference or session ID</label><input name="payment_reference" required minlength="3" maxlength="150"></div>
      <div class="field"><label>Note (optional)</label><input name="payment_note" maxlength="500"></div>
      <div id="fm" class="notice bad hidden" role="alert"></div>
      <button class="btn primary block big" type="submit" style="margin-top:10px">I have made the transfer</button></form></div>`;
}
async function submitLytaxPay(form) {
  const btn = $('button[type=submit]', form); loading(btn, true, 'Sending');
  try {
    const r = await api(`/api/orders/${form.dataset.id}/payment`, { method: 'POST', body: Object.fromEntries(new FormData(form)) });
    bust('/api/orders'); toast(r.message || 'Payment details sent', 'ok');
    go('/orders/' + form.dataset.id);
  } catch (e) { formError(e.message); loading(btn, false); }
}

/* ---------- orders ---------- */
let ordersTab = 'boost';
async function ordersView(q, alive) {
  if (q.t) ordersTab = q.t === 'numbers' ? 'numbers' : 'boost';
  mount(`<div class="page-h"><div><h1>My orders</h1></div></div>
    <div class="seg full" role="tablist" style="max-width:360px;margin-bottom:16px"><button class="${ordersTab === 'boost' ? 'on' : ''}" data-act="otab" data-v="boost">Boosting</button><button class="${ordersTab === 'numbers' ? 'on' : ''}" data-act="otab" data-v="numbers">Numbers</button></div>
    <div id="ol">${skeleton(3)}</div>`);
  if (ordersTab === 'boost') {
    const rows = (await api('/api/orders', { ttl: 10000 })).orders || [];
    if (!alive()) return;
    $('#ol').innerHTML = rows.length ? `<div class="card"><ul class="list">${rows.map(o => `<li><a class="item" href="#/orders/${o.id}"><div class="main"><div class="t">${esc(o.service)}</div><div class="s">#${o.id} · ${num(o.quantity)} · ${esc(fdate(o.created_at))}</div></div><div class="end">${badge(o.status)}<div class="small" style="margin-top:4px;font-weight:650">${ngn(o.customer_total ?? o.charge)}</div></div></a></li>`).join('')}</ul></div>`
      : `<div class="card empty"><h3>No boosting orders yet</h3><p>Your orders will show up here.</p><a class="btn primary" href="#/new-order">Place an order</a></div>`;
  } else {
    const rows = (await api('/api/virtual-numbers/orders', { ttl: 10000 })).orders || [];
    if (!alive()) return;
    $('#ol').innerHTML = rows.length ? `<div class="card"><ul class="list">${rows.map(o => `<li><a class="item" href="#/numbers/order/${o.id}"><div class="main"><div class="t">${esc(o.service_name)}${o.country ? ' · ' + esc(o.country) : ''}</div><div class="s">#${o.id} · ${esc(fdate(o.created_at))}</div></div><div class="end">${badge(o.order_status)}<div class="small" style="margin-top:4px;font-weight:650">${ngn(o.price_ngn)}</div></div></a></li>`).join('')}</ul></div>`
      : `<div class="card empty"><h3>No number orders yet</h3><p>Order a number and it will appear here.</p><a class="btn primary" href="#/numbers">Browse numbers</a></div>`;
  }
}
function lytaxStage(o) {
  const p = o.payment ? o.payment.status : 'Pending', s = String(o.status || '').toLowerCase();
  if (p === 'Rejected') return { done: 1, fail: 1 };
  if (/(cancel|refund|fail|reject)/.test(s)) return { done: 3, fail: 3 };
  if (/complete/.test(s)) return { done: 5, fail: -1 };
  return { done: { Pending: 1, Submitted: 2, Verified: 3 }[p] ?? 1, fail: -1 };
}
async function lytaxOrderView(id, alive) {
  mount(`<a href="#/orders" class="small">← My orders</a><div style="margin-top:10px">${skeleton(2)}</div>`);
  const o = (await api('/api/orders/' + id)).order;
  if (!alive()) return;
  const st = lytaxStage(o), p = o.payment;
  let payBlock = '';
  if (p && p.status === 'Pending') {
    let bank = null; try { const i = await api('/api/payment-info', { ttl: 300000 }); if (i.enabled) bank = i; } catch { /* shown as unavailable */ }
    if (!alive()) return;
    payBlock = lytaxPayCard(o.id, o.customer_total ?? p.amount, p, bank);
  }
  mount(`<a href="#/orders" class="small">← My orders</a>
  <div class="card enter stack" style="margin-top:10px">
    <div class="row between"><div><div class="tag">Order #${o.id}</div><h2>${esc(o.service)}</h2></div>${badge(o.status)}</div>
    ${stepper(['Order', 'Payment sent', 'Verified', 'Delivering', 'Done'], st.done, st.fail)}
    <dl class="kv"><dt>Platform</dt><dd>${esc(o.platform)}</dd><dt>Quantity</dt><dd>${num(o.quantity)}</dd><dt>Remaining</dt><dd>${o.remains == null ? '—' : num(o.remains)}</dd><dt>Total</dt><dd>${ngn(o.customer_total ?? (p && p.amount))}</dd><dt>Payment</dt><dd>${badge(payLabel(p && p.status), p && p.status === 'Verified' ? 'green' : p && p.status === 'Rejected' ? 'red' : 'blue')}</dd><dt>Placed</dt><dd>${esc(ftime(o.created_at))}</dd></dl>
    <a class="btn block" href="${esc(o.link)}" target="_blank" rel="noopener">Open your link</a>
    ${p && p.status === 'Rejected' ? '<div class="notice bad">We could not verify this payment. Please contact support before paying again.</div>' : ''}
    ${/uncertain/i.test(o.status) ? '<div class="notice warn">We are checking this order. Please do not pay again.</div>' : ''}
  </div><div style="margin-top:16px">${payBlock}</div>`);
}

/* ---------- virtual numbers: marketplace ---------- */
let vn = { scope: 'global', country: '', q: '', avail: true, countries: [], rows: [], note: '', pending: null };
const vnPath = () => `/api/virtual-numbers/catalog?scope=${vn.scope}${vn.country ? '&country=' + encodeURIComponent(vn.country) : ''}`;

async function numbersView(_q, alive) {
  mount(`<div class="page-h"><div><h1>Virtual numbers</h1><p>Receive verification codes for the apps you use.</p></div></div>
    <div class="seg full" style="max-width:300px;margin-bottom:14px"><button data-act="vscope" data-v="global" class="${vn.scope === 'global' ? 'on' : ''}">Global</button><button data-act="vscope" data-v="usa" class="${vn.scope === 'usa' ? 'on' : ''}">USA</button></div>
    <div class="search"><input id="vq" type="search" placeholder="Search app or country" aria-label="Search app or country" value="${esc(vn.q)}"><select id="vc" aria-label="Country" class="${vn.scope === 'usa' ? 'hidden' : ''}"><option value="">All countries</option></select></div>
    <div class="chips" style="margin-top:8px"><button class="chip ${vn.avail ? 'on' : ''}" data-act="vavail">In stock only</button></div>
    <div id="vgrid">${skeleton(4)}</div>`);
  await loadCatalog(alive);
}
async function loadCatalog(alive) {
  $('#vgrid').innerHTML = skeleton(4);
  let d;
  try { d = await api(vnPath(), { ttl: 30000, timeout: 20000 }); }
  catch (e) { if (alive && !alive()) return; $('#vgrid').innerHTML = `<div class="card empty"><h3>Numbers are unavailable right now</h3><p>${esc(e.message)}</p><button class="btn primary" data-act="vretry">Try again</button></div>`; return; }
  if (alive && !alive()) return;
  if (d.enabled === false) { vn.rows = []; $('#vgrid').className = ''; $('#vgrid').innerHTML = `<div class="card empty"><h3>Numbers not currently available</h3><p>${esc(d.message || 'Please check back soon.')}</p></div>`; return; }
  vn.rows = d.services || [];
  if ((d.countries || []).length && !vn.country) vn.countries = d.countries;
  vn.selectCountry = !!d.select_country;
  const sel = $('#vc');
  if (sel) { sel.innerHTML = '<option value="">All countries</option>' + vn.countries.map(c => `<option value="${esc(c.value)}" ${c.value === vn.country ? 'selected' : ''}>${esc(c.label)}</option>`).join(''); }
  drawNumbers();
}
function drawNumbers() {
  const q = vn.q.trim().toLowerCase();
  const rows = vn.rows.filter(s => (!vn.avail || s.available) && (!q || `${s.name} ${s.country}`.toLowerCase().includes(q)));
  const g = $('#vgrid'); if (!g) return;
  if (!rows.length) {
    g.innerHTML = `<div class="card empty"><h3>${vn.selectCountry && !vn.country && !vn.rows.length ? 'Choose a country' : 'No numbers found'}</h3><p>${vn.selectCountry && !vn.country && !vn.rows.length ? 'Pick a country above to see what is available.' : 'Try another search, or show out-of-stock items too.'}</p></div>`;
    return;
  }
  g.className = 'grid';
  g.innerHTML = rows.slice(0, 80).map((s, i) => `<article class="card svc-card enter" style="--i:${Math.min(i, 8)}">
    <div class="top"><div><div class="nm">${esc(s.name)}</div><div class="small muted">${esc(s.country || 'Global')}</div></div>${s.available ? badge('Available', 'green') : badge('Out of stock', 'red')}</div>
    <div class="small muted">${s.available ? 'Confirmed when you get your number' : '&nbsp;'}</div>
    <div class="bottom"><span class="price">${ngn(s.price_ngn)}</span><button class="btn primary sm" data-act="vorder" data-ref="${esc(s.ref)}" ${s.available ? '' : 'disabled'}>Order number</button></div></article>`).join('')
    + (rows.length > 80 ? `<p class="muted small" style="grid-column:1/-1;text-align:center">Showing 80 of ${rows.length}. Search to narrow the list.</p>` : '');
}
function confirmOrder(ref) {
  const s = vn.rows.find(r => String(r.ref) === String(ref)); if (!s) return;
  sheet(`<h3>Order this number?</h3><p class="muted">${esc(s.name)} · ${esc(s.country || 'Global')}</p>
    <div class="row between" style="margin-top:14px"><span class="muted">You will pay</span><span class="price">${ngn(s.price_ngn)}</span></div>
    <p class="muted small" style="margin-top:10px">You pay by bank transfer first. The number is only bought after we verify your payment and you tap Get Number.</p>
    <div id="fm" class="notice bad hidden" style="margin-top:10px" role="alert"></div>
    <div class="row"><button class="btn" data-act="closesheet">Cancel</button><button class="btn primary" data-act="vconfirm" data-ref="${esc(s.ref)}">Create order</button></div>`);
}
async function createNumberOrder(ref, btn) {
  if (!vn.pending || vn.pending.ref !== String(ref) || vn.pending.scope !== vn.scope || vn.pending.country !== vn.country) vn.pending = { ref: String(ref), scope: vn.scope, country: vn.country, id: uuid() };
  loading(btn, true, 'Creating');
  try {
    const r = await api('/api/virtual-numbers/orders', { method: 'POST', body: { service_ref: vn.pending.ref, scope: vn.scope, country: vn.country, request_id: vn.pending.id }, timeout: 20000 });
    vn.pending = null; bust('/api/virtual-numbers/orders');
    closeSheet(); go('/numbers/order/' + r.order.id);
  } catch (e) { formError(e.message); loading(btn, false); }
}

/* ---------- virtual numbers: order page ---------- */
let numCtx = null;
async function numberOrderView(id, alive) {
  mount(`<a href="#/orders?t=numbers" class="small">← My orders</a><div id="nb" style="margin-top:10px">${skeleton(2)}</div>`);
  const o = (await api('/api/virtual-numbers/orders/' + id, { timeout: 20000 })).order;
  if (!alive()) return;
  numCtx = { id, o, sig: '', skew: 0, busy: false };
  paintNumber(o);
  // Poll only the states that can change on their own, and only while this page is open and visible.
  every(async () => {
    const c = numCtx; if (!c || c.busy || c.id !== id) return;
    const st = c.o.order_status;
    try {
      if (st === 'Active') applyNumber((await api(`/api/virtual-numbers/orders/${id}/poll`, { method: 'POST', body: {}, timeout: 20000 })).order);
      else if (st === 'Payment Submitted' || st === 'Submitting' || st === 'Submission Uncertain') applyNumber((await api('/api/virtual-numbers/orders/' + id, { timeout: 15000 })).order);
    } catch { /* keep what we have; next tick retries */ }
  }, 5000);
  every(tickCountdown, 1000);
}
function applyNumber(o) {
  if (!numCtx || !o) return;
  numCtx.o = o; bust('/api/virtual-numbers/orders');
  const sig = JSON.stringify([o.order_status, o.activation_status, o.phone_number, o.expires_at, (o.messages || []).length, o.can_get_number, o.refund_status, o.next_step]);
  if (sig !== numCtx.sig) paintNumber(o);
}
function numStage(o) {
  const s = o.order_status, hasMsg = (o.messages || []).length > 0;
  if (s === 'Awaiting Payment') return { done: 1, fail: -1 };
  if (s === 'Payment Submitted') return { done: 2, fail: -1 };
  if (s === 'Payment Rejected') return { done: 1, fail: 1 };
  if (s === 'Ready') return { done: 3, fail: -1 };
  if (s === 'Submitting' || s === 'Submission Uncertain') return { done: 3, fail: -1 };
  if (s === 'Active') return { done: hasMsg ? 5 : 4, fail: -1 };
  if (s === 'Completed') return { done: 5, fail: -1 };
  return { done: o.phone_number ? 4 : 3, fail: o.phone_number ? 4 : 3 };   // cancelled / expired / failed
}
function msgList(o) {
  const m = o.messages || [];
  if (!m.length) return o.order_status === 'Active' ? `<div class="notice"><span class="pulse"></span>&nbsp; Waiting for your code. Use the number on the app now; it will show here as soon as it arrives.</div>` : '<p class="muted small">No messages were received.</p>';
  return `<div class="msgs">${m.map(x => `<div class="msg">${x.otp ? `<div class="row between"><span class="otp">${esc(x.otp)}</span><button class="btn sm" data-act="copy" data-v="${esc(x.otp)}">${ic('copy')} Copy</button></div>` : ''}<div class="small" style="margin-top:${x.otp ? 6 : 0}px;word-break:break-word">${esc(x.text)}</div><div class="tiny muted" style="margin-top:4px">${esc(ftime(x.received_at))}</div></div>`).join('')}</div>`;
}
const refundNote = r => r ? `<div class="notice ${r === 'Refunded' ? 'ok' : 'warn'}">${r === 'Refunded' ? 'Your refund has been recorded.' : 'Our team is reviewing whether a refund is due. Refunds are not automatic.'}</div>` : '';

function paintNumber(o) {
  if (!numCtx) return;
  numCtx.sig = JSON.stringify([o.order_status, o.activation_status, o.phone_number, o.expires_at, (o.messages || []).length, o.can_get_number, o.refund_status, o.next_step]);
  numCtx.skew = o.server_time ? Date.parse(o.server_time) - Date.now() : 0;
  const st = numStage(o), s = o.order_status, p = o.payment || {}, bank = o.payment_instructions;
  let body = '';
  if (s === 'Awaiting Payment') {
    body = `<div class="card stack enter"><div><h2>Pay by bank transfer</h2><p class="muted small">Transfer the exact amount, then send us the reference. Order #${o.id}.</p></div>
      <div class="notice"><div class="small">Amount to transfer</div><div class="price" style="font-size:26px">${ngn(p.amount_ngn ?? o.price_ngn)}</div></div>
      ${bank ? `<div>${copyRow('Bank', bank.bank_name)}${copyRow('Account name', bank.account_name)}${copyRow('Account number', bank.account_number, 1)}${copyRow('Payment code', p.payment_code, 1)}</div>` : '<div class="notice warn">Bank details are not available yet. Please try again shortly.</div>'}
      <p class="muted small">Put the payment code in your transfer narration if your bank app allows it.</p>
      ${o.can_submit_payment ? `<form data-form="num-pay" data-id="${o.id}" novalidate>
        <div class="field"><label>Sender account name</label><input name="sender_name" required maxlength="120"></div>
        <div class="field"><label>Transfer reference or session ID</label><input name="payment_reference" required minlength="3" maxlength="150"></div>
        <div class="field"><label>Note (optional)</label><input name="payment_note" maxlength="500"></div>
        <div id="fm" class="notice bad hidden" role="alert"></div>
        <button class="btn primary block big" type="submit" style="margin-top:10px">I have made the transfer</button></form>` : ''}
      ${o.can_cancel ? `<button class="link-btn" data-act="ncancel" style="color:var(--red)">Cancel this order</button>` : ''}</div>`;
  } else if (s === 'Payment Submitted') {
    body = `<div class="card stack enter"><div class="notice"><span class="pulse"></span>&nbsp; We're checking your transfer. This is done by a person, so it can take a little while. You can leave this page and come back.</div>
      <dl class="kv"><dt>Reference</dt><dd>${esc(p.payment_reference)}</dd><dt>Sender</dt><dd>${esc(p.sender_name)}</dd><dt>Amount</dt><dd>${ngn(p.amount_ngn ?? o.price_ngn)}</dd></dl></div>`;
  } else if (s === 'Payment Rejected') {
    body = `<div class="card stack enter"><div class="notice bad">${esc(o.next_step || 'Your payment could not be verified.')}</div><p class="muted small">Please contact support with your order number #${o.id} before paying again.</p><div class="row" id="sup"></div></div>`;
  } else if (s === 'Ready') {
    body = `<div class="card stack enter"><div class="notice ok">${esc(o.verified_message || "Your payment has been verified. Tap Get Number whenever you're ready.")}</div>
      <button class="btn primary block big" style="min-height:64px;font-size:19px" data-act="nactivate" ${o.can_get_number ? '' : 'disabled'}>GET NUMBER</button>
      <p class="muted small" style="text-align:center">Your number is bought when you tap. Any code time limit starts then, not before.</p></div>`;
  } else if (s === 'Submitting') {
    body = `<div class="card stack enter"><div class="notice"><span class="pulse"></span>&nbsp; Getting your number. Please keep this page open and do not tap again.</div></div>`;
  } else if (s === 'Submission Uncertain') {
    body = `<div class="card stack enter"><div class="notice warn">${esc(o.next_step)}</div><p class="muted small">You do not need to pay again. If this takes long, contact support with order #${o.id}.</p><div class="row" id="sup"></div></div>`;
  } else {
    const active = s === 'Active';
    body = `<div class="card stack enter">
      <div><div class="tag">Your number</div><div class="phone">${o.phone_number ? esc(o.phone_number) : '<span class="muted" style="font-size:18px">Assigning your number…</span>'}</div></div>
      ${o.phone_number ? `<button class="btn" data-act="copy" data-v="${esc(o.phone_number)}">${ic('copy')} Copy number</button>` : ''}
      <dl class="kv"><dt>Service</dt><dd>${esc(o.service_name)}</dd><dt>Country</dt><dd>${esc(o.country || '—')}</dd><dt>Status</dt><dd>${badge(o.activation_status || s)}</dd>${o.expires_at ? `<dt>${active ? 'Time left' : 'Expiry'}</dt><dd><span class="countdown" id="cd" data-exp="${esc(o.expires_at)}">${active ? '' : esc(ftime(o.expires_at))}</span></dd>` : ''}</dl></div>
      <div class="card stack enter"><div class="row between"><h2>Messages</h2>${active ? `<button class="btn sm" data-act="npoll">Refresh messages</button>` : ''}</div>${msgList(o)}</div>
      ${refundNote(o.refund_status)}
      ${!active ? `<div class="notice ${s === 'Completed' ? 'ok' : 'warn'}">${esc(o.next_step)}</div>` : ''}
      ${active && o.can_cancel ? `<div class="card"><button class="btn danger block" data-act="ncancel">Cancel activation</button><p class="muted small" style="margin-top:8px">Cancelling does not automatically refund you. Our team reviews every cancellation.</p></div>` : ''}`;
  }
  $('#nb').innerHTML = `<div class="card enter"><div class="row between"><div style="min-width:0"><div class="tag">Order #${o.id}</div><h2>${esc(o.service_name)}</h2><div class="small muted">${esc(o.country || '')} · ${ngn(o.price_ngn)}</div></div>${badge(s)}</div>
    <div style="margin-top:18px">${stepper(['Order', 'Payment', 'Verified', 'Number', 'Code'], st.done, st.fail)}</div></div><div style="margin-top:14px" class="stack">${body}</div>`;
  if ($('#sup')) getConfig().then(c => { const el = $('#sup'); if (el) el.innerHTML = supportLinks(c).join('') || '<span class="muted small">Contact support from the Account page.</span>'; });
  tickCountdown();
}
function tickCountdown() {
  const el = $('#cd'); if (!el || !numCtx || numCtx.o.order_status !== 'Active') return;
  const left = Date.parse(el.dataset.exp) - (Date.now() + numCtx.skew);
  if (left <= 0) { el.textContent = 'Expired'; return; }
  const m = Math.floor(left / 60000), s = Math.floor(left % 60000 / 1000);
  el.textContent = `${m}:${String(s).padStart(2, '0')}`;
}
async function numAction(kind, btn) {
  const c = numCtx; if (!c) return;
  const map = { activate: ['activate', 'Getting number', 40000], poll: ['poll', 'Refreshing', 20000], cancel: ['cancel', 'Cancelling', 25000] };
  const [path, label, timeout] = map[kind];
  c.busy = true; loading(btn, true, label);
  try {
    const r = await api(`/api/virtual-numbers/orders/${c.id}/${path}`, { method: 'POST', body: {}, timeout });
    applyNumber(r.order); paintNumber(r.order);
    if (kind !== 'poll' && r.message) toast(r.message, 'ok');
  } catch (e) {
    // The server returns the current order with most refusals, so the page always shows the true state.
    if (e.data && e.data.order) { applyNumber(e.data.order); paintNumber(e.data.order); }
    toast(e.message, 'bad'); loading(btn, false);
  } finally { c.busy = false; }
}
async function submitNumPay(form) {
  const btn = $('button[type=submit]', form), d = Object.fromEntries(new FormData(form));
  if (!d.sender_name.trim() || d.payment_reference.trim().length < 3) return formError('Enter the sender name and your transfer reference.');
  loading(btn, true, 'Sending');
  try {
    const r = await api(`/api/virtual-numbers/orders/${form.dataset.id}/payment`, { method: 'POST', body: d });
    toast(r.message || 'Payment details sent', 'ok'); applyNumber(r.order); paintNumber(r.order);
  } catch (e) { formError(e.message); loading(btn, false); }
}

/* ---------- payment info, account, announcements ---------- */
async function paymentView(_q, alive) {
  mount(`<div class="page-h"><div><h1>How to pay</h1><p>We accept bank transfer in naira.</p></div></div><div id="pb">${skeleton(1)}</div>`);
  const i = await api('/api/payment-info', { ttl: 300000 });
  if (!alive()) return;
  $('#pb').innerHTML = `<div class="card stack enter">${i.enabled ? `<div>${copyRow('Bank', i.bank_name)}${copyRow('Account name', i.account_name)}${copyRow('Account number', i.account_number, 1)}</div>` : `<div class="notice warn">${esc(i.message || 'Bank details are not available yet.')}</div>`}
    <ol class="muted small" style="padding-left:18px;margin:0;line-height:1.8"><li>Place your order. You will see the exact amount and a payment code.</li><li>Transfer exactly that amount. Add the code to the narration if you can.</li><li>Submit your transfer reference and sender name on the order page.</li><li>We check the transfer by hand, then your order goes ahead.</li></ol></div>`;
}
async function accountView(_q, alive) {
  mount(`<div class="page-h"><div><h1>Account</h1></div></div>
  <div class="card enter stack"><dl class="kv"><dt>Username</dt><dd>${esc(me.username)}</dd><dt>Email</dt><dd>${esc(me.email)}</dd><dt>Member since</dt><dd>${esc(fdate(me.created_at))}</dd></dl></div>
  <div class="card enter stack" style="margin-top:16px;--i:1"><h2>Support</h2><p class="muted small">Include your order number so we can help faster.</p><div class="row" id="sup">${'<div class="sk line w40"></div>'}</div></div>
  <div class="two" style="margin-top:16px"><a class="card tile" href="#/payment"><span class="ic">${ic('card')}</span><div style="flex:1"><h3>How to pay</h3></div>${ic('chev')}</a><a class="card tile" href="#/announcements"><span class="ic">${ic('bell')}</span><div style="flex:1"><h3>Announcements</h3></div>${ic('chev')}</a></div>
  <button class="btn block" style="margin-top:16px" data-act="logout">${ic('out')} Log out</button>`);
  const c = await getConfig(); if (!alive()) return;
  const l = supportLinks(c); $('#sup').innerHTML = l.join('') || '<span class="muted small">Support contact details are being set up.</span>';
}
async function announcementsView(_q, alive) {
  mount(`<div class="page-h"><div><h1>Announcements</h1></div></div><div id="an">${skeleton(2)}</div>`);
  const list = await loadAnnouncements(); if (!alive()) return;
  $('#an').innerHTML = list.length ? list.map((a, i) => `<article class="card enter" style="--i:${i};margin-bottom:12px"><div class="tag">${esc(fdate(a.created_at))}</div><h3>${esc(a.title)}</h3><p class="muted" style="white-space:pre-wrap;margin-top:6px">${esc(a.body)}</p></article>`).join('')
    : '<div class="card empty"><p>No announcements right now.</p></div>';
}
function notFoundView() { mount(`<div class="card empty"><h3>Page not found</h3><a class="btn primary" href="#/">Go home</a></div>`); }

/* ---------- events (delegated; handlers never receive unescaped data) ---------- */
document.addEventListener('click', e => {
  const t = e.target.closest('[data-act]'); if (!t) return;
  const a = t.dataset.act, v = t.dataset.v;
  if (a === 'scrim') { if (e.target === t) closeSheet(); return; }
  if (a === 'closesheet') return closeSheet();
  if (a === 'copy') return copy(v);
  if (a === 'retry') return retryFn ? retryFn() : route();
  if (a === 'logout') return logout();
  if (a === 'otab') { ordersTab = v; return go('/orders?t=' + v); }
  if (a === 'svplat') { sv.platform = v; sv.limit = 60; $$('#svChips .chip').forEach(c => c.classList.toggle('on', c.dataset.v === v)); return svDraw(); }
  if (a === 'svmore') { sv.limit += 60; return svDraw(); }
  if (a === 'vscope') { vn.scope = v; vn.country = ''; vn.countries = []; $$('[data-act=vscope]').forEach(b => b.classList.toggle('on', b.dataset.v === v)); $('#vc').classList.toggle('hidden', v === 'usa'); return loadCatalog(() => true); }
  if (a === 'vavail') { vn.avail = !vn.avail; t.classList.toggle('on', vn.avail); return drawNumbers(); }
  if (a === 'vretry') return loadCatalog(() => true);
  if (a === 'vorder') return confirmOrder(t.dataset.ref);
  if (a === 'vconfirm') return createNumberOrder(t.dataset.ref, t);
  if (a === 'nactivate') return numAction('activate', t);
  if (a === 'npoll') return numAction('poll', t);
  if (a === 'ncancel') {
    const active = numCtx && numCtx.o.order_status === 'Active';
    return sheet(`<h3>${active ? 'Cancel this activation?' : 'Cancel this order?'}</h3><p class="muted">${active ? 'Cancelling does not automatically refund you. Our team will review it.' : 'You have not paid yet, so nothing is charged.'}</p><div class="row"><button class="btn" data-act="closesheet">Keep it</button><button class="btn danger" data-act="ncancel-yes">Yes, cancel</button></div>`);
  }
  if (a === 'ncancel-yes') { closeSheet(); return numAction('cancel', t); }
});
document.addEventListener('input', e => {
  if (e.target.id === 'svq') { sv.q = e.target.value; sv.limit = 60; svDraw(); }
  if (e.target.id === 'vq') { vn.q = e.target.value; drawNumbers(); }
});
document.addEventListener('change', e => {
  if (e.target.id === 'svcat') { sv.cat = e.target.value; svDraw(); }
  if (e.target.id === 'vc') { vn.country = e.target.value; loadCatalog(() => true); }
});
document.addEventListener('submit', e => {
  const f = e.target.closest('[data-form]'); if (!f) return;
  e.preventDefault();
  const k = f.dataset.form;
  if (k === 'login' || k === 'register') submitAuth(k, f);
  else if (k === 'lytax-order') submitLytaxOrder(f);
  else if (k === 'lytax-pay') submitLytaxPay(f);
  else if (k === 'num-pay') submitNumPay(f);
});
document.addEventListener('keydown', e => { if (e.key === 'Escape') closeSheet(); });
window.addEventListener('hashchange', route);

/* ---------- boot ---------- */
(function boot() {
  const logo = $('#logo');
  const fb = () => { logo.classList.add('hidden'); $('.brand .fallback').classList.remove('hidden'); };
  logo.addEventListener('error', fb);
  if (logo.complete && logo.naturalWidth === 0) fb();
  // A stored user lets us paint the dashboard instantly; /api/me then confirms the session once.
  let cached = null; try { cached = JSON.parse(store.get('zb_u') || 'null'); } catch { /* ignore */ }
  if (cached && cached.username) {
    me = cached; route();
    api('/api/me', { noAuthRedirect: true }).then(u => { me = u; store.set('zb_u', JSON.stringify(u)); }).catch(e => { if (e.status === 401) sessionLost(); });
  } else route();
})();
})();
