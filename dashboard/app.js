// CoolHerd dashboard. Reads the board's lines (and the twin's ctx line) over MQTT-over-WebSocket and draws them.
// Every received value reaches the page through textContent; the chart is drawn on a canvas.
import {
  parseLine, telView, statView, banner, text, isStale, dayToDate,
  ctxView, ctxVisible, fogLimit, cityName, modeTag, hasReading, holdOn,
} from './proto.js';

const $ = (id) => document.getElementById(id);
const params = new URLSearchParams(location.search);
const CONTROLS = params.get('controls') === '1';
const CTL_NAME = { C: 'CoolHerd', T: 'Timer', H: 'Thermostat', I: 'THI only' };
const TOPICS = ['tel', 'evt', 'stat', 'lwt', 'ctx'];
const KEEP_TEL = 360;
const ACT_HOLD_MS = 1500;               // fan/fog animation stays on this long after the last ON sample
const KEEP_EVT = 50;
const THI_LO = 60, THI_HI = 100;
const BAD_EVENTS = new Set(['FOG_BLOCKED', 'HEAT_SEVERE', 'SENSOR_FAULT', 'FAILSAFE_ON']);
const LOCALE = { en: 'en-IN', ta: 'ta-IN', hi: 'hi-IN' };
// host/twin/weather.py reads the CSV's local farm time (Asia/Kolkata) and turns it into true Unix seconds,
// so t is UTC-based and has to be shown back in the farm's zone, whatever zone the viewing PC is in.
const FARM_TZ = 'Asia/Kolkata';

const state = {
  strings: null, lang: 'en', client: null, user: null, where: '', conn: { raw: '' },
  fw: null, src: null, lwt: null,
  tel: [], last: null, stat: null, events: [],
  ctx: null, ctxSeen: 0, fanOnMs: 0, fogOnMs: 0,
  seen: { 'p-heat': 0, 'p-dec': 0, 'p-alerts': 0, 'p-chart': 0, 'p-foot': 0 },
  quiet: true, drawPending: false, colours: null,
};

function tr(key, vars) {
  return state.strings ? text(state.strings, state.lang, key, vars) : { text: key, draft: false };
}

// Sets a text; a changed value gets the short highlight unless the change comes from a language switch.
function put(id, value, flash) {
  const el = $(id);
  const s = String(value);
  if (el.textContent === s) return;
  const first = el.textContent === '' || el.textContent === '–';
  el.textContent = s;
  if (flash && !first && !state.quiet) {
    el.classList.remove('chg');
    void el.offsetWidth;
    el.classList.add('chg');
  }
}

function draftMark(id, isDraft) { $(id).textContent = isDraft ? '(' + tr('ui.draft').text + ')' : ''; }

function mark(panel, src) {
  state.seen[panel] = Date.now();
  const tag = $(panel).querySelector('[data-src]');
  tag.textContent = src === 'S' || src === 'R' ? src : '';
}

// The twin's context, only while it is fresh and the newest telemetry is simulated.
function freshCtx() {
  return ctxVisible(state.ctxSeen, Date.now(), state.last ? state.last.src : null) ? state.ctx : null;
}

function fmtDate(t) {
  try {
    return new Date(t * 1000).toLocaleDateString(LOCALE[state.lang], { timeZone: FARM_TZ, day: 'numeric', month: 'short', year: 'numeric' });
  } catch (e) { return new Date(t * 1000).toISOString().slice(0, 10); }
}

function fmtTime(t) {
  try {
    return new Date(t * 1000).toLocaleTimeString(LOCALE[state.lang], { timeZone: FARM_TZ, hour: '2-digit', minute: '2-digit', hourCycle: 'h23' });
  } catch (e) { return new Date(t * 1000).toISOString().slice(11, 16); }
}

function timeLabel(t) {
  if (t < 1000000000) return '+' + t + ' s';           // unsynced: seconds since boot
  return fmtTime(t);
}

