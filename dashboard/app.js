// CoolHerd dashboard. Reads the board's lines over MQTT-over-WebSocket and draws them.
// Every received value reaches the page through textContent; the chart is drawn on a canvas.
import { parseLine, telView, statView, banner, text, isStale, dayToDate } from './proto.js';

const $ = (id) => document.getElementById(id);
const params = new URLSearchParams(location.search);
const CONTROLS = params.get('controls') === '1';
const CTL_NAME = { C: 'CoolHerd', T: 'Timer', H: 'Thermostat', I: 'THI only' };
const KEEP_TEL = 360;
const KEEP_EVT = 50;

const state = {
  strings: null, lang: 'en', client: null, user: null,
  fw: null, src: null, lwt: null,
  tel: [], last: null, stat: null, events: [],
  seen: { 'p-air': 0, 'p-dec': 0, 'p-alerts': 0, 'p-chart': 0, 'p-foot': 0 },
  srcOf: {},
};

function tr(key, vars) {
  return state.strings ? text(state.strings, state.lang, key, vars) : { text: key, draft: false };
}

function setText(id, value) { $(id).textContent = value; }

function mark(panel, src) {
  state.seen[panel] = Date.now();
  state.srcOf[panel] = src;
  const tag = $(panel).querySelector('[data-src]');
  tag.textContent = src || '';
  tag.className = 'src ' + (src === 'S' || src === 'R' ? src : '');
}

function timeLabel(t) {
  if (t < 1000000000) return '+' + t + ' s';           // unsynced: seconds since boot
  const d = new Date(t * 1000);
  return d.toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' });
}

// ------------------------------------------------------------------ drawing

function drawBanner() {
  const b = $('banner');
  if (!state.client) { b.textContent = 'NOT CONNECTED'; b.className = 'banner'; return; }
  const s = banner(state.fw, state.src);
  b.textContent = s;
  b.className = 'banner' + (s.startsWith('UNKNOWN') ? ' unknown' : '');
}

function drawPresence() {
  const stale = !state.last || isStale(state.seen['p-air'], Date.now());
  const online = state.client && state.lwt !== 'offline' && !stale;
  const p = $('presence');
  p.textContent = tr(online ? 'ui.online' : 'ui.offline').text;
  p.className = 'presence ' + (online ? 'online' : 'offline');
}

function drawTel() {
  const v = state.last;
  if (!v) return;
  setText('air-t', v.tC.toFixed(1));
  setText('air-rh', v.rh.toFixed(0));
  setText('air-thi', v.thi.toFixed(1));
  setText('air-tw', v.twC.toFixed(1));
  setText('dec-zone-l', tr('ui.zone').text);
  setText('dec-zone', String(v.zone));
  setText('dec-fan', tr(v.fan ? 'ui.fan_on' : 'ui.fan_off').text);
  setText('dec-fog', v.fog ? 'ON' : 'OFF');
  const why = tr('why.' + v.why);
  setText('dec-why', why.text);
  setText('dec-why-draft', why.draft ? '(' + tr('ui.draft').text + ')' : '');
  const delta = state.stat ? state.stat.delta : null;
  setText('dec-gain', v.gain.toFixed(1) + (delta !== null ? '  (Δ ' + delta.toFixed(1) + ')' : ''));
  setText('f-eps', v.eps.toFixed(2));
  setText('f-mu', v.mu.toFixed(2));
}

function drawStat() {
  const s = state.stat;
  if (!s) return;
  setText('f-ctl', CTL_NAME[s.ctl] || s.ctl);
  setText('f-thr', s.thr.join('/'));
  setText('f-delta', s.delta.toFixed(1));
}

function drawAlerts() {
  const list = $('alerts');
  list.replaceChildren();
  for (const e of state.events.slice().reverse()) {
    const li = document.createElement('li');
    const time = document.createElement('span');
    time.className = 'time';
    time.textContent = timeLabel(e.t);
    const msg = tr('evt.' + e.code, e.day !== undefined ? { date: dayToDate(e.day) } : undefined);
    const body = document.createElement('span');
    body.textContent = msg.text;
    li.append(time, body);
    if (msg.draft) {
      const d = document.createElement('span');
      d.className = 'draft';
      d.textContent = ' (' + tr('ui.draft').text + ')';
      li.append(d);
    }
    list.append(li);
  }
}

function drawChart() {
  const c = $('chart');
  const g = c.getContext('2d');
  const W = c.width, H = c.height, barH = 36, top = 8, plotH = H - barH - top - 18;
  g.clearRect(0, 0, W, H);
  const pts = state.tel;
  const lo = 60, hi = 100;
  const y = (thi) => top + plotH * (1 - (Math.min(hi, Math.max(lo, thi)) - lo) / (hi - lo));
  g.font = '11px system-ui, sans-serif';
  g.fillStyle = '#6b716d';
  g.strokeStyle = '#e4e1d8';
  g.lineWidth = 1;
  for (const v of [70, 80, 90]) {
    g.beginPath(); g.moveTo(30, y(v)); g.lineTo(W, y(v)); g.stroke();
    g.fillText(String(v), 2, y(v) + 4);
  }
  if (state.stat) {
    g.strokeStyle = '#d9a3a0'; g.setLineDash([4, 4]);
    for (const v of state.stat.thr) { g.beginPath(); g.moveTo(30, y(v)); g.lineTo(W, y(v)); g.stroke(); }
    g.setLineDash([]);
  }
  if (pts.length < 1) return;
  const x = (i) => 30 + (W - 34) * (pts.length === 1 ? 1 : i / (KEEP_TEL - 1));
  const line = (key, color) => {
    g.strokeStyle = color; g.lineWidth = 2; g.beginPath();
    pts.forEach((p, i) => (i ? g.lineTo(x(i), y(p[key])) : g.moveTo(x(i), y(p[key]))));
    g.stroke();
  };
  line('fc', '#c47f17'); line('thp', '#2b6cb0'); line('thi', '#1d2320');
  const by = H - barH;
  const w = Math.max(1, (W - 34) / KEEP_TEL);
  pts.forEach((p, i) => {
    if (p.fan) { g.fillStyle = '#9bb5a6'; g.fillRect(x(i), by, w, 14); }
    if (p.fog) { g.fillStyle = '#8fb3e0'; g.fillRect(x(i), by + 18, w, 14); }
  });
  g.fillStyle = '#6b716d'; g.fillText('fan', 2, by + 11); g.fillText('fog', 2, by + 29);
}

