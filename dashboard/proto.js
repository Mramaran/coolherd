// Pure functions for the dashboard: no imports, no DOM. Tested with node --test (dashboard/test/).

export const EVENT_BITS = ['ZONE', 'FOG_BLOCKED', 'HEAT_SEVERE', 'SENSOR_FAULT', 'FAILSAFE_ON', 'NIGHT_NO_RECOVERY', 'YIELD_ADVISORY'];
export const STALE_MS = 30000;

const LINE_RE = /^[A-Za-z0-9=;:._-]+$/;
const INT_RE = /^-?[0-9]+$/;
const UINT_RE = /^[0-9]+$/;
const CITY_RE = /^[a-z]+$/;

// {key: value}, or null for an empty line, a bad character, an empty field, a field without '=' or a repeated key.
export function parseLine(line) {
  if (typeof line !== 'string' || !LINE_RE.test(line)) return null;
  const out = {};
  for (const field of line.split(';')) {
    const eq = field.indexOf('=');
    if (eq <= 0) return null;
    const key = field.slice(0, eq);
    if (Object.prototype.hasOwnProperty.call(out, key)) return null;
    out[key] = field.slice(eq + 1);
  }
  return out;
}

const TEL_INTS = ['n', 't', 'T', 'H', 'thi', 'tw', 'thp', 'fc', 'z', 'fan', 'fog', 'why', 'eps', 'mu', 'flt', 'g', 'ev'];

export function telView(kv) {
  if (!kv || typeof kv.src !== 'string' || typeof kv.ctl !== 'string') return null;
  const v = {};
  for (const k of TEL_INTS) {
    if (typeof kv[k] !== 'string' || !INT_RE.test(kv[k])) return null;
    v[k] = Number(kv[k]);
  }
  return {
    n: v.n, t: v.t, src: kv.src, ctl: kv.ctl,
    tC: v.T / 100, rh: v.H / 100, thi: v.thi / 10, twC: v.tw / 100, thp: v.thp / 10, fc: v.fc / 10,
    zone: v.z, fan: v.fan === 1, fog: v.fog === 1, why: v.why, eps: v.eps / 100, mu: v.mu / 100,
    fault: v.flt === 1, gain: v.g / 10, events: EVENT_BITS.filter((_, i) => (v.ev >> i) & 1),
  };
}

export function statView(kv) {
  if (!kv) return null;
  for (const k of ['fw', 'src', 'ctl', 'thr', 'delta', 'ts']) if (typeof kv[k] !== 'string') return null;
  const thr = kv.thr.split(':');
  if (thr.length !== 3 || !thr.every((x) => INT_RE.test(x)) || !INT_RE.test(kv.delta)) return null;
  return { fw: kv.fw, src: kv.src, ctl: kv.ctl, thr: thr.map(Number), delta: Number(kv.delta) / 10, ts: kv.ts === '1' };
}

function device(fw) {
  if (typeof fw === 'string' && fw.length > 4 && fw.startsWith('emu-')) return 'emu';
  if (typeof fw === 'string' && fw.length > 6 && fw.startsWith('ra6e2-')) return 'board';
  return null;
}

export function banner(fw, src) {
  const emu = device(fw) === 'emu';
  const board = device(fw) === 'board';
  if (emu && src === 'S') return 'SIMULATED SHED · CONTROLLER EMULATED ON PC';
  if (board && src === 'S') return 'SIMULATED SHED · REAL CONTROLLER';
  if (board && src === 'R') return 'REAL SENSOR · REAL CONTROLLER';
  if (emu && src === 'R') return 'EMULATOR · NO SENSOR';
  return 'UNKNOWN DEVICE · DO NOT USE THESE VALUES';
}

// The header tag says only what the banner says: 'sim', 'real', or null (no tag) for an emulator without a sensor or an unknown device.
export function modeTag(fw, src) {
  const d = device(fw);
  if (d && src === 'S') return 'sim';
  if (d === 'board' && src === 'R') return 'real';
  return null;
}

export function text(strings, lang, key, vars) {
  const langs = (strings && strings.languages) || {};
  const known = Object.prototype.hasOwnProperty.call(langs, lang);
  const use = known ? lang : 'en';
  const entry = strings && strings.text && strings.text[key];
  if (!entry || typeof entry[use] !== 'string') return { text: key, draft: false };
  const out = entry[use].replace(/\{([a-z]+)\}/g, (m, name) =>
    vars && Object.prototype.hasOwnProperty.call(vars, name) ? String(vars[name]) : m);
  return { text: out, draft: known ? langs[lang].reviewed === false : false };
}

export function isStale(lastMs, nowMs) {
  return nowMs - lastMs > STALE_MS;
}

// Local day index -> 'YYYY-MM-DD'; '?' for anything that is not a day between 1970 and 9999.
export function dayToDate(day) {
  if (!Number.isInteger(day) || day < 0 || day > 2932896) return '?';
  return new Date(day * 86400000).toISOString().slice(0, 10);
}

const CTX_INTS = ['t', 'n', 'x', 'dm', 'wl', 'ww'];

// The twin's ctx line; dm, wl and ww arrive in tenths. null unless every field is present and well formed.
export function ctxView(kv) {
  if (!kv || typeof kv.city !== 'string' || !CITY_RE.test(kv.city)) return null;
  const v = {};
  for (const k of CTX_INTS) {
    if (typeof kv[k] !== 'string' || !UINT_RE.test(kv[k])) return null;
    v[k] = Number(kv[k]);
  }
  return { city: kv.city, t: v.t, n: v.n, x: v.x, dm: v.dm / 10, wl: v.wl / 10, ww: v.ww / 10 };
}

// ctx only means something while the shed is simulated and the twin keeps publishing it.
export function ctxVisible(ctxSeenMs, nowMs, telSrc) {
  return telSrc === 'S' && ctxSeenMs > 0 && !isStale(ctxSeenMs, nowMs);
}

// Which limit gates the fog at this zone: zone 2 uses delta, zone 3 the maximum (dm). Only the CoolHerd controller ('C') is gated.
// With flt=1 the board's T, RH and THI fields are not measurements (the emulator in REAL sends zeros).
export function hasReading(v) {
  return !!v && !v.fault;
}

// True while an actuator is on, or for holdMs after it was last on: a ×233 fog pulse would otherwise flash too briefly to see.
export function holdOn(onNow, lastOnMs, nowMs, holdMs) {
  return onNow || (lastOnMs > 0 && nowMs - lastOnMs < holdMs);
}

export function fogLimit(zone, ctl, delta, dm) {
  if (ctl !== 'C') return { kind: 'nogate' };
  if (zone !== 2 && zone !== 3) return { kind: 'below' };
  const which = zone === 2 ? 'delta' : 'max';
  const need = zone === 2 ? delta : dm;
  if (typeof need !== 'number' || !Number.isFinite(need)) return { kind: 'unknown' };
  return { kind: 'need', need, which };
}

export function cityName(strings, lang, key) {
  const k = 'city.' + key;
  if (strings && strings.text && Object.prototype.hasOwnProperty.call(strings.text, k)) return text(strings, lang, k);
  return { text: String(key).charAt(0).toUpperCase() + String(key).slice(1), draft: false };
}
