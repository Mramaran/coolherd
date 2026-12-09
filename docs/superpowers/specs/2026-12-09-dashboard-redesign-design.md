# CoolHerd dashboard redesign for the submission video — design

Date: 2026-12-09. Status: draft for approval. Builds on the Plan 2 dashboard (`docs/2026-12-08-coolherd-plan2-mqtt-design.md` §4.9) and the video script (`docs/video/2026-12-09-submission-video-script.md`).

## 1. Intent

The live dashboard looks too plain for the submission video, and it doesn't show everything the video needs. Scenes 5, 6 and 8 film it: the humidity jump when someone breathes on the sensor, the source switching REAL → SIM, the Chennai "Fog refused" line, the Raichur fog pulse and THI dip, recovery after the cable is pulled, and the language menu. The redesign should make the controller's decision readable at a glance in a half-width split screen, and it should put CoolHerd's main claim, saving water, live on screen.

## 2. Goals, non-goals, anti-goals

**Goals**
- A warm-light visual design (user's pick, "B · Farm field"). It must read clearly at half of a 1920×1080 frame.
- Every item the video needs, on one screen without scrolling at 960×1080: what is running and where its data comes from, the city, date and speed-up, THI and its zone, the fog decision against Δ, fan and fog state, a live water counter, the chart, alerts, and the controller parameters.
- A live water counter from the twin, using the same water model as the season results (`host/sil/metrics.py`).

**Non-goals**
- A live timer or baseline comparison (approach 3, rejected for time and verification cost).
- Charts from the log history, or anything beyond the live window.
- Any firmware change.

**Anti-goals**
- **The "AI slop" look (user's instruction).** No purple or pink gradients, glassmorphism, glows, emoji icons, pills on every label, or rows of identical rounded cards.
- **Data that could be mistaken for measured.** Every simulated number keeps its source label, and the water counter says "simulated shed model".
- **Anything that loads from the network.** The demo network has no internet.

## 3. Constraints (existing, all kept)

- Static page, plain HTML, CSS and JavaScript, no build step and no framework. `vendor/mqtt.min.js` is the only third-party file.
- `host/tests/test_dashboard_files.py`:
  - no `http(s)://`, `//cdn` or `@import` in `index.html`, `app.js` or `style.css`
  - no `innerHTML` or `outerHTML` in `app.js`
  - session storage only for the login
  - the vendored-client checksum is unchanged
- Pure parsing stays in `proto.js` and is tested with `node --test` (`make test` runs it).
- Line format: `key=value` fields joined by `;`, characters `[A-Za-z0-9=;:._-]` only (`host/link/lines.py`, `dashboard/proto.js`).
- Tamil and Hindi texts stay marked as drafts until a native reader reviews them.
- `?controls=1` demo strip, panel staleness after 30 s, and the S/R source tag on every board-fed panel all stay.
- Fonts: system fonts only (`system-ui`, plus the OS's Tamil and Devanagari fonts). Downloading a web font is banned by the offline rule. Copying a font file into the repo is possible but not planned **[call]**.

## 4. Approaches considered

| | Approach | Trade-off | Decision |
|---|---|---|---|
| 1 | Dashboard only. The page counts fog samples × 10 s × 110 L/h, and the city and date come from the page address | No Python change. But the counter resets on reload, it is a second water model that can disagree with Scene 7, and the city can be mislabelled by hand | Rejected |
| 2 | The twin publishes a context line each step (city, date, simulated time, speed-up, water sprayed and wasted from the season model), and the page is redesigned around it | Small Python change and tests. The caption can't be mislabelled and the water figures match the results | **Chosen by the user** |
| 3 | Approach 2 plus the twin running the timer baseline live | Strongest picture, but doubles the in-loop simulation and needs its own check against `compare.py`. Scene 7 already covers the comparison | Rejected (time) |

## 5. Design

### 5.1 New message: `ctx` from the twin

- **Topic:** `<user>/ch/ctx`. Add `"ctx"` to `NAMES` in `host/link/mqtt.py`.
- **Publisher:** `host/link/twin.py`, once per simulated step, after the board's telemetry for that step arrives, which is after the stepper returns. Only the twin publishes it. The board and the emulator never do.
- **QoS and retain:** QoS 0, not retained **[call]**. A retained publish waits for a QoS 1 acknowledgement in `Link.publish`, which would slow accelerated runs. A page that reloads fills in again on the next step. That takes up to 10 s at real time and well under a second when accelerated.
- **Line:**

```
city=chennai;t=1652537400;n=4321;x=360;dm=10;wl=1234;ww=56
```

| key | meaning | source |
|---|---|---|
| `city` | lower-case city key, `[a-z]+` | weather file name, up to the first `_` (`chennai_2022-05-01.csv` → `chennai`). If the name has no lower-case letters before the first `_`, `city=unknown`. The test fixture `wx_small.csv` gives `city=wx` |
| `t` | simulated time, Unix seconds | `Row.t` of the step just completed |
| `n` | sample number | `Row.n` |
| `x` | speed-up factor, integer, `0` = as fast as possible | `--speed`, rounded |
| `dm` | the zone-3 fog limit in tenths of a THI point | `cfg.delta_max_d`, the value the twin sent to the board in its setup line. `stat` carries only `delta` (the zone-2 limit), and `core/fogctl.c:126` uses `delta_max_d` in zone 3 |
| `wl` | water sprayed since the run started, in tenths of a litre | Σ over rows of `fog` × `_SAMPLE_H` × `RATINGS["fog_l_per_h"]`, the same as `metrics.py`'s `water_sprayed_l` before the per-day division |
| `ww` | water that didn't cool, tenths of a litre | Σ `Row.waste_kg`, the same as `water_wasted_l` before the division (1 kg = 1 L) |

- The twin computes these with a small pure function (`ctx_line(city, row, speed, sprayed_l, wasted_l) -> str`) that the tests call without a broker. The running totals are kept in `run()`.
- A ctx publish failure must not stop the run. The trace and the board loop matter more **[call]**.
- The city key comes from `main()` (the `--weather` path) and is passed to `run()` as a new optional argument (`city: str | None = None`). Existing callers and tests don't change.

### 5.2 Dashboard parsing (`proto.js`)

- `ctxView(kv)` returns `{city, t, n, x, dm, wl, ww}` (`dm` divided by 10) with the litre fields divided by 10, or `null` if any field is missing or not an integer, `city` isn't `[a-z]+`, or the litre values are negative.
- City display name: a `city.<key>` entry in `strings.json` in all three languages for the 10 season-study cities (Raichur is one of them). An unknown key is shown as given, with its first letter in upper case.
- Tests in `dashboard/test/proto.test.mjs` cover a good line, each bad case, and the division.

### 5.3 Page layout (960×1080 target, single column below 960 px)

```
┌ forest-green bar ──────────────────────────────────────────────────────────┐
│ SIMULATED SHED · REAL CONTROLLER        [SIMULATED]  ● online   த हि en    │
└────────────────────────────────────────────────────────────────────────────┘
 Chennai · 14 May 2022 · 14:20 · accelerated ×360              (from the twin)
 ───────────────────────────────────────────────────────────────────────────
 HEAT INDEX                     │ FOG DECISION                         S
 82.4  THI                      │ 82.4  →  81.9  predicted after fog
 Zone 2 · moderate              │ drop 0.5   needs ≥ 2.0 (Δ, zone 2)
 ▁▁▁▁▁▁▂▂▂▂▃▃▃▃▄▄▄ ▲ scale with  │ Fog refused: predicted gain below
   cut-offs from the board      │ the limit
 34.1 °C · 71 % RH · wb 29.6 °C │ FANS  ON        FOG  OFF
 ───────────────────────────────────────────────────────────────────────────
 WATER (simulated shed model)   123.4 L sprayed · 5.6 L did not cool
 ───────────────────────────────────────────────────────────────────────────
 THI chart over zone bands: THI now (ink), after fog (blue), forecast (dashed)
 fan strip (grey) · fog strip (blue)                                      S
 ───────────────────────────────────────────────────────────────────────────
 ALERTS  14:20  Fog refused: the air can't take enough water   (newest first)
 ───────────────────────────────────────────────────────────────────────────
 Controller CoolHerd · ε 0.62 · μ 0.80 · thresholds 72/78/84 · Δ 2.0      S
```

(The numbers above are placeholders for layout, not values from any run.)

- The connection form shows only until a connection succeeds, then folds into a one-line "connected to host:port · change" link **[call]**. It no longer takes space in the video frame.
- The water row shows "No simulator running. Water is only counted for the simulated shed." when no `ctx` has arrived in 30 s. In REAL mode on this kit there is no fogger to count.
- **Fog decision panel, which limit it shows [call].**
  - Zone 2: "needs ≥ Δ" from `stat.delta`.
  - Zone 3: "needs ≥" the `dm` from the latest `ctx`. With no fresh `ctx` (REAL mode), the "needs" line is hidden, because the page doesn't know the limit.
  - Zones 0–1: the panel says "Below the fog zone: no fog decision" and doesn't show the predicted THI.
  - Timer, Thermostat or THI-only controller (`core/ctl.c`, the gate is off): the panel says "This controller does not check the gain" and hides the "needs" line.
- **Decision wording [call].** The panel shows the reason text `why.<n>`, unchanged (`why.2` = "Fog refused: predicted gain below the limit"). The alerts list shows the event text, so `FOG_BLOCKED` reads "Fog refused: the air cannot take enough water", the line Scene 6 zooms on. Both texts stay as they are, so no reviewed or draft translation changes.
- **Context line states [call].** The context line shows only when a `ctx` arrived in the last 30 s and the latest telemetry is `src=S`. In any other case it shows nothing from the old run; the header bar already says REAL SENSOR. No matching on `n` is required. The twin publishes `ctx` right after the telemetry of the same sample, so the two stay in step.
- The context line and the water row carry a "twin" source mark, not S or R. They come from the PC, not the board.

### 5.4 Visual system (warm light, no AI-slop look)

Colour tokens, as CSS custom properties in `style.css`. Hex values are a starting point from the approved mockup. The builder must check contrast (body text ≥ 4.5:1, large numerals ≥ 3:1) and may adjust lightness only.

| token | value | use |
|---|---|---|
| `--paper` | `#F5F1E8` | page background |
| `--ink` | `#1F2A22` | text, THI line |
| `--muted` | `#6B6F66` | secondary text (check contrast on `--paper`) |
| `--rule` | `#E2DCCF` | hairline dividers |
| `--bar` | `#1F3A2B` | header bar only (forest green) |
| `--z0`…`--z3` | `#2F9E6E`, `#D9A520`, `#E07B24`, `#C8372D` | heat zones 0 to 3: comfort, mild, moderate, severe |
| `--fog` | `#1D7FC4` | fog, water, predicted-after-fog line |
| `--fan` | `#5C6B63` | fans |
| `--alert` | `#A1261C` on `#FBE4DF` | refused and severe alert text |

Rules:
- Sections are separated by hairline rules, not boxed cards. Corner radius is at most 4 px, and only on the source tags and buttons.
- THI is the single largest element (about 72–96 px at 960 px wide). Every number uses `font-variant-numeric: tabular-nums`.
- Zone colour shows on the zone label and the scale, not as a fill behind the whole panel.
- **SIM and REAL tags:** a boxed label in ink with the word written out ("SIMULATED" or "REAL SENSOR"). The single letters S and R stay on each panel as now. The purple SIM colour is removed.
- Labels are small capitals in `--muted`, used only on section headings.
- **Motion:** none, apart from a short highlight (about 600 ms) on a value that changed. Turned off under `prefers-reduced-motion`.
- **Chart:** canvas as now, with device-pixel-ratio scaling so it stays sharp in the recording. Zone bands come from `stat.thr`; with no `stat` yet, no bands are drawn. The Y range is 60–100 as now.

### 5.5 Strings

New keys in `strings.json`, all three languages, with Tamil and Hindi as drafts:
- the section headings
- the water row's text and its no-simulator message
- "predicted after fog", "needs ≥ Δ", "accelerated"
- the city names

`host/tests/test_strings.py` pins the exact key list (`sorted(S["text"]) == sorted(KEYS)`) and requires Tamil and Devanagari characters in every entry. So the new keys are added to `KEYS`, and every new key gets a real draft in Tamil and in Hindi, not an English copy.

## 6. Tests

- **Python:**
  - `ctx_line` format, and a round trip through `parse_kv`
  - the city key from file names, including names that don't match
  - running totals over a short fixture run agree with `metrics.py`'s `water_sprayed_l × days` and `water_wasted_l × days` to the tenth of a litre
  - `"ctx"` accepted by `topic()`
- **Node:** `ctxView`, plus any new pure helpers such as the zone index from `thr` and the city display name.
- **The existing `test_dashboard_files.py` rules must still pass.**
- **Manual check before filming, not automated:**
  - run the twin on `data/weather/chennai_2022-05-01.csv` at `--speed 360` with the board or the emulator
  - capture a screenshot of the page at 960×1080 and at 1920×1080
  - confirm the water counter rises only while the fog strip is on

## 7. Calls made by the designer (open to correction)

- `ctx` carries the zone-3 limit `dm`, and the decision panel shows the limit that applies in the current zone, or hides it.
- The decision panel keeps the `why` texts. The Scene 6 wording comes from the alerts list.
- The context line is shown only in SIM with a fresh `ctx`.
- `ctx` at QoS 0, not retained. A failed `ctx` publish doesn't stop the run.
- System fonts only.
- The connection form folds away after connecting.
- Water is shown in litres to one decimal, as two numbers: sprayed and "did not cool".

## 8. Left to the builder

- Exact spacing, type sizes and contrast adjustments within the tokens above.
- Canvas drawing details: line widths and label placement.
- How the context line formats the date in each language (`toLocaleDateString` with the page language).
