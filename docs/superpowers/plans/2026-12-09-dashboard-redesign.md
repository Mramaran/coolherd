# Dashboard redesign for the submission video — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A warm-light, video-ready CoolHerd dashboard that shows the fog decision with the limit that actually applies, and a live water counter fed by a new `ctx` line from the twin.

**Architecture:**
- **Twin:** `host/link/twin.py` publishes one `ctx` line per simulated step on `<user>/ch/ctx`. It carries city, simulated time, speed-up, the zone-3 limit, and running water totals computed with `host/sil/metrics.py`'s formulas.
- **Parsing:** the dashboard parses `ctx` in pure functions in `dashboard/proto.js`.
- **Page:** `index.html`, `style.css` and `app.js` are rebuilt around the layout and visual system in the spec. The board, emulator, logger and firmware do not change.

**Tech Stack:** Python 3 + paho-mqtt + pytest (existing). Plain HTML/CSS/ES modules + `node --test` (existing). Mosquitto test broker from `host/tests/conftest.py`.

**Spec:** `docs/superpowers/specs/2026-12-09-dashboard-redesign-design.md` (approved, commit 848bae3). Read it before any task.

## Global Constraints

- **Offline:** no `http://`, `https://`, `//cdn` or `@import` in `dashboard/index.html`, `app.js`, `style.css`. `vendor/mqtt.min.js` is the only third-party file, and its checksum is unchanged.
- **Received text:** reaches the page only through `textContent`. No `innerHTML`, `outerHTML`, `insertAdjacentHTML` or `document.write` in `app.js`.
- **Storage:** session storage only for the login, never `localStorage`.
- **Line format:** `key=value` fields joined by `;`, characters `[A-Za-z0-9=;:._-]` only.
- **New topic:** `ctx` is the only new topic. QoS 0, not retained, published only by the twin. A failed `ctx` publish never stops the run.
- **Water model:** sprayed = Σ `fog` × (10/3600 h) × 110 L/h (`RATINGS["fog_l_per_h"]`). Wasted = Σ `Row.waste_kg`. Sent as tenths of a litre.
- **Colour tokens** (spec §5.4):

  | token | value |
  |---|---|
  | `--paper` | `#F5F1E8` |
  | `--ink` | `#1F2A22` |
  | `--muted` | `#6B6F66` |
  | `--rule` | `#E2DCCF` |
  | `--bar` | `#1F3A2B` |
  | `--z0` | `#2F9E6E` |
  | `--z1` | `#D9A520` |
  | `--z2` | `#E07B24` |
  | `--z3` | `#C8372D` |
  | `--fog` | `#1D7FC4` |
  | `--fan` | `#5C6B63` |
  | `--alert` | `#A1261C` on `#FBE4DF` |

  Lightness may be adjusted only to reach a contrast of 4.5:1 for body text and 3:1 for large numbers.
- **No AI-slop look:** no gradients, `backdrop-filter`, glows, emoji, purple, or pills on every label. Hairline rules, not boxed cards. Corner radius at most 4 px. Tabular numbers.
- **Translations:** Tamil and Hindi stay `reviewed: false`. Every new string has a real Tamil and Devanagari draft.
- **Git:** stage by path only, and never `git add -A`, stash or switch branch. Other sessions share this checkout.
- **Tests:** `make test` must pass at the end of every task.

## Review Focus

1. **A page reload mid-run.** The water counter must come back with the run's running total on the next `ctx`, not restart from zero. The total lives in the twin, so the page must never add up `ctx` values itself.
2. **Switching from SIM to REAL while a run's `ctx` is still fresh, as the S1 press in Scene 5 does.** The context line must disappear as soon as the newest telemetry says `src=R`, not 30 s later.
3. **Heat zone 3 with no twin running (REAL mode).** The decision panel must hide the "needs ≥" line, not show Δ.
4. **A `ctx` line from a hand-typed or foreign publisher on the same user.** A city with capitals, negative litres or a missing field must be ignored entirely, leaving the last good values.
5. **`--speed` given as a fraction or as 0.** `x` must be a non-negative integer. 0 shows "as fast as possible", not "×0".

---

## File structure