function drawStale() {
  const now = Date.now();
  for (const id of Object.keys(state.seen)) {
    $(id).classList.toggle('stale', !state.seen[id] || isStale(state.seen[id], now));
  }
}

function drawAll() {
  drawBanner(); drawPresence(); drawTel(); drawStat(); drawAlerts(); drawChart(); drawStale();
}

// ---------------------------------------------------------------- messages

function onMessage(topic, payload) {
  const name = topic.slice((state.user + '/ch/').length);
  const line = new TextDecoder().decode(payload);
  if (name === 'lwt') {
    state.lwt = line === 'offline' ? 'offline' : (line === 'online' ? 'online' : state.lwt);
    drawPresence();
    return;
  }
  const kv = parseLine(line);
  if (!kv) return;
  if (name === 'tel') {
    const v = telView(kv);
    if (!v) return;
    state.last = v;
    state.src = v.src;
    state.tel.push(v);
    if (state.tel.length > KEEP_TEL) state.tel.shift();
    mark('p-air', v.src); mark('p-dec', v.src); mark('p-chart', v.src);
    drawTel(); drawChart(); drawBanner(); drawPresence();
  } else if (name === 'stat') {
    const s = statView(kv);
    if (!s) return;
    state.stat = s;
    state.fw = s.fw;
    state.src = s.src;
    mark('p-foot', s.src);
    drawStat(); drawTel(); drawBanner(); drawChart();
  } else if (name === 'evt') {
    if (typeof kv.code !== 'string' || !/^[0-9]+$/.test(kv.t || '')) return;
    const e = { t: Number(kv.t), code: kv.code, src: kv.src };
    if (/^[0-9]+$/.test(kv.day || '')) e.day = Number(kv.day);
    state.events.push(e);
    if (state.events.length > KEEP_EVT) state.events.shift();
    mark('p-alerts', kv.src);
    drawAlerts();
  }
  drawStale();
}

// -------------------------------------------------------------- connection

function saved(key, fallback) { return sessionStorage.getItem('coolherd.' + key) || fallback; }

function connect(host, port, user, pass) {
  if (state.client) state.client.end(true);
  for (const [k, v] of [['host', host], ['port', port], ['user', user], ['pass', pass]]) sessionStorage.setItem('coolherd.' + k, v);
  state.user = user;
  state.fw = null; state.src = null; state.lwt = null; state.stat = null; state.last = null;
  state.tel = []; state.events = [];
  for (const k of Object.keys(state.seen)) state.seen[k] = 0;
  setText('c-status', 'connecting…');
  const client = mqtt.connect('ws://' + host + ':' + port, {
    username: user, password: pass, reconnectPeriod: 3000, connectTimeout: 5000,
    clientId: 'dash-' + Math.random().toString(16).slice(2, 10),
  });
  state.client = client;
  client.on('connect', () => {
    setText('c-status', 'connected to ' + host + ':' + port);
    client.subscribe(['tel', 'evt', 'stat', 'lwt'].map((n) => user + '/ch/' + n));
    drawAll();
  });
  client.on('reconnect', () => setText('c-status', 'reconnecting…'));
  client.on('close', () => { setText('c-status', 'disconnected'); drawPresence(); });
  client.on('error', (err) => setText('c-status', 'error: ' + (err && err.message ? err.message : 'connection failed')));
  client.on('message', onMessage);
  drawAll();
}

function setLang(lang) {
  state.lang = lang;
  document.documentElement.lang = lang;
  for (const b of document.querySelectorAll('[data-lang]')) b.classList.toggle('on', b.dataset.lang === lang);
  drawAll();
}

async function main() {
  try {
    const r = await fetch('strings.json');
    state.strings = await r.json();
  } catch (e) {
    setText('c-status', 'strings.json could not be loaded');
  }
  $('c-host').value = saved('host', location.hostname || '127.0.0.1');
  $('c-port').value = saved('port', '9001');
  $('c-user').value = saved('user', '');
  $('c-pass').value = saved('pass', '');
  $('connect').addEventListener('submit', (ev) => {
    ev.preventDefault();
    connect($('c-host').value.trim(), $('c-port').value.trim(), $('c-user').value.trim(), $('c-pass').value);
  });
  for (const b of document.querySelectorAll('[data-lang]')) b.addEventListener('click', () => setLang(b.dataset.lang));
  if (CONTROLS) {
    $('controls').hidden = false;
    for (const b of document.querySelectorAll('[data-cmd]')) {
      b.addEventListener('click', () => {
        if (state.client && state.user) state.client.publish(state.user + '/ch/in', b.dataset.cmd);
      });
    }
  } else {
    $('controls').remove();
  }
  setInterval(() => { drawStale(); drawPresence(); }, 1000);
  drawAll();
  if (sessionStorage.getItem('coolherd.user') && sessionStorage.getItem('coolherd.pass')) {
    connect($('c-host').value, $('c-port').value, $('c-user').value, $('c-pass').value);
  }
}

main();