const pct = (v) => (Math.min(THI_HI, Math.max(THI_LO, v)) - THI_LO) / (THI_HI - THI_LO) * 100;

// ------------------------------------------------------------------ drawing

function drawHeader() {
  const b = $('banner');
  if (!state.client) { b.textContent = 'NOT CONNECTED'; b.className = 'banner'; }
  else {
    const s = banner(state.fw, state.src);
    b.textContent = s;
    b.className = 'banner' + (s.startsWith('UNKNOWN') ? ' unknown' : '');
  }
  const tag = $('mode-tag');
  const mode = state.client ? modeTag(state.fw, state.src) : null;
  tag.hidden = !mode;
  const t = mode ? tr(mode === 'sim' ? 'ui.tag_sim' : 'ui.tag_real') : { text: '', draft: false };
  tag.textContent = t.text;
  draftMark('mode-tag-draft', t.draft);
}

function drawPresence() {
  const stale = !state.last || isStale(state.seen['p-heat'], Date.now());
  const online = state.client && state.lwt !== 'offline' && !stale;
  $('presence-t').textContent = tr(online ? 'ui.online' : 'ui.offline').text;
  $('presence').className = 'presence ' + (online ? 'online' : 'offline');
}

function drawLabels() {
  put('h-heat', tr('ui.heat_index').text);
  put('h-dec', tr('ui.fog_decision').text);
  put('h-water', tr('ui.water').text);
  put('h-alerts', tr('ui.alerts').text);
  put('f-ctl-l', tr('ui.controller').text);
  put('dec-after', tr('ui.after_fog').text);
  put('dec-drop-l', tr('ui.drop').text);
  put('air-rh-l', tr('ui.rh').text);
  put('air-tw-l', tr('ui.wet_bulb').text);
  put('h-chart', tr('ui.chart_title').text);
  put('lg-now', tr('ui.legend_thi').text);
  put('lg-thp', tr('ui.legend_after_fog').text);
  put('lg-fc', tr('ui.legend_forecast').text);
  put('lg-fan', tr('ui.legend_fans').text);
  put('lg-fog', tr('ui.legend_fog').text);
  put('f-thr-l', tr('ui.thresholds').text);
  put('conn-change', tr('ui.change').text);
}

// The connection line keeps the event's key, so a language switch redraws it; raw texts stay as they are.
function drawConn() {
  const c = state.conn;
  const msg = c.key ? tr(c.key, c.vars).text : c.raw;
  $('c-status').textContent = msg;
  $('conn-text').textContent = msg;
}

// The line always keeps its height: twin context in SIM, a plain note with the real sensor, otherwise blank.
function drawCtx(fc) {
  const real = !fc && state.last !== null && state.last.src === 'R';
  $('ctx-line').classList.toggle('blank', !fc && !real);
  $('ctx-sim').hidden = real;
  $('ctx-twin').hidden = real;
  $('ctx-real-w').hidden = !real;
  if (real) {
    const note = tr('ui.ctx_real');
    put('ctx-real', note.text);
    draftMark('ctx-real-draft', note.draft);
  }
  if (!fc) return;
  const city = cityName(state.strings, state.lang, fc.city);
  const speed = fc.x === 0 ? tr('ui.fastest') : (fc.x === 1 ? tr('ui.realtime') : tr('ui.accelerated', { x: fc.x }));
  put('ctx-city', city.text);
  put('ctx-date', fmtDate(fc.t));
  put('ctx-time', fmtTime(fc.t));
  put('ctx-speed', speed.text);
  draftMark('ctx-draft', city.draft || speed.draft);
}

function drawWater(fc) {
  $('water-v').hidden = !fc;
  $('water-none').hidden = !!fc;
  if (fc) {
    const line = tr('ui.water_line', { sprayed: fc.wl.toFixed(1), wasted: fc.ww.toFixed(1) });
    put('water-v', line.text);
    draftMark('water-draft', line.draft);
  } else {
    const none = tr('ui.no_sim_water');
    put('water-none', none.text);
    draftMark('water-draft', none.draft);
  }
}

