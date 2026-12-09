import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import * as p from '../proto.js';

const SPEC = 'n=4320;t=1651386600;src=S;ctl=C;T=3300;H=8000;thi=877;tw=3001;thp=869;fc=881;z=3;fan=1;fog=0;why=2;eps=61;mu=140;flt=0;g=8;ev=2';
const strings = JSON.parse(readFileSync(new URL('../strings.json', import.meta.url)));

test('parseLine', () => {
  assert.deepEqual(p.parseLine('n=1;src=S;T=-250'), { n: '1', src: 'S', T: '-250' });
  for (const bad of ['', 'n', 'n=1;;t=2', 'n=1;n=2', 'n="1"', 'n=1,t=2', 'n=<b>']) assert.equal(p.parseLine(bad), null);
});
test('telView scales the integers', () => {
  const v = p.telView(p.parseLine(SPEC));
  assert.deepEqual([v.n, v.t, v.src, v.ctl, v.tC, v.rh, v.thi, v.twC, v.thp, v.fc], [4320, 1651386600, 'S', 'C', 33, 80, 87.7, 30.01, 86.9, 88.1]);
  assert.deepEqual([v.zone, v.fan, v.fog, v.why, v.eps, v.mu, v.fault, v.gain, v.events], [3, true, false, 2, 0.61, 1.4, false, 0.8, ['FOG_BLOCKED']]);
});
test('telView refuses incomplete or non-numeric telemetry', () => {
  assert.equal(p.telView(p.parseLine(SPEC.replace(';ev=2', ''))), null);
  assert.equal(p.telView(p.parseLine(SPEC.replace('T=3300', 'T=hot'))), null);
  assert.equal(p.telView(null), null);
});
test('statView', () => {
  const s = p.statView(p.parseLine('fw=emu-0.2;src=S;ctl=C;thr=72:78:84;delta=10;learn=1;persist=0;ts=1;eps=50;mu=100;boot=3;wdt=0;rej=0;lo=981;hi=1042;ack=1040'));
  assert.deepEqual([s.fw, s.src, s.ctl, s.thr, s.delta, s.ts], ['emu-0.2', 'S', 'C', [72, 78, 84], 1, true]);
  assert.equal(p.statView(p.parseLine('fw=emu-0.2')), null);
});
test('banner never lets emulated or simulated data pass as anything else', () => {
  assert.equal(p.banner('emu-0.2', 'S'), 'SIMULATED SHED · CONTROLLER EMULATED ON PC');
  assert.equal(p.banner('ra6e2-1.0', 'S'), 'SIMULATED SHED · REAL CONTROLLER');
  assert.equal(p.banner('ra6e2-1.0', 'R'), 'REAL SENSOR · REAL CONTROLLER');
  assert.equal(p.banner('emu-0.2', 'R'), 'EMULATOR · NO SENSOR');
  for (const [fw, src] of [['x-1', 'S'], ['', 'R'], ['emu-0.2', 'D'], [undefined, 'S']]) {
    assert.equal(p.banner(fw, src), 'UNKNOWN DEVICE · DO NOT USE THESE VALUES');
  }
});
test('text marks unreviewed languages as drafts and falls back safely', () => {
  assert.deepEqual(p.text(strings, 'en', 'evt.SENSOR_FAULT'), { text: 'Sensor fault', draft: false });
  assert.deepEqual(p.text(strings, 'ta', 'evt.SENSOR_FAULT'), { text: 'உணரி பழுது', draft: true });
  assert.equal(p.text(strings, 'hi', 'evt.YIELD_ADVISORY', { date: '2022-05-05' }).text, 'गंभीर गर्मी का दिन: 2022-05-05 के आसपास दूध उत्पादन घट सकता है');
  assert.deepEqual(p.text(strings, 'en', 'evt.NOPE'), { text: 'evt.NOPE', draft: false });
  assert.deepEqual(p.text(strings, 'fr', 'ui.zone'), { text: 'Zone', draft: false });
});
test('staleness and dates', () => {
  assert.equal(p.isStale(0, 30000), false); assert.equal(p.isStale(0, 30001), true);
  assert.equal(p.dayToDate(19117), '2022-05-05');
});
test('a day index out of range gives a placeholder, not an exception', () => {
  assert.equal(p.dayToDate(1e12), '?'); assert.equal(p.dayToDate(-1), '?'); assert.equal(p.dayToDate(NaN), '?');
});