| File | Change | Responsibility |
|---|---|---|
| `host/link/mqtt.py` | modify `NAMES` | allow the `ctx` topic |
| `host/link/twin.py` | modify | `city_key`, `ctx_line`, the per-step `ctx` publish in `run()`, `Result.ctx_failures`, `main()` passes the city |
| `host/tests/test_twin_ctx.py` | create | pure tests for `city_key` and `ctx_line` |
| `host/tests/test_twin.py` | modify | broker tests: `ctx` totals match `metrics.py`, and a publish failure doesn't stop the run |
| `dashboard/proto.js` | modify | `ctxView`, `ctxVisible`, `fogLimit`, `cityName` |
| `dashboard/test/proto.test.mjs` | modify | tests for those four |
| `dashboard/strings.json`, `host/tests/test_strings.py` | modify | new keys in en, ta and hi, plus `KEYS` |
| `dashboard/index.html`, `dashboard/style.css`, `dashboard/app.js` | rewrite | layout, visual system, drawing |
| `host/tests/test_dashboard_files.py` | modify | guards against the AI-slop look, and checks that the page subscribes to `ctx` |

---

### Task 1: `ctx` line, pure part

**Files:**
- Modify: `host/link/mqtt.py:9` (`NAMES`)
- Modify: `host/link/twin.py` (add two functions after `setup_line`)
- Test: `host/tests/test_twin_ctx.py` (new)

**Interfaces:**
- Produces:
  - `twin.city_key(path: str) -> str`
  - `twin.ctx_line(city: str, row: Row, speed: float, dm_d: int, sprayed_l: float, wasted_l: float) -> str`
  - `"ctx"` in `mqtt.NAMES`

- [ ] **Step 1: Write the failing tests** in `host/tests/test_twin_ctx.py`

```python
import math, pytest
from host import coolherd_ffi as ch
from host.link import twin
from host.link.lines import parse_kv
from host.link.mqtt import topic
from host.sil import run as sil
from host.twin.sheds import DEMO_SHED
from host.twin.weather import load

WX = load("host/tests/fixtures/wx_small.csv")
ROW = sil.run(WX, DEMO_SHED, ch.config_default(), WX.start, 3 / 8640, 1)[-1]

def test_city_key():
    assert twin.city_key("data/weather/chennai_2022-05-01.csv") == "chennai"
    assert twin.city_key("/abs/raichur_2022-03-01_season.csv") == "raichur"
    assert twin.city_key("host/tests/fixtures/wx_small.csv") == "wx"
    for odd in ("Chennai_2022.csv", "2022_chennai.csv", "_x.csv", "weather.csv", "chen-nai_1.csv"):
        assert twin.city_key(odd) == "unknown", odd

def test_ctx_line_fields_and_scaling():
    line = twin.ctx_line("chennai", ROW, 360.0, 10, 123.44, 5.66)
    assert line == f"city=chennai;t={ROW.t};n={ROW.n};x=360;dm=10;wl=1234;ww=57"
    assert parse_kv(line)["city"] == "chennai"

def test_ctx_line_speed_is_a_non_negative_integer():                          # Review Focus 5
    assert ";x=0;" in twin.ctx_line("wx", ROW, 0.0, 10, 0, 0)
    assert ";x=2;" in twin.ctx_line("wx", ROW, 1.5, 10, 0, 0)
    assert ";x=0;" in twin.ctx_line("wx", ROW, -3.0, 10, 0, 0)

def test_ctx_line_refuses_bad_values():
    for bad in (dict(city="Chennai"), dict(sprayed_l=-0.1), dict(wasted_l=math.nan), dict(sprayed_l=math.inf)):
        args = dict(city="wx", row=ROW, speed=1.0, dm_d=10, sprayed_l=0.0, wasted_l=0.0) | bad
        with pytest.raises(ValueError): twin.ctx_line(**args)

def test_ctx_is_a_topic():
    assert topic("u1", "ctx") == "u1/ch/ctx"
```

- [ ] **Step 2: Run them to see them fail**

Run: `.venv/bin/pytest -q host/tests/test_twin_ctx.py`
Expected: FAIL. `city_key` and `ctx_line` are missing, and `topic` raises "unknown topic name 'ctx'".

- [ ] **Step 3: Implement**
  - Add `"ctx"` to the end of `NAMES` in `host/link/mqtt.py`.
  - **`city_key`:** the base name, cut at the first `_`. Return it if it matches `^[a-z]+$` and the base name contains a `_`; otherwise return `"unknown"`.
  - **`ctx_line`:** raises `ValueError` if `city` doesn't match `^[a-z]+$`, or if either litre value is not finite or is negative. `x = max(0, round(speed))`. Litres become `round(v * 10)`. The field order is exactly `city;t;n;x;dm;wl;ww`.