function drawScale(thi) {
  const s = state.stat;
  const segs = $('scale').querySelectorAll('.seg');
  const ticks = $('scale').querySelectorAll('.tick.thr');
  const bounds = s ? [THI_LO, ...s.thr, THI_HI] : null;
  segs.forEach((seg, i) => {
    seg.hidden = !bounds;
    if (!bounds) return;
    const a = pct(bounds[i]), b = pct(Math.max(bounds[i], bounds[i + 1]));
    seg.style.left = a + '%';
    seg.style.width = (b - a) + '%';
  });
  ticks.forEach((tick, i) => {
    tick.hidden = !s;
    if (!s) return;
    tick.textContent = String(s.thr[i]);
    tick.style.left = pct(s.thr[i]) + '%';
  });
  const m = $('scale-mark');
  m.hidden = thi === null;
  if (thi !== null) m.style.left = pct(thi) + '%';
}

function drawHeat(v, numFlash) {
  if (!v) { drawScale(null); return; }
  const z = $('zone-label');
  if (!hasReading(v)) {
    for (const id of ['thi', 'air-t', 'air-rh', 'air-tw']) put(id, '–');
    z.textContent = tr('evt.SENSOR_FAULT').text;
    z.className = 'zone-label fault';
    drawScale(null);
    return;
  }
  put('thi', v.thi.toFixed(1), numFlash);
  z.textContent = tr('ui.zone').text + ' ' + v.zone;
  z.className = 'zone-label' + (v.zone >= 0 && v.zone <= 3 ? ' z' + v.zone : '');
  drawScale(v.thi);
  put('air-t', v.tC.toFixed(1), numFlash);
  put('air-rh', v.rh.toFixed(0), numFlash);
  put('air-tw', v.twC.toFixed(1), numFlash);
}

function drawDecision(v, fc, numFlash) {
  if (!v) {                                // after a (re)connect: no old state or motion may linger on the panel
    for (const id of ['dec-fan', 'dec-fog']) $(id).classList.remove('spin', 'mist', 'on');
    put('dec-fan-t', '–'); put('dec-fog-t', '–');
    return;
  }
  const lim = hasReading(v) ? fogLimit(v.zone, v.ctl, state.stat?.delta ?? null, fc?.dm ?? null) : { kind: 'fault' };
  const gated = lim.kind === 'need' || lim.kind === 'unknown';
  $('dec-pred').hidden = !gated;
  $('dec-gate').hidden = gated;
  if (gated) {
    put('dec-now', v.thi.toFixed(1), numFlash);
    put('dec-thp', v.thp.toFixed(1), numFlash);
    put('dec-gain', v.gain.toFixed(1), numFlash);
    $('dec-needs-wrap').hidden = lim.kind !== 'need';
    $('dec-gain').classList.toggle('short', lim.kind === 'need' && v.gain < lim.need);
    if (lim.kind === 'need') {
      put('dec-needs', tr('ui.needs', { need: lim.need.toFixed(1) }).text);
      put('dec-which', '(' + (lim.which === 'delta' ? 'Δ' : 'Δmax') + ' · ' + tr('ui.zone').text + ' ' + v.zone + ')');
    }
  } else {
    const gate = tr({ below: 'ui.below_fog_zone', nogate: 'ui.no_gate', fault: 'evt.SENSOR_FAULT' }[lim.kind]);
    put('dec-gate-t', gate.text, true);
    draftMark('dec-gate-draft', gate.draft);
  }
  const why = tr('why.' + v.why);
  put('dec-why', why.text, true);
  draftMark('dec-why-draft', why.draft);
  put('dec-fan-t', tr(v.fan ? 'ui.fan_on' : 'ui.fan_off').text, true);
  put('dec-fog-t', tr(v.fog ? 'ui.fog_on' : 'ui.fog_off').text, true);
  $('dec-fan').classList.toggle('on', v.fan);
  $('dec-fog').classList.toggle('on', v.fog);
  const now = Date.now();                  // the words show the true state; only the motion is held
  // no motion on a stale panel or once the board's last will says offline: it would look like live equipment
  const live = !isStale(state.seen['p-dec'], now) && state.lwt !== 'offline';
  $('dec-fan').classList.toggle('spin', live && holdOn(v.fan, state.fanOnMs, now, ACT_HOLD_MS));
  $('dec-fog').classList.toggle('mist', live && holdOn(v.fog, state.fogOnMs, now, ACT_HOLD_MS));
}