const CTX = 'city=chennai;t=1652537400;n=4321;x=360;dm=10;wl=1234;ww=57';
test('ctxView scales and validates', () => {
  assert.deepEqual(p.ctxView(p.parseLine(CTX)), { city: 'chennai', t: 1652537400, n: 4321, x: 360, dm: 1, wl: 123.4, ww: 5.7 });
  for (const bad of [CTX.replace('chennai', 'Chennai'), CTX.replace('wl=1234', 'wl=-1'), CTX.replace(';ww=57', ''),
                     CTX.replace('x=360', 'x=1.5'), CTX.replace('dm=10', 'dm=-10')])
    assert.equal(p.ctxView(p.parseLine(bad)), null, bad);
  assert.equal(p.ctxView(null), null);
});
test('ctxVisible only in SIM with a fresh ctx', () => {
  assert.equal(p.ctxVisible(1000, 1000 + p.STALE_MS - 1, 'S'), true);
  assert.equal(p.ctxVisible(1000, 1000 + p.STALE_MS + 1, 'S'), false);
  assert.equal(p.ctxVisible(1000, 1001, 'R'), false);
  assert.equal(p.ctxVisible(0, 1001, 'S'), false);
});
test('fogLimit shows the limit that applies, or none', () => {
  assert.deepEqual(p.fogLimit(2, 'C', 2, 1), { kind: 'need', need: 2, which: 'delta' });
  assert.deepEqual(p.fogLimit(3, 'C', 2, 1), { kind: 'need', need: 1, which: 'max' });
  assert.deepEqual(p.fogLimit(3, 'C', 2, null), { kind: 'unknown' });
  assert.deepEqual(p.fogLimit(2, 'C', null, 1), { kind: 'unknown' });
  assert.deepEqual(p.fogLimit(1, 'C', 2, 1), { kind: 'below' });
  assert.deepEqual(p.fogLimit(0, 'C', 2, 1), { kind: 'below' });
  for (const ctl of ['T', 'H', 'I']) assert.deepEqual(p.fogLimit(3, ctl, 2, 1), { kind: 'nogate' });
});
test('cityName uses strings, falls back to the key', () => {
  assert.equal(p.cityName(strings, 'en', 'chennai').text, 'Chennai');
  assert.equal(p.cityName(strings, 'ta', 'chennai').draft, true);
  assert.deepEqual(p.cityName(strings, 'en', 'wx'), { text: 'Wx', draft: false });
});
test('modeTag agrees with the banner and hides when the banner has no mode', () => {
  assert.equal(p.modeTag('ra6e2-1.0', 'S'), 'sim');
  assert.equal(p.modeTag('ra6e2-1.0', 'R'), 'real');
  assert.equal(p.modeTag('emu-0.2', 'S'), 'sim');
  assert.equal(p.modeTag('emu-0.2', 'R'), null);
  for (const [fw, src] of [['x-1', 'S'], ['x-1', 'R'], ['ra6e2-', 'S'], ['emu-0.2', 'D'], [null, 'S'], [undefined, 'R']]) {
    assert.equal(p.modeTag(fw, src), null, String(fw) + '/' + src);
  }
});
test('hasReading: a sensor fault means there is no reading to show', () => {
  const v = p.telView(p.parseLine(SPEC));
  assert.equal(p.hasReading(v), true);
  assert.equal(p.hasReading(p.telView(p.parseLine(SPEC.replace('flt=0', 'flt=1')))), false);
  assert.equal(p.hasReading(null), false);
});
test('holdOn keeps a short pulse visible for holdMs', () => {
  assert.equal(p.holdOn(true, 0, 5000, 1500), true);
  assert.equal(p.holdOn(false, 1000, 2499, 1500), true);
  assert.equal(p.holdOn(false, 1000, 2500, 1500), false);
  assert.equal(p.holdOn(false, 0, 100, 1500), false);
});