- [ ] **Step 4: Run them to see them pass**

Run: `.venv/bin/pytest -q host/tests/test_twin_ctx.py host/tests/test_twin.py host/tests/test_lines.py`
Expected: all pass.

- [ ] **Step 5: Commit**

```bash
git add host/link/mqtt.py host/link/twin.py host/tests/test_twin_ctx.py
git commit -m "feat(link): ctx topic and the twin's ctx line (city, time, speed-up, zone-3 limit, water)"
```

---

### Task 2: The twin publishes `ctx` every step

**Files:**
- Modify: `host/link/twin.py`. `Result` gets `ctx_failures: int = 0` as the last field. `run()` gets `city: str | None = None` as the last keyword. `main()` passes `city=city_key(a.weather)`.
- Test: `host/tests/test_twin.py` (append)

**Interfaces:**
- Consumes: `city_key` and `ctx_line` from Task 1. `metrics._SAMPLE_H` and `metrics.RATINGS`.
- Produces:
  - `twin.run(..., city=None)`. With `city=None`, nothing is published, which is today's behaviour.
  - `Result.ctx_failures`.

- [ ] **Step 1: Write the failing tests** (append to `host/tests/test_twin.py`, and add `from host.link.lines import parse_kv` at the top)

```python
from host.link.mqtt import Link
from host.sil import metrics

def _fogging_ctl():
    for ctl in (ch.CTL_COOLHERD, ch.CTL_THI, ch.CTL_THERMO, ch.CTL_TIMER):
        if sum(r.fog for r in sil.run(WX, DEMO_SHED, cfg_for(ctl), WX.start, 2 / 24, 1)): return ctl
    pytest.fail("no controller fogs in the first 2 h of wx_small.csv; pick a longer window")

def test_ctx_carries_running_water_totals_that_match_metrics(broker, emu):
    ctl = _fogging_ctl(); cfg = cfg_for(ctl)
    sub = Link(broker.settings, "test-ctx"); sub.start(subscribe=("ctx",))
    try:
        res = twin.run(broker.settings, WX, DEMO_SHED, cfg, WX.start, 2 / 24, 1, speed=0.0, city="wx")
        lines = []
        while (m := sub.get(1.0)) is not None: lines.append(parse_kv(m[1]))
    finally:
        sub.stop()
    assert len(lines) == len(res.rows) == 720 and res.ctx_failures == 0
    assert [int(k["n"]) for k in lines] == [r.n for r in res.rows]
    assert {k["city"] for k in lines} == {"wx"} and {k["dm"] for k in lines} == {str(cfg.delta_max_d)}
    m = metrics.summarise(res.rows); days = len(res.rows) / 8640
    assert int(lines[-1]["wl"]) == round(m["water_sprayed_l"] * days * 10) > 0
    assert int(lines[-1]["ww"]) == round(m["water_wasted_l"] * days * 10)
    assert all(int(a["wl"]) <= int(b["wl"]) for a, b in zip(lines, lines[1:]))

def test_no_city_means_no_ctx(broker, emu):
    sub = Link(broker.settings, "test-noctx"); sub.start(subscribe=("ctx",))
    try:
        twin.run(broker.settings, WX, DEMO_SHED, cfg_for(ch.CTL_COOLHERD), WX.start, 1 / 24, 1)
        assert sub.get(0.5) is None
    finally:
        sub.stop()

def test_a_failing_ctx_publish_never_stops_the_run(broker, emu, monkeypatch):
    real = Link.publish
    def flaky(self, name, line, retain=False):
        if name == "ctx": raise RuntimeError("broker hiccup")
        return real(self, name, line, retain)
    monkeypatch.setattr(Link, "publish", flaky)
    res = twin.run(broker.settings, WX, DEMO_SHED, cfg_for(ch.CTL_COOLHERD), WX.start, 1 / 24, 1, city="wx")
    assert res.rows == sil.run(WX, DEMO_SHED, cfg_for(ch.CTL_COOLHERD), WX.start, 1 / 24, 1)
    assert res.complete and res.ctx_failures == 360
```

- [ ] **Step 2: Run them to see them fail**