function drawFoot(v) {
  const s = state.stat;
  if (s) {
    put('f-ctl', CTL_NAME[s.ctl] || s.ctl, true);
    put('f-thr', s.thr.join('/'), true);
    put('f-delta', s.delta.toFixed(1), true);
  }
  if (v) {
    put('f-eps', v.eps.toFixed(2));
    put('f-mu', v.mu.toFixed(2));
  }
}

function drawAlerts() {
  const list = $('alerts');
  list.replaceChildren();
  for (const e of state.events.slice().reverse()) {
    const li = document.createElement('li');
    if (BAD_EVENTS.has(e.code)) li.className = 'bad';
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
      d.textContent = '(' + tr('ui.draft').text + ')';
      li.append(d);
    }
    list.append(li);
  }
}

function readColours() {
  const css = getComputedStyle(document.documentElement);
  const c = {};
  for (const k of ['paper', 'ink', 'muted', 'rule', 'z0', 'z1', 'z2', 'z3', 'fog', 'fan']) c[k] = css.getPropertyValue('--' + k).trim();
  return c;
}

function drawChart() {
  const c = $('chart');
  const dpr = window.devicePixelRatio || 1;
  const W = c.clientWidth, H = c.clientHeight;
  if (!W || !H) return;
  const bw = Math.round(W * dpr), bh = Math.round(H * dpr);
  if (c.width !== bw || c.height !== bh) { c.width = bw; c.height = bh; }
  const g = c.getContext('2d');
  g.setTransform(dpr, 0, 0, dpr, 0, 0);
  g.clearRect(0, 0, W, H);
  const col = state.colours || (state.colours = readColours());
  g.font = '11px system-ui, "Noto Sans Tamil", "Noto Sans Devanagari", sans-serif';
  g.textBaseline = 'middle';
  const fanL = tr('ui.legend_fans').text, fogL = tr('ui.legend_fog').text;
  // the strip labels sit left of the plot; translated labels are wider than 'fans', so the plot moves right for them
  const left = Math.max(30, Math.ceil(Math.max(g.measureText(fanL).width, g.measureText(fogL).width)) + 8);
  const top = 6, stripH = 10, plotBottom = H - 2 * stripH - 14;
  const plotH = plotBottom - top, plotW = W - left - 2;
  const y = (thi) => top + plotH * (1 - pct(thi) / 100);

  const s = state.stat;
  if (s) {
    const b = [THI_LO, ...s.thr, THI_HI];
    g.globalAlpha = 0.13;
    for (let i = 0; i < 4; i++) {
      if (b[i + 1] <= b[i]) continue;
      g.fillStyle = col['z' + i];
      g.fillRect(left, y(b[i + 1]), plotW, y(b[i]) - y(b[i + 1]));
    }
    g.globalAlpha = 1;
  }
  g.strokeStyle = col.rule; g.lineWidth = 1; g.fillStyle = col.muted;
  for (const v of (s ? s.thr : [70, 80, 90])) {
    const yy = Math.round(y(v)) + 0.5;
    g.beginPath(); g.moveTo(left, yy); g.lineTo(left + plotW, yy); g.stroke();
    g.fillText(String(v), 2, yy);
  }
  g.beginPath(); g.moveTo(left, plotBottom + 0.5); g.lineTo(left + plotW, plotBottom + 0.5); g.stroke();
  const sy1 = plotBottom + 6, sy2 = sy1 + stripH + 4;
  g.fillText(fanL, 2, sy1 + stripH / 2); g.fillText(fogL, 2, sy2 + stripH / 2);

  const pts = state.tel;
  if (pts.length < 1) return;
  const x = (i) => left + plotW * (pts.length === 1 ? 1 : i / (KEEP_TEL - 1));
  const line = (key, colour, width, dash) => {
    g.strokeStyle = colour; g.lineWidth = width; g.setLineDash(dash); g.lineJoin = 'round';
    g.beginPath();
    let pen = false;                     // a faulted sample breaks the line instead of dropping it to 0
    pts.forEach((p, i) => {
      if (!hasReading(p)) { pen = false; return; }
      if (pen) g.lineTo(x(i), y(p[key])); else g.moveTo(x(i), y(p[key]));
      pen = true;
    });
    g.stroke();
  };
  line('fc', col.z2, 1.5, [5, 4]);
  line('thp', col.fog, 1.75, []);
  line('thi', col.ink, 2.25, []);
  g.setLineDash([]);
  const w = Math.max(1, plotW / KEEP_TEL) + 0.5;
  g.globalAlpha = 0.7;
  pts.forEach((p, i) => {
    if (p.fan) { g.fillStyle = col.fan; g.fillRect(x(i), sy1, w, stripH); }
    if (p.fog) { g.fillStyle = col.fog; g.fillRect(x(i), sy2, w, stripH); }
  });
  g.globalAlpha = 1;
}

function drawStale() {
  const now = Date.now();
  for (const id of Object.keys(state.seen)) {
    $(id).classList.toggle('stale', !state.seen[id] || isStale(state.seen[id], now));
  }
}

function drawAll() {
  state.drawPending = false;
  const v = state.last;
  const fc = freshCtx();
  const numFlash = !fc || fc.x === 1;        // accelerated runs change every number every frame
  drawHeader(); drawPresence(); drawLabels(); drawConn();
  drawCtx(fc); drawHeat(v, numFlash); drawDecision(v, fc, numFlash); drawWater(fc);
  drawFoot(v); drawAlerts(); drawChart(); drawStale();
}

// Accelerated runs send far more lines than frames; draw at most once per frame.
function requestDraw() {
  if (state.drawPending) return;
  state.drawPending = true;
  requestAnimationFrame(() => { drawAll(); state.quiet = false; });
}

// ---------------------------------------------------------------- messages

function onMessage(topic, payload) {
  const name = topic.slice((state.user + '/ch/').length);
  const line = new TextDecoder().decode(payload);
  if (name === 'lwt') {
    state.lwt = line === 'offline' ? 'offline' : (line === 'online' ? 'online' : state.lwt);
    requestDraw();
    return;
  }
  const kv = parseLine(line);
  if (!kv) return;
  if (name === 'tel') {
    const v = telView(kv);
    if (!v) return;
    state.last = v;
    state.src = v.src;
    if (v.fan) state.fanOnMs = Date.now();
    if (v.fog) state.fogOnMs = Date.now();
    state.tel.push(v);
    if (state.tel.length > KEEP_TEL) state.tel.shift();
    mark('p-heat', v.src); mark('p-dec', v.src); mark('p-chart', v.src);
    mark('p-foot', v.src);          // ε and μ in the footer come from every tel, not only from stat
  } else if (name === 'stat') {
    const s = statView(kv);
    if (!s) return;
    state.stat = s;
    state.fw = s.fw;
    state.src = s.src;
    mark('p-foot', s.src);
  } else if (name === 'evt') {
    if (typeof kv.code !== 'string' || !/^[0-9]+$/.test(kv.t || '')) return;
    const e = { t: Number(kv.t), code: kv.code, src: kv.src };
    if (/^[0-9]+$/.test(kv.day || '')) e.day = Number(kv.day);
    state.events.push(e);
    if (state.events.length > KEEP_EVT) state.events.shift();
    mark('p-alerts', kv.src);
  } else if (name === 'ctx') {
    const c = ctxView(kv);          // a malformed or foreign ctx line leaves the last good one in place
    if (!c) return;
    state.ctx = c;                  // the running water totals live in the twin; the page only shows them
    state.ctxSeen = Date.now();
  } else {
    return;
  }
  requestDraw();
}