Run: `.venv/bin/pytest -q host/tests/test_twin.py -k "ctx"`
Expected: FAIL. `run()` has no `city` argument.

- [ ] **Step 3: Implement**
  - In `run()`, keep `sprayed` and `wasted` floats.
  - After each `rows.append(r)`, when `city` is not None:
    - add `r.fog * metrics._SAMPLE_H * metrics.RATINGS["fog_l_per_h"]` to sprayed
    - add `r.waste_kg` to wasted
    - publish `ctx_line(city, r, speed, cfg.delta_max_d, sprayed, wasted)` on `"ctx"`
  - Catch `Exception` around the publish and count it in `ctx_failures`.
  - Pass `ctx_failures` into the `Result(...)`.
  - In `main()`, print `ctx publish failures N` when N > 0.

- [ ] **Step 4: Run them to see them pass**

Run: `.venv/bin/pytest -q host/tests/test_twin.py host/tests/test_twin_ctx.py`
Expected: all pass, including the existing twin tests, unchanged.

- [ ] **Step 5: Commit**

```bash
git add host/link/twin.py host/tests/test_twin.py
git commit -m "feat(link): twin publishes ctx each step with running water totals from the season model"
```

---

### Task 3: Strings

Comes before the parsing helpers, because `cityName`'s test reads `strings.json`.

**Files:**
- Modify: `dashboard/strings.json`, `host/tests/test_strings.py:5-6` (`KEYS`)

**Interfaces:**
- Produces these keys (en text fixed here; ta and hi are drafts written by the implementer in real script):

| key | en |
|---|---|
| `city.anand` `city.bhopal` `city.bikaner` `city.chennai` `city.guntur` `city.karnal` `city.ludhiana` `city.mathura` `city.nagpur` `city.raichur` | Anand, Bhopal, Bikaner, Chennai, Guntur, Karnal, Ludhiana, Mathura, Nagpur, Raichur |
| `ui.heat_index` | Heat index |
| `ui.fog_decision` | Fog decision |
| `ui.after_fog` | predicted after fog |
| `ui.drop` | drop |
| `ui.needs` | needs ≥ {need} |
| `ui.below_fog_zone` | Below the fog zone: no fog decision |
| `ui.no_gate` | This controller does not check the gain |
| `ui.fog_on` / `ui.fog_off` | Fog ON / Fog OFF |
| `ui.water` | Water (simulated shed model) |
| `ui.water_line` | {sprayed} L sprayed · {wasted} L did not cool |
| `ui.no_sim_water` | No simulator running. Water is only counted for the simulated shed. |
| `ui.accelerated` | accelerated ×{x} |
| `ui.fastest` | as fast as possible |
| `ui.alerts` | Alerts |
| `ui.controller` | Controller |
| `ui.tag_sim` / `ui.tag_real` | SIMULATED / REAL SENSOR |

- [ ] **Step 1: Add the keys to `KEYS` in `host/tests/test_strings.py`, then run it to see it fail**

Run: `.venv/bin/pytest -q host/tests/test_strings.py`
Expected: FAIL on `sorted(S["text"]) == sorted(KEYS)`.

- [ ] **Step 2: Add the entries to `strings.json`.** Keep `{need}`, `{sprayed}`, `{wasted}` and `{x}` as they are in all three languages. Keep the `ta` and `hi` `reviewed` flags `false`.

- [ ] **Step 3: Run the tests**

Run: `.venv/bin/pytest -q host/tests/test_strings.py && node --test dashboard/test/*.test.mjs`
Expected: all pass.

- [ ] **Step 4: Commit**

```bash
git add dashboard/strings.json host/tests/test_strings.py
git commit -m "feat(dashboard): strings for the redesigned page, city names (ta/hi drafts)"
```

---

### Task 4: Dashboard parsing helpers

**Files:**
- Modify: `dashboard/proto.js`
- Test: `dashboard/test/proto.test.mjs` (append)

**Interfaces:**
- Consumes: Task 3's `city.*` keys.
- Produces (all exported, all pure):
  - `ctxView(kv) -> {city, t, n, x, dm, wl, ww} | null`, with `dm`, `wl` and `ww` divided by 10
  - `ctxVisible(ctxSeenMs: number, nowMs: number, telSrc: string|null) -> boolean`
  - `fogLimit(zone: number, ctl: string, delta: number|null, dm: number|null) -> {kind: 'nogate'|'below'|'unknown'|'need', need?: number, which?: 'delta'|'max'}`
  - `cityName(strings, lang, key) -> {text, draft}`