// -------------------------------------------------------------- connection

function saved(key, fallback) { return sessionStorage.getItem('coolherd.' + key) || fallback; }

// msg is a plain text, or { key, vars } for a translated one.
function connStatus(msg) {
  state.conn = typeof msg === 'string' ? { raw: msg } : msg;
  drawConn();
}

function showForm(show) {
  $('connect').hidden = !show;
  $('conn-line').hidden = show;
}

function connect(host, port, user, pass) {
  if (state.client) state.client.end(true);
  for (const [k, v] of [['host', host], ['port', port], ['user', user], ['pass', pass]]) sessionStorage.setItem('coolherd.' + k, v);
  state.user = user;
  state.where = host + ':' + port;
  state.fw = null; state.src = null; state.lwt = null; state.stat = null; state.last = null;
  state.tel = []; state.events = []; state.ctx = null; state.ctxSeen = 0; state.fanOnMs = 0; state.fogOnMs = 0;
  for (const k of Object.keys(state.seen)) state.seen[k] = 0;
  connStatus('connecting…');
  const client = mqtt.connect('ws://' + host + ':' + port, {
    username: user, password: pass, reconnectPeriod: 3000, connectTimeout: 5000,
    clientId: 'dash-' + Math.random().toString(16).slice(2, 10),
  });
  state.client = client;
  client.on('connect', () => {
    connStatus({ key: 'ui.connected_to', vars: { where: state.where } });
    showForm(false);
    client.subscribe(TOPICS.map((n) => user + '/ch/' + n));
    requestDraw();
  });
  client.on('reconnect', () => connStatus('reconnecting to ' + state.where + '…'));
  client.on('close', () => { connStatus({ key: 'ui.disconnected_from', vars: { where: state.where } }); requestDraw(); });
  client.on('error', (err) => connStatus('error: ' + (err && err.message ? err.message : 'connection failed')));
  client.on('message', onMessage);
  requestDraw();
}

function setLang(lang) {
  state.lang = lang;
  document.documentElement.lang = lang;
  for (const b of document.querySelectorAll('[data-lang]')) b.classList.toggle('on', b.dataset.lang === lang);
  state.quiet = true;
  requestDraw();
}

async function main() {
  try {
    const r = await fetch('strings.json');
    state.strings = await r.json();
  } catch (e) {
    connStatus('strings.json could not be loaded');
  }
  $('c-host').value = saved('host', location.hostname || '127.0.0.1');
  $('c-port').value = saved('port', '9001');
  $('c-user').value = saved('user', '');
  $('c-pass').value = saved('pass', '');
  $('connect').addEventListener('submit', (ev) => {
    ev.preventDefault();
    connect($('c-host').value.trim(), $('c-port').value.trim(), $('c-user').value.trim(), $('c-pass').value);
  });
  $('conn-change').addEventListener('click', () => showForm(true));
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
  window.addEventListener('resize', requestDraw);
  setInterval(requestDraw, 1000);         // staleness, presence and the ctx window age even without traffic
  requestDraw();
  if (sessionStorage.getItem('coolherd.user') && sessionStorage.getItem('coolherd.pass')) {
    connect($('c-host').value, $('c-port').value, $('c-user').value, $('c-pass').value);
  }
}

main();