- [ ] **Step 1: Write the failing tests**

```js
const CTX = 'city=chennai;t=1652537400;n=4321;x=360;dm=10;wl=1234;ww=57';
test('ctxView scales and validates', () => {
  assert.deepEqual(p.ctxView(p.parseLine(CTX)), { city: 'chennai', t: 1652537400, n: 4321, x: 360, dm: 1, wl: 123.4, ww: 5.7 });
  for (const bad of [CTX.replace('chennai', 'Chennai'), CTX.replace('wl=1234', 'wl=-1'), CTX.replace(';ww=57', ''),
                     CTX.replace('x=360', 'x=1.5'), CTX.replace('dm=10', 'dm=-10')])           // Review Focus 4
    assert.equal(p.ctxView(p.parseLine(bad)), null, bad);
  assert.equal(p.ctxView(null), null);
});
test('ctxVisible only in SIM with a fresh ctx', () => {                                   // Review Focus 2
  assert.equal(p.ctxVisible(1000, 1000 + p.STALE_MS - 1, 'S'), true);
  assert.equal(p.ctxVisible(1000, 1000 + p.STALE_MS + 1, 'S'), false);
  assert.equal(p.ctxVisible(1000, 1001, 'R'), false);
  assert.equal(p.ctxVisible(0, 1001, 'S'), false);
});
test('fogLimit shows the limit that applies, or none', () => {                           // Review Focus 3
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
```

- [ ] **Step 2: Run them to see them fail**

Run: `node --test dashboard/test/*.test.mjs`
Expected: FAIL. `ctxView` is not a function.

- [ ] **Step 3: Implement** the four functions in `proto.js`.
  - The `ctxView` integers match `/^[0-9]+$/` (non-negative), and `city` matches `/^[a-z]+$/`.
  - `cityName` looks the key up in `strings.text['city.' + key]`. If it's there, it returns `text(...)`. Otherwise it returns the key with its first letter in upper case and `draft: false`.

- [ ] **Step 4: Run them to see them pass**

Run: `node --test dashboard/test/*.test.mjs`
Expected: all pass.

- [ ] **Step 5: Commit**

```bash
git add dashboard/proto.js dashboard/test/proto.test.mjs
git commit -m "feat(dashboard): ctx parsing, ctx visibility, zone-aware fog limit, city names"
```

---

### Task 5: The page

**Files:**
- Rewrite: `dashboard/index.html`, `dashboard/style.css`, `dashboard/app.js`
- Modify: `host/tests/test_dashboard_files.py` (append)

**Interfaces:**
- Consumes: Task 4's helpers, Task 3's keys, and the existing `parseLine`, `telView`, `statView`, `banner`, `text`, `isStale` and `dayToDate`.

- [ ] **Step 1: Write the failing guard tests** (append)

```python
def test_the_page_has_no_ai_slop_styling():
    css = (D / "style.css").read_text(encoding="utf-8").lower()
    for banned in ("gradient", "backdrop-filter", "#7a4fb3", "#7c5cd6", "text-shadow"):
        assert banned not in css, banned
    for token in ("--paper", "--ink", "--rule", "--bar", "--z0", "--z3", "--fog", "--fan", "tabular-nums", "prefers-reduced-motion"):
        assert token in css, token

def test_the_page_listens_to_the_twin_context():
    js = (D / "app.js").read_text(encoding="utf-8")
    assert "'ctx'" in js and "ctxView" in js and "fogLimit" in js and "devicePixelRatio" in js
```

- [ ] **Step 2: Run them to see them fail**

Run: `.venv/bin/pytest -q host/tests/test_dashboard_files.py`
Expected: FAIL on `#7a4fb3` (the current purple SIM colour) and on the missing `ctx`.

- [ ] **Step 3: Rewrite the three files** to spec §5.3–5.4. Decisions pinned here:
  - **Order, top to bottom:**
    - header bar: banner, SIMULATED or REAL SENSOR tag, presence, language buttons
    - context line
    - two columns: heat index on the left, fog decision on the right
    - water row
    - chart
    - alerts
    - footer
    - Below 960 px the two columns stack.
  - **Connection form:** hidden after the first `connect` event. In its place a one-line `connected to host:port · change` button that shows the form again.
  - **Subscribe:** `['tel', 'evt', 'stat', 'lwt', 'ctx']`.
  - **On a `ctx` message:** store `ctxView` and the time it arrived. Never sum values in the page (Review Focus 1). A `ctx` line that `ctxView` rejects is ignored (Review Focus 4).
  - **Context line:** drawn only when `ctxVisible(...)` holds. Re-check it on every `tel` and in the existing 1 s interval.
  - **Date and time:** use `toLocaleDateString` / `toLocaleTimeString` with the page language. Check how `host/twin/weather.py` stamps `t` (UTC or local) and pick the matching `timeZone` option. Write down which in a code comment with the reason.
  - **Speed:** `x=0` shows `ui.fastest`, otherwise `ui.accelerated`.
  - **Decision panel:** from `fogLimit(v.zone, v.ctl, stat?.delta ?? null, freshCtx?.dm ?? null)`.
    - `need`: shows "THI → predicted THI", "drop {gain}", and `ui.needs`.
    - `unknown`: hides the needs line.
    - `below` and `nogate`: show their sentence and hide the predicted THI.
    - The reason text `why.<n>` is shown as now.
  - **Water row:** from the fresh `ctx` (`ui.water_line`, numbers to one decimal). Otherwise `ui.no_sim_water`. Source mark "twin".
  - **Heat index:** the THI number with a zone label coloured by `--z<zone>`, and a horizontal scale (60–100) with ticks at `stat.thr`.
  - **Chart:**
    - Scale the canvas backing store by `devicePixelRatio`.
    - Zone bands from `stat.thr`, drawn only when `stat` is present.
    - Lines: THI in `--ink`, after-fog in `--fog`, forecast dashed in `--z2`.
    - Fan and fog strips underneath.
    - Read the colours from CSS with `getComputedStyle`, not hard-coded hex.
  - **Value changes:** a value that changed gets a 600 ms background highlight, turned off under `prefers-reduced-motion: reduce`.
  - **Kept:** staleness greying, the S/R tags on board-fed panels, `?controls=1`, the draft-translation marks, session-storage login.

- [ ] **Step 4: Run all tests**

Run: `make test`
Expected: all pass.

- [ ] **Step 5: Commit**

```bash
git add dashboard/index.html dashboard/style.css dashboard/app.js host/tests/test_dashboard_files.py
git commit -m "feat(dashboard): warm-light redesign with fog limit by zone and live water counter"
```

---

### Task 6: Check on screen before filming

**Files:**
- Create: `docs/results/2026-12-09-dashboard-redesign-check.md`, plus screenshots under `docs/results/dashboard/`

- [ ] **Step 1: Start the stack**, each command in its own terminal, with `COOLHERD_MQTT_USER` and `COOLHERD_MQTT_PASS` set (`host/link/README.md`). `make broker` needs the system mosquitto stopped by a person (`sudo systemctl stop mosquitto`); never run that yourself.

```bash
make broker
```
```bash
make emu
```
```bash
make dashboard
```
```bash
.venv/bin/python -m host.link.twin --weather data/weather/chennai_2022-05-01.csv --shed demo --ctl coolherd --days 1 --seed 1 --out build/check/chennai.csv --speed 360 --delta-d 20
```

- [ ] **Step 2: Open `http://localhost:8000/` in the browser pane at 960×1080, then at 1920×1080.** Connect, and confirm:
  - everything is visible without scrolling at 960×1080
  - the context line reads "Chennai · <date> · <time> · accelerated ×360"
  - the water counter rises only while the fog strip is on
  - the decision panel shows the right limit for the zone (2.0 in zone 2, 1.0 in zone 3)
  - reloading the page mid-run brings the water total back on the next step (Review Focus 1)
- [ ] **Step 3: Run the twin again with `--ctl timer`** (other arguments unchanged). Confirm the decision panel says "This controller does not check the gain".
- [ ] **Step 4: Save screenshots** to `docs/results/dashboard/` and write down what was seen, including any check that failed, in the results file.
- [ ] **Step 5: Commit**

```bash
git add docs/results/2026-12-09-dashboard-redesign-check.md docs/results/dashboard/
git commit -m "docs(results): dashboard redesign checked on screen with the emulator and the twin"
```
