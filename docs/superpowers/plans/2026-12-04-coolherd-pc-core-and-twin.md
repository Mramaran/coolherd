# CoolHerd PC Side: Controller Core, Shed Twin and SIL Comparison — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Build the CoolHerd controller as portable C, a physics model of the shed in Python, and a software-in-the-loop comparison of four controllers on replayed Indian weather, all runnable on a PC with no board.

**Architecture:** `core/` is C with no hardware or OS headers; it compiles to a shared library here and will compile unchanged for the RA6E2 later. Python loads it through `ctypes`, steps it in lock-step against an independently written shed model, and produces the calibration and comparison reports. Tests drive the C code through `ctl_step` with sample sequences, so they hold for the chip build too.

**Tech Stack:** C11 (gcc 15, GNU Make), Python 3.12+ in a `uv` virtual environment, `pytest`, `matplotlib`. Python standard library otherwise. No numpy in project code.

**Spec:** `docs/2026-12-04-coolherd-kit-only-design.md`. Section numbers below refer to it. Read sections 3.2, 3.3 (source layout, MQTT formats, flash log), 4 and 5 before starting.

**This is plan 1 of 4.** It delivers working software on its own and answers the spec's risk 2 (does fog pass Δ = 2 once the shed is calibrated). The later plans are named at the end.

## Global Constraints

- `core/` includes only `<stdint.h>`, `<stddef.h>`, `<math.h>`, `<string.h>` and its own headers. No `malloc`, no `printf` family with floats, no file or OS calls.
- No double-precision arithmetic in `core/`: the RA6E2 FPU is single precision. Every literal has an `f` suffix, every maths call is the `f` variant (`atanf`, `expf`, `sqrtf`). Compile flags, exactly: `-std=c11 -O2 -fPIC -ffp-contract=off -Wall -Wextra -Werror -Wdouble-promotion -Wfloat-conversion`.
- Values cross the `core/` boundary as integers: temperature and RH × 100, THI × 10, ε and μ × 100. Conversion to integer is `lroundf`.
- Every controller duration is a sample count, never milliseconds: pulse 6 on / 24 off, forecast 30 one-minute means of 6 samples, probe wait 360, trough search 12.
- The shed model in `host/twin/` is written independently of `core/`. It must not import or call the controller's prediction (`psy_predict`), and `core/` contains no plant equations (spec 3.2, "the plant must not be the controller's own equation").
- Payloads in `proto.c` contain no commas and no quotes; fields are `key=value` separated by `;`.
- No invented data. Shed parameters come from the spec's parameter table. Weather comes only from fetched Open-Meteo files. The weeks are fixed before any run: Raichur (16.2012, 77.3245) and Chennai (13.08, 80.27), 1–7 May 2022; shoulder weeks Raichur 1–7 February 2022 and Chennai 1–7 January 2022.
- Every result file, table and figure carries the label `SIL: same C source on PC, shed simulated`. Nothing produced here may be described as measured.
- Do not tune the shed model to make CoolHerd look better. Calibration fits only `k_surf`, `k_mass`, spray rate and duty against the three published ranges; whatever the comparison then shows is reported.
- Time: `local_s = (t + tz_offset_s) % 86400`, `day = (t + tz_offset_s) / 86400`, `tz_offset_s = 19800` (IST).

## Review Focus

Failure modes the spec implies but would otherwise go untested. Each has a test in the task that owns the code.

1. **Time is not monotonic.** A power gap, a restarted simulation or a time sync makes `t` jump or go backwards. Expected: no crash, the forecast window is cleared, the log slot in progress is closed, pulse timing carries on by sample count. (Tasks 3, 8)
2. **Implausible or saturated air.** T outside −10…60 °C, RH above 100 %, RH below 5 %, or RH at 100 % where Stull's fit returns a wet bulb above the dry bulb. Expected: fail-safe for out-of-range values; for saturated air no NaN, no division by zero, predicted gain close to 0, ε and μ unchanged. (Tasks 2, 5)
3. **Malformed downlink lines.** Truncated, non-numeric, overflowing, over-long or unknown-key messages. Expected: rejected whole, nothing written out of bounds. (Task 9)
4. **Bad weather files.** A missing hour, an empty cell, or wind in km/h. Expected: the loader raises a clear error and no simulation runs. (Task 10)
5. **Midnight and time-zone boundaries.** The timer's clock windows, the THI-hours rollover and the night window that spans midnight, all in IST while `t` is UTC-based. Expected: boundaries fall on local time, to the sample. (Tasks 6, 7)

---

## File Structure

```
Makefile                         builds build/libcoolherd.so; `make test`
pytest.ini                       testpaths = host/tests
.gitignore                       build/  .venv/  results/  __pycache__/
core/include/coolherd.h          the whole public contract: constants, structs, prototypes
core/internal.h                  module state structs and cross-module prototypes
core/psychro.c                   THI, wet bulb, vapour pressure, fog prediction
core/forecast.c                  one-minute means, slope, daily profile, blend
core/zone.c                      thresholds and hysteresis
core/fogctl.c                    gate, pulse timer, ε and μ learning, probe pulse
core/welfare.c                   THI-hours, night recovery, yield advisory
core/baseline.c                  timer and thermostat controllers
core/logrec.c                    log record and block header packing
core/proto.c                     downlink parsing, uplink formatting
core/ctl.c                       ctl_init, ctl_set_config, ctl_step; wires the modules
host/coolherd_ffi.py             ctypes mirror of coolherd.h and a Controller class
host/twin/psychro.py             independent double-precision psychrometrics
host/twin/weather.py             Open-Meteo fetch, strict loader, interpolation
host/twin/plant.py               shed model, sensor model, adjusted THI
host/twin/sheds.py               CAL_SHED and DEMO_SHED parameter sets
host/twin/calibrate.py           fit against the published trial ranges
host/sil/run.py                  lock-step runner, trace rows, CSV
host/sil/metrics.py              the spec's section 5 metrics
host/sil/plots.py                figure helper that stamps the SIL label
host/sil/compare.py              controllers × weeks, sweeps, report
host/tests/util.py               shared test helpers
host/tests/test_*.py             one file per task
host/tests/fixtures/wx_small.csv three-hour weather fixture
data/weather/*.csv, README.md    fetched weather and its attribution
docs/results/                    generated reports and figures
```

---

### Task 1: Skeleton, build and ABI check

**Files:**
- Create: `.gitignore`, `Makefile`, `pytest.ini`, `core/include/coolherd.h`, `core/internal.h`, `core/ctl.c`, `host/__init__.py`, `host/coolherd_ffi.py`, `host/tests/__init__.py`, `host/tests/conftest.py`, `host/tests/util.py`, `host/tests/test_abi.py`

**Interfaces:**
- Produces: the header below, verbatim. Later tasks fill in behaviour; no task changes a struct layout without updating `host/coolherd_ffi.py` and this test.
- Produces (Python): `host.coolherd_ffi` exporting `lib`, the ctypes structures `Sample`, `Config`, `Out` with field names identical to the C structs, `config_default() -> Config`, and `class Controller` with `__init__(cfg: Config | None = None)`, `reset(cfg: Config | None = None)`, `set_config(cfg: Config)`, `step(n: int, t: int, t_c: int, rh_c: int, valid: bool = True) -> Out` (returns a copy).
- Produces (tests): `host/tests/util.py` with `MIDNIGHT = 1651343400` (2022-05-01 00:00 IST), `at(h, m=0, s=0) -> int`, `feed(ctl, t0, samples) -> list[Out]` where each sample is `(t_c, rh_c)` or `(t_c, rh_c, valid)` and samples are 10 s apart with `n` counting from 0, and `hold(ctl, t0, t_c, rh_c, count) -> list[Out]`.

```c
/* core/include/coolherd.h */
#ifndef COOLHERD_H
#define COOLHERD_H
#include <stdint.h>

#define CH_SAMPLE_PERIOD_S  10u
#define CH_PULSE_ON         6u     /* samples */
#define CH_PULSE_OFF        24u
#define CH_SETTLE           12u    /* samples from pulse start searched for the trough */
#define CH_DRIFT_WIN        6u     /* samples before a pulse used to estimate drift */
#define CH_FC_MEANS         30u    /* one-minute means kept */
#define CH_SAMPLES_PER_MIN  6u
#define CH_FC_HORIZON_MIN   30u
#define CH_PROBE_WAIT       360u
#define CH_SLOT_S           900u
#define CH_GAP_S            120u   /* a forward jump above this, or any backward step, is a discontinuity */
#define CH_STATE_BYTES      512u

enum { CH_CTL_COOLHERD = 0, CH_CTL_TIMER = 1, CH_CTL_THERMO = 2, CH_CTL_THI = 3 };
enum { CH_WHY_NONE = 0, CH_WHY_FOGGING = 1, CH_WHY_BLOCKED = 2, CH_WHY_OFF_PHASE = 3,
       CH_WHY_PROBE = 4, CH_WHY_FAILSAFE = 5, CH_WHY_PRECOOL = 6 };
enum { CH_EVT_ZONE = 1 << 0, CH_EVT_FOG_BLOCKED = 1 << 1, CH_EVT_HEAT_SEVERE = 1 << 2,
       CH_EVT_SENSOR_FAULT = 1 << 3, CH_EVT_FAILSAFE_ON = 1 << 4,
       CH_EVT_NIGHT_NO_RECOVERY = 1 << 5, CH_EVT_YIELD_ADVISORY = 1 << 6 };

typedef struct {
    uint32_t n;        /* sequence number */
    uint32_t t;        /* epoch seconds */
    int16_t  t_c;      /* degC x100 */
    uint16_t rh_c;     /* %RH x100 */
    uint8_t  valid;    /* 0 = sensor fault */
} ch_sample_t;

typedef struct {
    uint8_t  ctl;            /* CH_CTL_*            default CH_CTL_COOLHERD */
    uint8_t  learn;          /* update eps and mu   default 1 */
    uint8_t  use_forecast;   /* pre-cooling         default 1 */
    uint8_t  reserved;
    int16_t  thr_d[3];       /* THI x10             default 720, 780, 840 */
    int16_t  hyst_d;         /*                     default 10 */
    int16_t  delta_d;        /* zone 2 gate         default 20 */
    int16_t  delta_max_d;    /* zone 3 gate         default 10 */
    uint16_t eps0_c;         /* start value x100    default 50 */
    uint16_t mu0_c;          /* start value x100    default 100 */
    uint16_t severe_thih_d;  /* THI-hours x10       default 1000 */
    int32_t  tz_offset_s;    /*                     default 19800 */
} ch_config_t;

typedef struct {
    uint32_t n;
    uint32_t log_slot;       /* valid when log_ready */
    uint32_t log_record;     /* valid when log_ready */
    uint32_t advisory_day;   /* local day index of the expected yield drop; valid with CH_EVT_YIELD_ADVISORY */
    int16_t  thi_d, tw_c, thp_d, fc_d, gain_d;
    uint16_t eps_c, mu_c, events, thih_today_d;
    uint8_t  zone, why, fan, fog, fault, alert, log_ready, reserved;
} ch_out_t;

typedef struct { uint32_t w[CH_STATE_BYTES / 4u]; } ch_state_t;   /* opaque storage */

void     ctl_config_default(ch_config_t *cfg);
uint32_t ctl_state_size(void);                     /* sizeof(ch_state_t) */
void     ctl_abi_sizes(uint16_t out[3]);           /* sizeof sample, config, out */
void     ctl_init(ch_state_t *st, const ch_config_t *cfg);        /* full reset */
void     ctl_set_config(ch_state_t *st, const ch_config_t *cfg);  /* keeps learned state */
void     ctl_step(ch_state_t *st, const ch_sample_t *s, ch_out_t *out);
#endif
```

- [ ] **Step 1: Create the repository and environment**

```bash
git init
uv venv .venv
uv pip install --python .venv/bin/python pytest matplotlib
```

Expected: `.venv/bin/pytest --version` prints a version. If matplotlib has no wheel for the default Python, recreate with `uv venv --python 3.13 .venv`.

- [ ] **Step 2: Write the failing test** in `host/tests/test_abi.py`

```python
import ctypes
from host import coolherd_ffi as ch

def test_struct_sizes_match_c():
    sizes = (ctypes.c_uint16 * 3)()
    ch.lib.ctl_abi_sizes(sizes)
    assert list(sizes) == [ctypes.sizeof(ch.Sample), ctypes.sizeof(ch.Config), ctypes.sizeof(ch.Out)]

def test_state_fits_declared_storage():
    assert ch.lib.ctl_state_size() == 512

def test_defaults():
    c = ch.config_default()
    assert (c.ctl, c.learn, c.use_forecast) == (0, 1, 1)
    assert list(c.thr_d) == [720, 780, 840]
    assert (c.hyst_d, c.delta_d, c.delta_max_d) == (10, 20, 10)
    assert (c.eps0_c, c.mu0_c, c.severe_thih_d, c.tz_offset_s) == (50, 100, 1000, 19800)
```

- [ ] **Step 3: Run it.** `.venv/bin/pytest host/tests/test_abi.py -q` — expected: FAIL (no library).

- [ ] **Step 4: Implement.** `Makefile` with targets `lib` (all `core/*.c` into `build/libcoolherd.so` with the flags from Global Constraints and `-Icore/include -lm`) and `test` (`lib`, then `.venv/bin/pytest -q`). `host/tests/conftest.py` runs `make -s lib` once per session and fails the session if it returns non-zero. `core/ctl.c` implements the six prototypes; `ctl_step` for now only copies `n`. In `core/internal.h` define `struct ch_impl` (the real state) and in `ctl.c` add `_Static_assert(sizeof(struct ch_impl) <= sizeof(ch_state_t), "state too big")`.

- [ ] **Step 5: Run it.** `make test` — expected: 3 passed.

- [ ] **Step 6: Commit.** `git add -A && git commit -m "build: core library skeleton, ctypes binding, ABI test"`

---

### Task 2: Psychrometrics and the fail-safe path

**Files:**
- Create: `core/psychro.c`, `host/twin/__init__.py`, `host/twin/psychro.py`, `host/tests/test_psychro.py`
- Modify: `core/include/coolherd.h` (add prototypes), `core/ctl.c`, `host/coolherd_ffi.py`

**Interfaces:**
- Produces (C, public):
  - `float psy_es(float t);` saturation vapour pressure, kPa: `0.61094f * expf(17.625f * t / (t + 243.04f))`
  - `float psy_thi(float t, float rh);` NRC form, spec 3.2
  - `float psy_tw(float t, float rh);` Stull 2011, spec 3.2, with `rh` clamped to 5…99 first
  - `typedef struct { float t2, rh2, thi2, gain; } psy_pred_t;`
  - `void psy_predict(float t, float rh, float eps, float mu, psy_pred_t *out);` spec 3.2 "Controller's fog prediction", with `D = max(0, t − Tw)` and `gamma = 0.06707715f`
- Produces (Python, independent, double precision): `P_KPA = 101.325`, `GAMMA = 0.000662 * P_KPA`, `es(t)`, `thi(t, rh)`, `tw(t, rh)`, `w_from(t, rh)`, `rh_from(t, w)` (capped at 100), `tw_iter(t, rh, p_kpa)` which solves `e = es(Tw) − 0.000662·p·(t − Tw)` for Tw by bisection.
- `ctl_step` now fills `thi_d`, `tw_c`, `thp_d`, `gain_d`, `eps_c`, `mu_c` (from `eps0_c`, `mu0_c`) and implements the fail-safe.

Fail-safe rule: a sample is bad if `valid == 0`, or `t_c < -1000`, or `t_c > 6000`, or `rh_c > 10000`. On a bad sample: `fan = 1`, `fog = 0`, `why = CH_WHY_FAILSAFE`, `fault = 1`; `thi_d`, `tw_c`, `thp_d`, `fc_d` repeat the last good values; no module state is updated; a pulse in progress is cancelled. `CH_EVT_SENSOR_FAULT | CH_EVT_FAILSAFE_ON` is raised on the first bad sample of a run of bad samples only. This applies to every controller.

- [ ] **Step 1: Write the failing tests**

```python
import math, ctypes, pytest
from host import coolherd_ffi as ch
from host.twin import psychro as py
from host.tests.util import at, hold, feed

REF = [  # t, rh, thi, tw
    (25.0, 50.0, 71.775, 17.998), (40.0, 20.0, 83.760, 22.704),
    (33.0, 80.0, 87.726, 30.010), (28.0, 90.0, 81.058, 26.650),
    (20.0, 50.0, 65.250, 13.699),   # Stull's own worked example: 13.7
]

@pytest.mark.parametrize("t,rh,thi,tw", REF)
def test_thi_and_wet_bulb(t, rh, thi, tw):
    assert ch.lib.psy_thi(t, rh) == pytest.approx(thi, abs=0.01)
    assert ch.lib.psy_tw(t, rh) == pytest.approx(tw, abs=0.01)
    assert py.thi(t, rh) == pytest.approx(thi, abs=0.001)
    assert py.tw(t, rh) == pytest.approx(tw, abs=0.001)

def test_es():
    assert ch.lib.psy_es(20.0) == pytest.approx(2.3334, abs=0.001)
    assert ch.lib.psy_es(40.0) == pytest.approx(7.3747, abs=0.001)

PRED = [  # t, rh, eps, mu, t2, rh2, thi2, gain
    (40.0, 20.0, 0.6, 1.0, 29.622, 52.37, 78.163, 5.597),
    (33.0, 80.0, 0.6, 1.0, 31.206, 91.20, 86.710, 1.016),
    (39.8, 19.0, 0.5, 1.0, 31.002, 44.05, 78.632, 4.675),
    (39.8, 19.0, 0.5, 2.4, 31.002, 62.46, 81.651, 1.657),   # the field trial's moisture factor
]

@pytest.mark.parametrize("t,rh,eps,mu,t2,rh2,thi2,gain", PRED)
def test_fog_prediction(t, rh, eps, mu, t2, rh2, thi2, gain):
    p = ch.Pred(); ch.lib.psy_predict(t, rh, eps, mu, ctypes.byref(p))
    assert (p.t2, p.rh2, p.thi2, p.gain) == pytest.approx((t2, rh2, thi2, gain), abs=0.03)

def test_zero_effectiveness_returns_the_measured_air():
    p = ch.Pred(); ch.lib.psy_predict(40.0, 20.0, 0.0, 1.0, ctypes.byref(p))
    assert (p.t2, p.rh2, p.gain) == pytest.approx((40.0, 20.0, 0.0), abs=1e-4)

def test_saturated_air_is_safe():           # Review Focus 2
    p = ch.Pred(); ch.lib.psy_predict(30.0, 100.0, 0.5, 1.0, ctypes.byref(p))
    assert all(math.isfinite(v) for v in (p.t2, p.rh2, p.thi2, p.gain))
    assert 29.9 <= p.t2 <= 30.0 and p.rh2 <= 100.0 and abs(p.gain) < 0.2   # wet bulb with RH clamped to 99 is 29.94
    assert ch.lib.psy_tw(30.0, 100.0) <= 30.0
    assert ch.lib.psy_tw(30.0, 0.0) == pytest.approx(10.772, abs=0.01)        # RH clamped to 5

def test_step_reports_psychrometrics():
    o = hold(ch.Controller(), at(12), 4000, 2000, 1)[0]
    assert o.thi_d == 838 and abs(o.tw_c - 2270) <= 1
    assert abs(o.thp_d - 792) <= 1 and o.gain_d in (45, 46)
    assert (o.eps_c, o.mu_c, o.fault) == (50, 100, 0)

@pytest.mark.parametrize("bad", [(4000, 2000, False), (-1001, 5000, True), (6001, 5000, True), (3000, 10001, True)])
def test_fail_safe_on_bad_sample(bad):      # Review Focus 2
    c = ch.Controller()
    good = hold(c, at(12), 2000, 5000, 3)[-1]
    outs = feed(c, at(12, 0, 30), [bad, bad])
    for o in outs:
        assert (o.fan, o.fog, o.why, o.fault) == (1, 0, ch.WHY_FAILSAFE, 1)
        assert o.thi_d == good.thi_d
    both = ch.EVT_SENSOR_FAULT | ch.EVT_FAILSAFE_ON
    assert outs[0].events & both == both and outs[1].events & both == 0
```

- [ ] **Step 2: Run.** `.venv/bin/pytest host/tests/test_psychro.py -q` — expected: FAIL, `psy_thi` undefined.
- [ ] **Step 3: Implement** `core/psychro.c`, `host/twin/psychro.py`, the `Pred` structure and `argtypes`/`restype` for the four functions in `host/coolherd_ffi.py` (all floats are `c_float`), the constants `WHY_*` and `EVT_*`, and the two `ctl_step` behaviours above.
- [ ] **Step 4: Run.** `make test` — expected: all passed.
- [ ] **Step 5: Commit.** `git commit -am "feat(core): psychrometrics, fog prediction with mu, fail-safe"`

---

### Task 3: Forecast

**Files:**
- Create: `core/forecast.c`, `host/tests/test_forecast.py`
- Modify: `core/internal.h`, `core/ctl.c`

**Interfaces:**
- Produces (internal): `void fc_init(ch_fc_t *fc);`, `void fc_reset_window(ch_fc_t *fc);`, `void fc_push(ch_fc_t *fc, float thi, uint32_t local_s, uint32_t day);`, `float fc_forecast(const ch_fc_t *fc, float thi_now, uint32_t local_s);`
- `ctl_step` fills `fc_d` every good sample, for every controller.

Rules (spec section 4, "Forecast" and "Daily profile"):
- Six pushes close a one-minute mean; the last 30 means are kept.
- Slope is the least-squares slope of the stored means against their minute index, in THI per minute. With fewer than 3 means the slope is 0.
- Daily profile: 24 hourly means. When the clock hour changes, the hour just finished updates its entry if it received at least 180 samples: first value is taken as is, later ones by `p += 0.3f * (mean − p)`. A day counts as complete when all 24 of its hours updated; `prof_days` counts complete days.
- Profile value at a time of day is linear interpolation between hour centres (hh:30), wrapping at midnight.
- `forecast = thi_now + w·slope·30 + (1 − w)·(profile(local_s + 1800) − profile(local_s))`, with `w = 1` while `prof_days < 2`, else `0.5`.
- Discontinuity (Review Focus 1): if a sample's `t` is less than the previous good sample's `t`, or more than `CH_GAP_S` ahead of it, `ctl_step` calls `fc_reset_window` before pushing. That clears the one-minute means and the partial minute and hour; the daily profile is kept.

- [ ] **Step 1: Write the failing tests**

```python
from host import coolherd_ffi as ch
from host.tests.util import at, hold, feed

def test_no_history_means_forecast_equals_now():
    o = hold(ch.Controller(), at(9), 2500, 5000, 12)[-1]      # two minutes
    assert o.fc_d == o.thi_d

def test_steady_air_forecasts_itself():
    o = hold(ch.Controller(), at(9), 2500, 5000, 240)[-1]     # forty minutes
    assert abs(o.fc_d - o.thi_d) <= 1

def test_ramp_is_extrapolated_thirty_minutes():
    # +0.01 degC per sample at 50 %RH is +0.0783 THI per minute, +2.35 over 30 minutes
    outs = feed(ch.Controller(), at(9), [(2500 + k, 5000) for k in range(210)])
    assert 21 <= outs[-1].fc_d - outs[-1].thi_d <= 26

def test_time_jump_clears_the_window():                        # Review Focus 1
    c = ch.Controller()
    feed(c, at(9), [(2500 + k, 5000) for k in range(210)])
    o = hold(c, at(15), 2710, 5000, 1)[0]                      # six hours later
    assert o.fc_d == o.thi_d
    o = hold(c, at(8), 2710, 5000, 1)[0]                       # backwards
    assert o.fc_d == o.thi_d

def test_daily_profile_adds_the_expected_rise():
    # every day: 25.00 degC until noon (THI 71.8), 35.00 degC after (THI 84.8), 50 %RH
    c = ch.Controller()
    day = [(2500 if k < 4320 else 3500, 5000) for k in range(8640)]
    d1 = feed(c, at(0), day)
    assert d1[4229].fc_d == d1[4229].thi_d                     # day 1, 11:45: no profile yet
    feed(c, at(24), day)
    d3 = feed(c, at(48), day[:4230])
    # day 3, 11:45: slope 0, profile rises by half of 13.05 over the next 30 minutes, weight 0.5
    assert 30 <= d3[-1].fc_d - d3[-1].thi_d <= 36
```

- [ ] **Step 2: Run.** `.venv/bin/pytest host/tests/test_forecast.py -q` — expected: FAIL on `fc_d`.
- [ ] **Step 3: Implement** `core/forecast.c` and the calls in `ctl_step`.
- [ ] **Step 4: Run.** `make test` — expected: all passed.
- [ ] **Step 5: Commit.** `git commit -am "feat(core): 30-minute forecast with learned daily profile"`

---

### Task 4: Zones, hysteresis and pre-cooling

**Files:**
- Create: `core/zone.c`, `host/tests/test_zone.py`
- Modify: `core/include/coolherd.h`, `core/ctl.c`, `host/coolherd_ffi.py`

**Interfaces:**
- Produces (C, public): `uint8_t zone_next(uint8_t zone, float thi_up, float thi_now, const ch_config_t *cfg);`
- `ctl_step` (controllers `CH_CTL_COOLHERD` and `CH_CTL_THI`) fills `zone`, `fan`, `alert`, and raises `CH_EVT_ZONE` and `CH_EVT_HEAT_SEVERE`.

Rules (spec section 4, "Zones and actions", "Hysteresis", "Pre-cooling"):
- Zone *z* (1…3) has enter level `thr_d[z−1]/10 + hyst_d/10` and leave level `thr_d[z−1]/10 − hyst_d/10`.
- Up: the new zone is the highest *z* whose enter level is ≤ `thi_up`, if that is above the current zone.
- Down: otherwise, drop one zone at a time while `thi_now` is below the current zone's leave level **and** `thi_up` is below its enter level.
- `thi_up = max(thi, forecast)` for `CH_CTL_COOLHERD` with `use_forecast = 1`; otherwise `thi_up = thi`. `CH_CTL_THI` never uses the forecast.
- `fan = zone ≥ 1`, `alert = zone == 3`. `CH_EVT_ZONE` on any change; `CH_EVT_HEAT_SEVERE` on entering zone 3.
- Pre-cool flag: set when an up-transition happens while `thi_now` is below the new zone's enter level; cleared when `thi_now` reaches that level or the zone changes. While it is set and the fog code would be `CH_WHY_NONE`, `why = CH_WHY_PRECOOL`.

- [ ] **Step 1: Write the failing tests**

```python
import pytest
from host import coolherd_ffi as ch
from host.tests.util import at, hold, feed

CASES = [  # zone, thi_up, thi_now, expected
    (0, 72.9, 72.9, 0), (0, 73.0, 73.0, 1), (1, 71.0, 71.0, 1), (1, 70.9, 70.9, 0),
    (0, 79.0, 79.0, 2), (0, 85.0, 85.0, 3), (3, 83.0, 83.0, 3), (3, 82.9, 82.9, 2),
    (2, 76.9, 76.9, 1), (3, 60.0, 60.0, 0),
    (0, 73.5, 70.0, 1),      # entered on the forecast alone
    (1, 73.5, 70.0, 1),      # held by the forecast
    (1, 72.5, 70.0, 0),      # forecast no longer asks, air is below the leave level
]

@pytest.mark.parametrize("zone,up,now,want", CASES)
def test_zone_next(zone, up, now, want):
    cfg = ch.config_default()
    assert ch.lib.zone_next(zone, up, now, cfg) == want

def test_fans_follow_zone_with_hysteresis():
    c = ch.Controller()
    assert hold(c, at(9), 2500, 5000, 1)[0].fan == 0                 # THI 71.8
    o = hold(c, at(9, 0, 10), 2600, 5000, 1)[0]                      # THI 73.1
    assert (o.zone, o.fan) == (1, 1) and o.events & ch.EVT_ZONE
    assert hold(c, at(9, 0, 20), 2500, 5000, 1)[0].fan == 1          # 71.8 is not below 71
    assert hold(c, at(9, 0, 30), 2400, 5000, 1)[0].fan == 0          # THI 70.5

def test_severe_zone_raises_alert_once():
    outs = hold(ch.Controller(), at(13), 3600, 5000, 3)               # THI 86.1
    assert (outs[0].zone, outs[0].alert) == (3, 1)
    assert outs[0].events & ch.EVT_HEAT_SEVERE and not outs[1].events & ch.EVT_HEAT_SEVERE

def test_forecast_enters_the_zone_early_and_can_be_switched_off():
    ramp = [(2500 + k, 5000) for k in range(60)]                      # ends at THI 72.5, forecast above 73
    on = feed(ch.Controller(), at(9), ramp)[-1]
    assert (on.zone, on.fan, on.why) == (1, 1, ch.WHY_PRECOOL)
    cfg = ch.config_default(); cfg.use_forecast = 0
    off = feed(ch.Controller(cfg), at(9), ramp)[-1]
    assert (off.zone, off.fan) == (0, 0)
```

- [ ] **Step 2: Run.** `.venv/bin/pytest host/tests/test_zone.py -q` — expected: FAIL, `zone_next` undefined.
- [ ] **Step 3: Implement** `core/zone.c` and the wiring.
- [ ] **Step 4: Run.** `make test` — expected: all passed.
- [ ] **Step 5: Commit.** `git commit -am "feat(core): zones with hysteresis and forecast pre-cooling"`

---

### Task 5: Fog gate, pulse timer, ε and μ learning, probe pulse

**Files:**
- Create: `core/fogctl.c`, `host/tests/test_fog.py`
- Modify: `core/internal.h`, `core/ctl.c`

**Interfaces:**
- Consumes: `psy_predict`, `psy_tw`, `psy_es` (Task 2); `zone` from Task 4.
- Produces (internal): `void fog_init(ch_fog_t *f, const ch_config_t *cfg);`, `void fog_cancel(ch_fog_t *f);`, `void fog_step(ch_fog_t *f, uint8_t zone, float t, float rh, uint8_t gate, const ch_config_t *cfg, fog_res_t *res);` where `fog_res_t` carries `fog`, `why`, `thp`, `gain`, `blocked_event`, `pulse_started`.
- `ctl_step` fills `fog`, `why`, `thp_d`, `gain_d`, `eps_c`, `mu_c` and raises `CH_EVT_FOG_BLOCKED`.

Rules (spec section 3.2 prediction, section 4 rows "ε learning", "μ learning", "Probe pulse", "Zones and actions"):
- `thp` and `gain` are computed every sample from the current ε and μ.
- Fog is considered only in zone 2 or 3. In zone 0 or 1 the pulse cycle is cancelled at once, `fog = 0`, fog code `CH_WHY_NONE`.
- When no cycle is running, each sample asks the gate: required gain is `delta_d/10` in zone 2 and `delta_max_d/10` in zone 3. If `gain ≥ required`, a pulse starts: `fog = 1` for `CH_PULSE_ON` samples (`CH_WHY_FOGGING`), then `fog = 0` for `CH_PULSE_OFF` samples (`CH_WHY_OFF_PHASE`), then the gate is asked again. If not, `fog = 0`, `CH_WHY_BLOCKED`.
- `gate = 0` (controller `CH_CTL_THI`) skips the gain test: a pulse always starts.
- `blocked_event` is set only on the sample where the state changes to blocked.
- Learning, only when `cfg->learn`: at pulse start record `T0`, `Tw0`, `e0` and the drift per sample of T and of e, each computed as `(value at pulse start − value CH_DRIFT_WIN samples earlier) / CH_DRIFT_WIN`, or 0 if fewer than `CH_DRIFT_WIN` earlier good samples exist. A discontinuity in `t` (Task 3) clears that history. Over samples k = 0…`CH_SETTLE` from pulse start, track the lowest T and the vapour pressure at that sample, with its k. At k = `CH_SETTLE`:
  - `fall = T0 + driftT·k_min − T_min`
  - if `T0 − Tw0 ≥ 2.0`: `eps_obs = fall / (T0 − Tw0)`; `eps += 0.25·(eps_obs − eps)`; clamp to 0.05…0.95
  - if `fall ≥ 0.5`: `mu_obs = (e_min − e0 − driftE·k_min) / (gamma·fall)`; `mu += 0.25·(mu_obs − mu)`; clamp to 1.0…4.0
- Probe, only when `cfg->learn`: after `CH_PROBE_WAIT` consecutive blocked samples, if `T − Tw ≥ 3.0`, the next sample starts one pulse with `CH_WHY_PROBE` during its on-phase. The blocked counter restarts.
- A cancelled pulse (zone drop or fail-safe) teaches nothing.

- [ ] **Step 1: Write the failing tests**

```python
import pytest
from host import coolherd_ffi as ch
from host.twin import psychro as py
from host.tests.util import at, hold, feed

def cfg(**kw):
    c = ch.config_default()
    for k, v in kw.items(): setattr(c, k, v)
    return c

def test_dry_air_is_fogged_in_pulses():
    outs = hold(ch.Controller(cfg(learn=0)), at(13), 4000, 2000, 90)   # THI 83.8, zone 2, gain 4.6
    assert [o.fog for o in outs] == [1 if k % 30 < 6 else 0 for k in range(90)]
    assert outs[0].why == ch.WHY_FOGGING and outs[6].why == ch.WHY_OFF_PHASE

def test_humid_air_is_refused_and_reported_once():
    outs = hold(ch.Controller(cfg(learn=0)), at(13), 3300, 8000, 90)   # THI 87.7, zone 3, gain 0.8 < 1.0
    assert all(o.fog == 0 and o.why == ch.WHY_BLOCKED and o.fan == 1 for o in outs)
    assert outs[0].gain_d in (8, 9)
    assert [bool(o.events & ch.EVT_FOG_BLOCKED) for o in outs[:3]] == [True, False, False]

def test_thi_only_controller_fogs_humid_air_anyway():
    outs = hold(ch.Controller(cfg(ctl=ch.CTL_THI, learn=0)), at(13), 3300, 8000, 60)
    assert [o.fog for o in outs] == [1 if k % 30 < 6 else 0 for k in range(60)]

def trough(depth, mu, t0=40.0, rh0=20.0, drift=0.0):
    """13 samples from pulse start: T falls `depth` by k=6 and recovers by k=12."""
    e0 = rh0 / 100 * py.es(t0)
    out = []
    for k in range(13):
        resp = depth * (k / 6 if k <= 6 else (12 - k) / 6)
        t = t0 + drift * k - resp
        e = e0 + mu * py.GAMMA * resp
        out.append((round(t * 100), round(100 * e / py.es(t) * 100)))
    return out

def test_epsilon_and_mu_are_learned_from_one_pulse():
    o = feed(ch.Controller(), at(13), trough(5.0, 2.0))[-1]
    # eps_obs = 5 / (40 - 22.704) = 0.289 -> 0.5 + 0.25*(0.289 - 0.5) = 0.447 ; mu_obs = 2 -> 1.25
    assert abs(o.eps_c - 45) <= 1 and abs(o.mu_c - 125) <= 4

def test_drift_before_the_pulse_is_removed():
    c = ch.Controller(cfg(delta_d=400))                                # gate held shut while the air warms
    feed(c, at(13), [(round((39.7 + 0.05 * k) * 100), 2000) for k in range(6)])   # +0.05 degC per sample
    c.set_config(cfg())                                                # gate opens; learned state is kept
    o = feed(c, at(13, 1, 0), trough(5.0, 1.0, t0=40.0, drift=0.05))[-1]
    assert abs(o.eps_c - 45) <= 2                                      # same 5 degC response, drift removed

def test_learning_without_a_response_decays_epsilon_until_fog_is_refused():
    # the reason learning is frozen in REAL mode on the kit: no fogger, no response
    outs = hold(ch.Controller(), at(13), 4000, 2000, 100)
    assert [outs[k].fog for k in (0, 30, 60)] == [1, 1, 1]
    assert outs[90].fog == 0 and outs[90].why == ch.WHY_BLOCKED        # gain 1.85 < 2.0
    assert abs(outs[90].eps_c - 21) <= 1 and outs[90].mu_c == 100

def test_probe_pulse_after_a_long_refusal():
    outs = hold(ch.Controller(cfg(eps0_c=5)), at(10), 4000, 2000, 370)  # gain 0.44, depression 17.3
    assert all(o.fog == 0 for o in outs[:360])
    assert [o.fog for o in outs[360:367]] == [1] * 6 + [0] and outs[360].why == ch.WHY_PROBE
    quiet = hold(ch.Controller(cfg(eps0_c=5, learn=0)), at(10), 4000, 2000, 800)
    assert not any(o.fog for o in quiet)

def test_zone_drop_cancels_the_pulse():
    c = ch.Controller(cfg(learn=0))
    assert hold(c, at(13), 4000, 2000, 3)[-1].fog == 1
    assert hold(c, at(13, 0, 30), 2000, 5000, 1)[0].fog == 0

def test_saturated_air_never_divides_by_zero():                         # Review Focus 2
    outs = hold(ch.Controller(), at(13), 3300, 10000, 80)               # THI 91.4, zone 3
    assert all(o.fog == 0 and o.eps_c == 50 and o.mu_c == 100 for o in outs)
```

- [ ] **Step 2: Run.** `.venv/bin/pytest host/tests/test_fog.py -q` — expected: FAIL on `fog`.
- [ ] **Step 3: Implement** `core/fogctl.c` and the wiring. `ctl_set_config` must leave ε, μ and the pulse cycle untouched.
- [ ] **Step 4: Run.** `make test` — expected: all passed.
- [ ] **Step 5: Commit.** `git commit -am "feat(core): physics gate, pulse timer, eps/mu learning, probe pulse"`

---

### Task 6: Welfare analytics

**Files:**
- Create: `core/welfare.c`, `host/tests/test_welfare.py`
- Modify: `core/internal.h`, `core/ctl.c`

**Interfaces:**
- Produces (internal): `void wel_init(ch_wel_t *w);`, `uint16_t wel_step(ch_wel_t *w, float thi, uint32_t local_s, uint32_t day, const ch_config_t *cfg, uint32_t *advisory_day);` returning event bits.
- `ctl_step` fills `thih_today_d`, `advisory_day`, and raises `CH_EVT_NIGHT_NO_RECOVERY`, `CH_EVT_YIELD_ADVISORY`. Runs for every controller.

Rules (spec section 4):
- THI-hours today: sum over good samples of `max(thi − thr_d[0]/10, 0) × 10 / 3600`. Reset to 0 on the first sample of a new local day.
- Hourly means over clock hours. Day mean: the mean of all samples with local hour 6…19. Night minimum: the lowest hourly mean among hours 20…23 of one day and 0…5 of the next.
- On the first sample with local hour 6: if a full night and the preceding day mean are available and `night_min > day_mean − 5.0`, raise `CH_EVT_NIGHT_NO_RECOVERY`.
- Severe day: THI-hours ≥ `severe_thih_d/10`, or at least 720 samples that day with `thi ≥ thr_d[2]/10`. On the first sample of the next local day, raise `CH_EVT_YIELD_ADVISORY` with `advisory_day = finished_day + 3`.

- [ ] **Step 1: Write the failing tests**

```python
from host import coolherd_ffi as ch
from host.tests.util import at, hold, MIDNIGHT

DAY0 = (MIDNIGHT + 19800) // 86400

def test_thi_hours_accumulate_and_reset_at_local_midnight():   # Review Focus 5
    c = ch.Controller()
    o = hold(c, at(22), 2600, 5000, 360)[-1]                    # one hour at THI 73.08
    assert 10 <= o.thih_today_d <= 12                            # 1.08 THI-hours
    o = hold(c, at(23), 2600, 5000, 361)[-1]                    # runs to 00:00:00 next day
    assert o.thih_today_d <= 1

def run_day_and_night(day_tc, night_tc):
    c = ch.Controller()
    hold(c, at(6), day_tc, 5000, 14 * 360)                       # 06:00-20:00
    return hold(c, at(20), night_tc, 5000, 10 * 360 + 1)         # 20:00 to 06:00:00 next day

def test_warm_night_is_reported_at_six():
    outs = run_day_and_night(3100, 3000)                         # day THI 79.6, night 78.3
    flags = [bool(o.events & ch.EVT_NIGHT_NO_RECOVERY) for o in outs]
    assert flags[-1] and not any(flags[:-1])

def test_cool_night_is_not_reported():
    outs = run_day_and_night(3100, 2500)                         # night THI 71.8, 7.8 below
    assert not any(o.events & ch.EVT_NIGHT_NO_RECOVERY for o in outs)

def test_severe_day_raises_advisory_for_three_days_later():
    c = ch.Controller()
    hold(c, at(12), 3600, 5000, 721)                             # THI 86.1 for just over two hours
    outs = hold(c, at(14, 0, 10), 2000, 5000, 3600)              # cool until 00:00:00
    hits = [o for o in outs if o.events & ch.EVT_YIELD_ADVISORY]
    assert len(hits) == 1 and hits[0] is not outs[0] and hits[0].advisory_day == DAY0 + 3

def test_mild_day_raises_no_advisory():
    c = ch.Controller()
    outs = hold(c, at(12), 2600, 5000, 12 * 360 + 1)
    assert not any(o.events & ch.EVT_YIELD_ADVISORY for o in outs)
```

- [ ] **Step 2: Run.** `.venv/bin/pytest host/tests/test_welfare.py -q` — expected: FAIL on `thih_today_d`.
- [ ] **Step 3: Implement** `core/welfare.c` and the wiring.
- [ ] **Step 4: Run.** `make test` — expected: all passed.
- [ ] **Step 5: Commit.** `git commit -am "feat(core): THI-hours, night recovery, yield advisory"`

---

### Task 7: Baseline controllers

**Files:**
- Create: `core/baseline.c`, `host/tests/test_baseline.py`
- Modify: `core/internal.h`, `core/ctl.c`

**Interfaces:**
- Produces (internal): `void base_timer(uint32_t local_s, uint8_t *fan, uint8_t *fog);` (stateless) and `void base_thermo_step(ch_thermo_t *s, float t, uint8_t *fan, uint8_t *fog);`
- `ctl_step` selects by `cfg->ctl`. For `CH_CTL_TIMER` and `CH_CTL_THERMO`, `zone` is still reported from `zone_next(…, thi, thi, …)` for the record but drives nothing; `why` is `CH_WHY_FOGGING` when `fog`, else `CH_WHY_NONE`. Psychrometrics, forecast, welfare, log and fail-safe run for all four controllers.

Rules (spec section 4):
- Timer: `fan` when 09:00:00 ≤ local < 19:00:00. `fog` when 11:00:00 ≤ local < 17:00:00 and `((local_s − 39600) / 10) % 30 < 6`.
- Thermostat: fan turns on at `t ≥ 27.0`, off at `t < 26.0`. Fog is enabled at `t ≥ 32.0`, disabled at `t < 31.0`; while enabled it cycles 6 samples on, 24 off, starting with on at the sample it becomes enabled.

- [ ] **Step 1: Write the failing tests**

```python
from host import coolherd_ffi as ch
from host.tests.util import at, hold, feed

def timer():
    c = ch.config_default(); c.ctl = ch.CTL_TIMER; return ch.Controller(c)

def thermo():
    c = ch.config_default(); c.ctl = ch.CTL_THERMO; return ch.Controller(c)

def test_timer_follows_the_local_clock_not_the_air():          # Review Focus 5
    c = timer()
    assert [o.fan for o in hold(c, at(8, 59, 50), 2000, 5000, 2)] == [0, 1]
    assert [o.fan for o in hold(c, at(18, 59, 50), 2000, 5000, 2)] == [1, 0]
    fog = [o.fog for o in hold(c, at(10, 59, 50), 2000, 5000, 32)]
    assert fog == [0] + [1] * 6 + [0] * 24 + [1]
    assert [o.fog for o in hold(c, at(16, 59, 50), 2000, 5000, 3)][1:] == [0, 0]

def test_timer_fogs_humid_air():
    assert hold(timer(), at(11), 3300, 9500, 1)[0].fog == 1

def test_thermostat_hysteresis_and_pulses():
    c = thermo()
    seq = [(2690, 5000), (2700, 5000), (2610, 5000), (2590, 5000)]
    assert [o.fan for o in feed(c, at(10), seq)] == [0, 1, 1, 0]
    outs = hold(c, at(12), 3200, 5000, 31)
    assert [o.fog for o in outs] == [1] * 6 + [0] * 24 + [1]
    assert hold(c, at(13), 3090, 5000, 1)[0].fog == 0

def test_thermostat_ignores_humid_warm_nights():
    o = hold(thermo(), at(2), 2590, 9500, 5)[-1]                 # THI 78.1, below 27 degC
    assert (o.fan, o.fog) == (0, 0) and o.thi_d > 770

def test_fail_safe_overrides_every_controller():
    for make in (timer, thermo):
        o = feed(make(), at(3), [(2000, 5000, False)])[0]
        assert (o.fan, o.fog, o.why) == (1, 0, ch.WHY_FAILSAFE)
```

- [ ] **Step 2: Run.** `.venv/bin/pytest host/tests/test_baseline.py -q` — expected: FAIL.
- [ ] **Step 3: Implement** `core/baseline.c` and the controller switch in `ctl_step`.
- [ ] **Step 4: Run.** `make test` — expected: all passed.
- [ ] **Step 5: Commit.** `git commit -am "feat(core): timer and thermostat baselines"`

---

### Task 8: Log records

**Files:**
- Create: `core/logrec.c`, `host/tests/test_logrec.py`
- Modify: `core/include/coolherd.h`, `core/internal.h`, `core/ctl.c`, `host/coolherd_ffi.py`

**Interfaces:**
- Produces (C, public):
  - `uint32_t logrec_pack(float thi_mean, float thi_max, float rh_mean, uint8_t fan_min, uint8_t fog_pulses, uint8_t fault);`
  - `typedef struct { float thi_mean, thi_max, rh_mean; uint8_t fan_min, fog_pulses, fault, written; } ch_logrec_t;`
  - `void logrec_unpack(uint32_t rec, ch_logrec_t *out);`
  - `uint32_t loghdr_pack(uint32_t slot, uint8_t synced, uint8_t sim);`
- `ctl_step` fills `log_ready`, `log_slot`, `log_record`.

Rules (spec 3.3 "Compact flash log"):
- Bit layout exactly as the spec's record and header-word-0 tables. THI fields are `lroundf((v − 50) × 4)` clamped to 0…255; RH is whole percent clamped to 0…100; `fan_min` clamped to 15; `fog_pulses` clamped to 7; bit 31 is always 0.
- Slot accumulation in `ctl_step`: `slot = t / 900`. Every sample, good or bad, belongs to its slot; good samples add to the THI mean, THI maximum and RH mean; `fan` samples are counted; `fan_min = (fan_samples + 3) / 6`; pulse starts are counted; a bad sample sets the fault bit. When a sample arrives whose slot differs from the one being accumulated, the finished slot is emitted on that sample (`log_ready = 1`) and accumulation restarts. A slot with no good samples packs THI and RH as 0 with the fault bit set.

- [ ] **Step 1: Write the failing tests**

```python
import ctypes
from host import coolherd_ffi as ch
from host.tests.util import at, hold, feed

def test_pack_matches_the_documented_layout():
    assert ch.lib.logrec_pack(87.7, 88.2, 80.0, 15, 3, 0) == 0x1FD09997
    assert ch.lib.loghdr_pack(1834874, 1, 1) == 0xCC1BFF7A        # 1651386600 // 900

def test_clamps_and_round_trip():
    r = ch.LogRec(); ch.lib.logrec_unpack(ch.lib.logrec_pack(40.0, 200.0, 130.0, 20, 9, 1), ctypes.byref(r))
    assert (r.thi_mean, r.thi_max, r.rh_mean) == (50.0, 113.75, 100.0)
    assert (r.fan_min, r.fog_pulses, r.fault, r.written) == (15, 7, 1, 1)
    assert ch.lib.logrec_pack(200.0, 200.0, 100.0, 15, 7, 1) >> 31 == 0

def test_a_finished_slot_is_emitted_on_the_next_sample():
    cfg = ch.config_default(); cfg.learn = 0
    outs = hold(ch.Controller(cfg), at(13), 4000, 2000, 91)         # 13:00:00 .. 13:15:00
    assert not any(o.log_ready for o in outs[:90]) and outs[90].log_ready == 1
    assert outs[90].log_slot == at(13) // 900
    r = ch.LogRec(); ch.lib.logrec_unpack(outs[90].log_record, ctypes.byref(r))
    assert abs(r.thi_mean - 83.75) <= 0.25 and r.rh_mean == 20.0
    assert (r.fan_min, r.fog_pulses, r.fault) == (15, 3, 0)

def test_a_time_gap_closes_the_slot_and_a_fault_is_recorded():     # Review Focus 1
    c = ch.Controller()
    feed(c, at(13), [(2500, 5000), (2500, 5000, False), (2500, 5000)])
    o = hold(c, at(18), 2500, 5000, 1)[0]
    assert o.log_ready == 1 and o.log_slot == at(13) // 900
    r = ch.LogRec(); ch.lib.logrec_unpack(o.log_record, ctypes.byref(r))
    assert r.fault == 1
    back = hold(c, at(9), 2500, 5000, 1)[0]                         # backwards in time
    assert back.log_ready == 1 and back.log_slot == at(18) // 900
```

- [ ] **Step 2: Run.** `.venv/bin/pytest host/tests/test_logrec.py -q` — expected: FAIL, `logrec_pack` undefined.
- [ ] **Step 3: Implement** `core/logrec.c`, the `LogRec` ctypes structure, and slot accumulation in `ctl_step`.
- [ ] **Step 4: Run.** `make test` — expected: all passed.
- [ ] **Step 5: Commit.** `git commit -am "feat(core): 4-byte log records and slot accumulation"`

---

### Task 9: Message parsing and formatting

**Files:**
- Create: `core/proto.c`, `host/tests/test_proto.py`
- Modify: `core/include/coolherd.h`, `host/coolherd_ffi.py`

**Interfaces:**
- Produces (C, public):

```c
#define CH_LINE_MAX 160u
enum { CH_MSG_BAD = 0, CH_MSG_SAMPLE = 1, CH_MSG_CMD = 2, CH_MSG_ACK = 3 };
enum { CH_SRC_REAL = 0, CH_SRC_SIM = 1, CH_SRC_DEMO = 2 };
enum { CH_CMD_SRC = 1 << 0, CH_CMD_CTL = 1 << 1, CH_CMD_TIME = 1 << 2, CH_CMD_THR = 1 << 3,
       CH_CMD_DELTA = 1 << 4, CH_CMD_RESET = 1 << 5, CH_CMD_LEARN = 1 << 6, CH_CMD_PERSIST = 1 << 7,
       CH_CMD_SYNC = 1 << 8, CH_CMD_FAULT = 1 << 9, CH_CMD_HANG = 1 << 10 };
typedef struct { uint32_t time; uint16_t present; int16_t thr_d[3]; int16_t delta_d;
                 uint8_t src, ctl, learn, persist; } ch_cmd_t;
typedef struct { ch_sample_t sample; ch_cmd_t cmd; uint32_t ack_seq; uint8_t type; } ch_msg_t;

uint8_t proto_parse(const char *line, ch_msg_t *msg);
int proto_format_tel(char *buf, uint16_t cap, const ch_sample_t *s, const ch_out_t *o, char src, char ctl);
int proto_format_evt(char *buf, uint16_t cap, uint32_t t, char src, const char *code, int16_t thi_d, int16_t gain_d);
int proto_format_log(char *buf, uint16_t cap, uint32_t seq, uint32_t hdr, const uint32_t *rec, uint8_t nrec);
uint16_t proto_abi_size(void);          /* sizeof(ch_msg_t) */
```

Rules (spec 3.3 "MQTT topics"):
- `proto_parse` accepts exactly the three inbound forms. A parsed sample has `valid = 1`. Numbers are decimal digits only; the temperature field alone may carry one leading minus. `thr=72:78:84` gives `thr_d = {720, 780, 840}`; `delta=20` gives `delta_d = 20`. `src` is `sim`, `real` or `demo`; `ctl` is `coolherd`, `timer`, `thermo` or `thi`; `fault` accepts only `sensor`; `reset`, `learn`, `persist`, `sync`, `hang` take `0` or `1` and set their `present` bit, with `learn` and `persist` also storing the value.
- Anything else returns `CH_MSG_BAD`: empty line, unknown type letter, wrong field count, a non-digit in a number, a number that does not fit its field, an unknown key or value, a line of `CH_LINE_MAX` characters or more.
- The format functions return the length written, or −1 if the text and its terminator do not fit in `cap`. They never write past `buf[cap − 1]`. Record words are written as 8 upper-case hex digits each, in order.

- [ ] **Step 1: Write the failing tests**

```python
import ctypes, pytest
from host import coolherd_ffi as ch

def parse(line):
    m = ch.Msg(); return ch.lib.proto_parse(line.encode(), ctypes.byref(m)), m

def test_sample_line():
    kind, m = parse("S;4320;1651386600;3300;8000")
    s = m.sample
    assert kind == ch.MSG_SAMPLE and (s.n, s.t, s.t_c, s.rh_c, s.valid) == (4320, 1651386600, 3300, 8000, 1)
    assert parse("S;1;1651386600;-250;9000")[1].sample.t_c == -250

def test_command_lines():
    kind, m = parse("C;src=sim;ctl=thermo;time=1651386600")
    assert kind == ch.MSG_CMD and m.cmd.present == ch.CMD_SRC | ch.CMD_CTL | ch.CMD_TIME
    assert (m.cmd.src, m.cmd.ctl, m.cmd.time) == (ch.SRC_SIM, ch.CTL_THERMO, 1651386600)
    kind, m = parse("C;thr=72:78:84;delta=20;learn=0")
    assert list(m.cmd.thr_d) == [720, 780, 840] and (m.cmd.delta_d, m.cmd.learn) == (20, 0)
    assert parse("C;reset=1")[1].cmd.present == ch.CMD_RESET
    assert parse("C;fault=sensor")[1].cmd.present == ch.CMD_FAULT

def test_ack_line():
    kind, m = parse("A;1042")
    assert kind == ch.MSG_ACK and m.ack_seq == 1042

BAD = ["", "S", "S;1;2;3", "S;1;2;3;4;5", "S;x;1651386600;3300;8000", "S;1;1651386600;99999;8000",
       "S;1;99999999999;3300;8000", "S;1;1651386600;3300;-5", "Q;1", "C;", "C;colour=red",
       "C;ctl=pid", "C;thr=72:78", "C;learn=2", "A;", "A;12x", "S;" + "1" * 200]

@pytest.mark.parametrize("line", BAD)
def test_malformed_lines_are_rejected(line):                      # Review Focus 3
    assert parse(line)[0] == ch.MSG_BAD

def test_telemetry_line_matches_the_spec_example():
    s = ch.Sample(n=4320, t=1651386600, t_c=3300, rh_c=8000, valid=1)
    o = ch.Out(n=4320, thi_d=877, tw_c=3001, thp_d=869, fc_d=881, zone=3, fan=1, fog=0,
               why=2, eps_c=61, mu_c=140, fault=0)
    buf = ctypes.create_string_buffer(200)
    n = ch.lib.proto_format_tel(buf, 200, ctypes.byref(s), ctypes.byref(o), b"S", b"C")
    want = (b"n=4320;t=1651386600;src=S;ctl=C;T=3300;H=8000;thi=877;tw=3001;thp=869;fc=881;"
            b"z=3;fan=1;fog=0;why=2;eps=61;mu=140;flt=0")
    assert buf.value == want and n == len(want) and b"," not in buf.value and b'"' not in buf.value

def test_event_and_log_lines():
    buf = ctypes.create_string_buffer(200)
    ch.lib.proto_format_evt(buf, 200, 1651386600, b"S", b"FOG_BLOCKED", 877, 8)
    assert buf.value == b"t=1651386600;src=S;code=FOG_BLOCKED;thi=877;gain=8"
    rec = (ctypes.c_uint32 * 2)(0x1FD09997, 0x00000001)
    ch.lib.proto_format_log(buf, 200, 1042, 0xCC1BFF7A, rec, 2)
    assert buf.value == b"seq=1042;hdr=CC1BFF7A;rec=1FD0999700000001"

def test_formatting_never_overruns():                             # Review Focus 3
    s = ch.Sample(n=4320, t=1651386600, t_c=3300, rh_c=8000, valid=1); o = ch.Out()
    buf = ctypes.create_string_buffer(b"\xAA" * 64, 64)
    assert ch.lib.proto_format_tel(buf, 32, ctypes.byref(s), ctypes.byref(o), b"S", b"C") == -1
    assert buf.raw[32:] == b"\xAA" * 32
```

- [ ] **Step 2: Run.** `.venv/bin/pytest host/tests/test_proto.py -q` — expected: FAIL, `proto_parse` undefined.
- [ ] **Step 3: Implement** `core/proto.c` with hand-written integer parsing and formatting (no `sscanf`, no `snprintf`), and the `Msg`, `Cmd` structures and constants in `host/coolherd_ffi.py`. Add to `test_abi.py`: `assert ch.lib.proto_abi_size() == ctypes.sizeof(ch.Msg)`.
- [ ] **Step 4: Run.** `make test` — expected: all passed.
- [ ] **Step 5: Commit.** `git commit -am "feat(core): downlink parser and uplink formatters"`

---

### Task 10: Weather

**Files:**
- Create: `host/twin/weather.py`, `host/tests/test_weather.py`, `host/tests/fixtures/wx_small.csv`, `data/weather/README.md`, and the four fetched CSV files

**Interfaces:**
- Consumes: `host.twin.psychro.w_from`, `rh_from`.
- Produces:
  - `class WeatherError(Exception)`
  - `@dataclass(frozen=True) class Wx: t_out: float; rh_out: float; g: float; wind: float` (°C, %, W/m², m/s at 10 m)
  - `def fetch(lat: float, lon: float, start: str, end: str, path: str) -> None`
  - `def load(path: str, tz_offset_s: int = 19800) -> "Weather"`
  - `class Weather` with `start: int`, `end: int` (epoch seconds of first and last row) and `at(epoch: int) -> Wx`

Rules (spec 3.2 "Weather"):
- `fetch` requests the URL in the spec with `hourly=temperature_2m,relative_humidity_2m,shortwave_radiation,wind_speed_10m`, `wind_speed_unit=ms`, `timezone=Asia/Kolkata`, `format=csv`, using `urllib.request` and the user agent `coolherd-sil/1.0`, and writes the body unchanged.
- `load` finds the line that starts with `time,` and reads the rows after it, matching columns by name prefix. It raises `WeatherError` if that line is missing, if the wind column's header does not contain `(m/s)`, if any cell is empty or not a number, or if consecutive rows are not exactly one hour apart. Row times are local; epoch is local time minus `tz_offset_s`.
- `at` interpolates linearly between the two surrounding hours: temperature, humidity ratio, radiation and wind. `rh_out` is derived from the interpolated temperature and humidity ratio. Outside `start…end` it raises `WeatherError`.

- [ ] **Step 1: Fetch the four files** (needs internet). Each covers eight days so that seven full days can be simulated.

```bash
.venv/bin/python -c "
from host.twin.weather import fetch
fetch(16.2012, 77.3245, '2022-05-01', '2022-05-08', 'data/weather/raichur_2022-05-01.csv')
fetch(13.08,   80.27,   '2022-05-01', '2022-05-08', 'data/weather/chennai_2022-05-01.csv')
fetch(16.2012, 77.3245, '2022-02-01', '2022-02-08', 'data/weather/raichur_2022-02-01.csv')
fetch(13.08,   80.27,   '2022-01-01', '2022-01-08', 'data/weather/chennai_2022-01-01.csv')"
```

Expected: four files, each with a `time,…` header line followed by 192 rows. Write `fetch` first so this runs; it has no unit test because it only builds a URL and saves bytes. If the header's wind unit is not `(m/s)`, stop: the parameter name is wrong and the spec marks it TO CONFIRM.

- [ ] **Step 2: Make the fixture.** Copy everything up to and including the `time,` line of `raichur_2022-05-01.csv`, plus its rows for 2022-05-01T12:00, T13:00 and T14:00, into `host/tests/fixtures/wx_small.csv`. Write `data/weather/README.md`: source Open-Meteo Historical Weather API, reanalysis (not station data, outdoor air), licence CC BY 4.0 with a link to open-meteo.com, the four place-and-week choices, and the sentence "These weeks were fixed on 4 December 2026, before any controller was run on them."

- [ ] **Step 3: Write the failing tests**

```python
import pytest
from host.twin import weather as wx, psychro as py

FIX = "host/tests/fixtures/wx_small.csv"

def rows():
    lines = open(FIX, encoding="utf-8").read().splitlines()
    i = next(k for k, l in enumerate(lines) if l.startswith("time,"))
    return lines[:i + 1], [l.split(",") for l in lines[i + 1:] if l]

def test_load_and_exact_hours():
    w = wx.load(FIX); _, r = rows()
    assert w.start == 1651386600 and w.end == 1651386600 + 7200     # 12:00 and 14:00 IST
    a = w.at(w.start)
    assert (a.t_out, a.rh_out, a.g, a.wind) == pytest.approx(tuple(float(x) for x in r[0][1:5]), abs=0.05)

def test_interpolation_is_linear_in_temperature_and_humidity_ratio():
    w = wx.load(FIX); _, r = rows()
    t0, rh0, t1, rh1 = float(r[0][1]), float(r[0][2]), float(r[1][1]), float(r[1][2])
    mid = w.at(w.start + 1800)
    assert mid.t_out == pytest.approx((t0 + t1) / 2, abs=1e-6)
    w_mid = (py.w_from(t0, rh0) + py.w_from(t1, rh1)) / 2
    assert mid.rh_out == pytest.approx(py.rh_from(mid.t_out, w_mid), abs=1e-6)

def test_out_of_range_time_is_an_error():
    w = wx.load(FIX)
    with pytest.raises(wx.WeatherError): w.at(w.end + 10)

def broken(tmp_path, edit):
    head, r = rows(); head, r = edit(head, r)
    p = tmp_path / "bad.csv"; p.write_text("\n".join(head + [",".join(x) for x in r]), encoding="utf-8")
    return str(p)

@pytest.mark.parametrize("edit", [
    lambda h, r: (h, [r[0], r[2]]),                                        # a missing hour
    lambda h, r: (h, [r[0], [r[1][0], "", *r[1][2:]], r[2]]),              # an empty cell
    lambda h, r: (h, [r[0], [r[1][0], "nan", *r[1][2:]], r[2]]),           # not a number
    lambda h, r: (h[:-1] + [h[-1].replace("(m/s)", "(km/h)")], r),         # wrong wind unit
    lambda h, r: (h[:-1], r),                                              # no header line
])
def test_bad_files_are_refused(tmp_path, edit):                            # Review Focus 4
    with pytest.raises(wx.WeatherError): wx.load(broken(tmp_path, edit))
```

- [ ] **Step 4: Run.** `.venv/bin/pytest host/tests/test_weather.py -q` — expected: FAIL, `load` undefined.
- [ ] **Step 5: Implement** `load` and `Weather`.
- [ ] **Step 6: Run.** `make test` — expected: all passed. Also `.venv/bin/python -c "from host.twin.weather import load; [load(f'data/weather/{n}.csv') for n in ('raichur_2022-05-01','chennai_2022-05-01','raichur_2022-02-01','chennai_2022-01-01')]"` — expected: no error.
- [ ] **Step 7: Commit.** `git add -A && git commit -m "feat(twin): Open-Meteo weather files, strict loader, interpolation"`

---

### Task 11: Shed model, sensor model and parameter sets

**Files:**
- Create: `host/twin/plant.py`, `host/twin/sheds.py`, `host/tests/test_plant.py`

**Interfaces:**
- Consumes: `host.twin.psychro`, `host.twin.weather.Wx`.
- Produces:

```python
RHO = 1.15; CP = 1006.0; HFG = 2.43e6; K_AIR = 0.026; RHO_W = 1000.0

@dataclass(frozen=True)
class ShedParams:
    n_cows: int; mass_kg: float; milk_kg_d: float
    volume_m3: float; roof_m2: float; u_roof: float; alpha: float; h_o: float
    q_inf: float; cv: float; a_open: float; q_fan: float
    m_fog: float            # kg/s while spraying
    d0: float; t_res: float # m, s
    k_surf: float; k_mass: float
    wind_factor: float = 0.5

@dataclass(frozen=True)
class StepOut: sprayed_kg: float; evap_kg: float; waste_kg: float

class Shed:
    def __init__(self, p: ShedParams, t0: float, rh0: float): ...
    t_in: float; w_in: float; wet_kg: float
    @property
    def rh_in(self) -> float: ...
    def step(self, wx: Wx, fan: bool, fog: bool, dt_s: int = 10) -> StepOut: ...

class Sensor:
    def __init__(self, seed: int, lag_s: float = 4.0, sd_t: float = 0.1, sd_rh: float = 0.5): ...
    def read(self, t_in: float, rh_in: float, dt_s: int = 10) -> tuple[int, int]: ...   # x100 integers

def thi_adj(t: float, rh: float, wind_10m: float, fan: bool, wind_factor: float = 0.5) -> float: ...
```

- `host/twin/sheds.py`: `CAL_SHED`, `DEMO_SHED`, and `with_fit(p: ShedParams, path: str = "host/twin/calibration.json") -> ShedParams` which replaces `k_surf` and `k_mass` from that file.

Rules: the equations are the block "Plant model in the twin" in spec 3.2, integrated with explicit 1-second sub-steps. `v_wind` in the exchange term is `wx.wind × wind_factor`. `Sensor.read` applies a first-order lag with time constant `lag_s` to both inputs as the exact exponential step `y += (x − y)·(1 − exp(−dt_s / lag_s))` (first call initialises to the inputs), adds Gaussian noise from `random.Random(seed)`, clamps RH to 0…100 and returns `round(x × 100)`. `thi_adj` is the spec's two-line formula with `v_cow = 0.5·wind_10m·wind_factor + (1.5 if fan else 0)` and `G_cow = 0`.

Parameter values, from the spec's table:

| Field | CAL_SHED | DEMO_SHED |
|---|---|---|
| n_cows, mass_kg, milk_kg_d | 8, 375, 8 | 20, 400, 10 |
| volume_m3, roof_m2 | 144, 55 | 350, 110 |
| u_roof, alpha, h_o | 6, 0.65, 20 | 6, 0.65, 20 |
| q_inf, cv, a_open | 0.5, 0.3, 14 | 1.0, 0.3, 30 |
| q_fan | 0 | 10 |
| m_fog | 66 / 3600 | 110 / 3600 |
| d0, t_res | 65e-6, 6 | 65e-6, 6 |
| k_surf, k_mass (before fitting) | 0, 3 | 0, 3 |

- [ ] **Step 1: Write the failing tests**

```python
import dataclasses, pytest
from host.twin import plant, psychro as py
from host.twin.sheds import CAL_SHED, DEMO_SHED
from host.twin.weather import Wx

BARE = dataclasses.replace(DEMO_SHED, n_cows=0, u_roof=0.0, q_inf=5.0, cv=0.0, q_fan=0.0,
                           m_fog=0.01, d0=1e-6, k_surf=0.0, k_mass=1.0)

def settle(p, wx, fan, fog, steps=720, t0=None):
    s = plant.Shed(p, wx.t_out if t0 is None else t0, wx.rh_out)
    tot = [0.0, 0.0, 0.0]
    for _ in range(steps):
        o = s.step(wx, fan, fog)
        tot = [a + b for a, b in zip(tot, (o.sprayed_kg, o.evap_kg, o.waste_kg))]
    return s, tot

def test_empty_shed_relaxes_to_outdoor_air():
    wx = Wx(35.0, 40.0, 0.0, 0.0)
    s, _ = settle(dataclasses.replace(BARE, m_fog=0.0), wx, False, False, t0=25.0)
    assert s.t_in == pytest.approx(35.0, abs=0.05) and s.rh_in == pytest.approx(40.0, abs=0.5)

def test_full_evaporation_matches_the_energy_balance():
    # steady state: dT = m_fog*HFG / (RHO*Q*CP) = 0.01*2.43e6 / (1.15*5*1006) = 4.20 K
    s, tot = settle(BARE, Wx(40.0, 10.0, 0.0, 0.0), False, True)
    assert 40.0 - s.t_in == pytest.approx(4.20, abs=0.05)
    assert tot[0] == pytest.approx(0.01 * 7200, rel=1e-6) and tot[2] == pytest.approx(0.0, abs=1e-6)

def test_water_is_conserved_and_air_never_supersaturates():
    p = dataclasses.replace(DEMO_SHED, m_fog=0.2, k_surf=0.002)
    s, tot = settle(p, Wx(33.0, 85.0, 300.0, 0.5), True, True)
    assert tot[0] == pytest.approx(tot[1] + tot[2], rel=1e-9)
    assert s.rh_in <= 100.0 and s.wet_kg >= 0.0 and tot[2] > tot[1]     # most of it is wasted

def test_cows_and_sun_warm_a_still_shed_and_fans_help():
    wx = Wx(35.0, 40.0, 800.0, 0.2)
    still, _ = settle(DEMO_SHED, wx, False, False)
    fanned, _ = settle(DEMO_SHED, wx, True, False)
    assert still.t_in > fanned.t_in > 35.0

def test_wet_surfaces_add_humidity_without_cooling():
    wx = Wx(36.6, 30.0, 600.0, 0.6)                                    # near-still air, the trial's milder day
    dry, _ = settle(CAL_SHED, wx, False, True)
    wet, _ = settle(dataclasses.replace(CAL_SHED, k_surf=0.002), wx, False, True)
    assert wet.rh_in > dry.rh_in + 1.0 and wet.t_in >= dry.t_in - 0.05
    assert py.thi(wet.t_in, wet.rh_in) > py.thi(dry.t_in, dry.rh_in)

def test_fogging_saturated_air_evaporates_nothing():
    s, tot = settle(BARE, Wx(30.0, 100.0, 0.0, 0.0), False, True, steps=60)
    assert tot[1] == pytest.approx(0.0, abs=1e-6)

def test_sensor_is_repeatable_lagged_and_integer():
    a, b = plant.Sensor(seed=7), plant.Sensor(seed=7)
    assert [a.read(30.0, 50.0) for _ in range(5)] == [b.read(30.0, 50.0) for _ in range(5)]
    s = plant.Sensor(seed=1, sd_t=0.0, sd_rh=0.0)
    s.read(30.0, 50.0, dt_s=1)
    t_c, rh_c = s.read(40.0, 50.0, dt_s=4)                              # one time constant
    assert isinstance(t_c, int) and 3600 <= t_c <= 3660                 # about 63 % of the step

def test_adjusted_thi_formula():
    # THI_M = 0.8*30 + 0.5*(30-14.3) + 46.4 = 78.25 ; v_cow = 0.5*2*0.5 + 1.5 = 2.0
    assert plant.thi_adj(30.0, 50.0, 2.0, True) == pytest.approx(4.51 + 78.25 - 1.992 * 2.0, abs=1e-6)
```

- [ ] **Step 2: Run.** `.venv/bin/pytest host/tests/test_plant.py -q` — expected: FAIL, module missing.
- [ ] **Step 3: Implement** `host/twin/plant.py` and `host/twin/sheds.py`. Do not import `host.coolherd_ffi` here.
- [ ] **Step 4: Run.** `make test` — expected: all passed.
- [ ] **Step 5: Commit.** `git add -A && git commit -m "feat(twin): shed mass and energy balance, sensor model, parameter sets"`

---

### Task 12: Lock-step SIL runner

**Files:**
- Create: `host/sil/__init__.py`, `host/sil/run.py`, `host/tests/test_run.py`

**Interfaces:**
- Consumes: `Controller`, `Config` (Task 1); `Weather` (Task 10); `Shed`, `Sensor`, `ShedParams`, `thi_adj` (Task 11).
- Produces:

```python
@dataclass(frozen=True)
class Row:
    n: int; t: int
    t_out: float; rh_out: float; wind: float
    t_in: float; rh_in: float            # true shed air after this step
    t_c: int; rh_c: int                  # what the controller was given
    thi_d: int; thp_d: int; fc_d: int; gain_d: int; eps_c: int; mu_c: int
    zone: int; fan: int; fog: int; why: int; events: int
    sprayed_kg: float; evap_kg: float; waste_kg: float
    thi_adj: float

def run(weather, shed: ShedParams, cfg, start: int, days: float, seed: int,
        schedule: Callable[[int], tuple[bool, bool]] | None = None) -> list[Row]: ...
def write_csv(rows: list[Row], path: str) -> None: ...
def read_csv(path: str) -> list[Row]: ...
```

- CLI: `python -m host.sil.run --weather PATH --shed cal|demo --ctl coolherd|timer|thermo|thi --days N --seed N --out PATH [--delta-d N] [--no-forecast] [--no-learn]`

Rules (spec 3.1 "One 10 s cycle"):
- One fresh `Controller(cfg)`, one `Shed` started at the outdoor air of `start`, one `Sensor(seed)`.
- For each `n` from 0 to `days × 8640 − 1`, with `t = start + 10·n`: read the sensor from the shed's current air; step the controller with that sample; step the shed for 10 s with the controller's `fan` and `fog` and the weather at `t`; record the row. The decision on sample *n* acts on the interval that produces sample *n + 1*.
- If `schedule` is given, the controller still runs and is recorded, but the shed is driven by `schedule(t) -> (fan, fog)` instead. Calibration uses this.
- `write_csv` writes a first line `# SIL: same C source on PC, shed simulated`, then a header and one line per row. `read_csv` skips lines starting with `#`.

- [ ] **Step 1: Write the failing tests**

```python
from host import coolherd_ffi as ch
from host.sil import run as sil
from host.twin.sheds import DEMO_SHED
from host.twin.weather import load

WX = load("host/tests/fixtures/wx_small.csv")

def go(ctl, seed=1, **kw):
    cfg = ch.config_default(); cfg.ctl = ctl
    return sil.run(WX, DEMO_SHED, cfg, WX.start, 2 / 24, seed, **kw)

def test_runs_one_row_per_sample_and_is_repeatable():
    a, b = go(ch.CTL_COOLHERD), go(ch.CTL_COOLHERD)
    assert len(a) == 720 and a == b
    assert [r.t for r in a[:3]] == [WX.start, WX.start + 10, WX.start + 20]
    assert go(ch.CTL_COOLHERD, seed=2) != a

def test_every_controller_sees_the_same_weather():
    a, b = go(ch.CTL_TIMER), go(ch.CTL_THERMO)
    assert [(r.t_out, r.rh_out, r.wind) for r in a] == [(r.t_out, r.rh_out, r.wind) for r in b]

def test_actuators_drive_the_shed_one_interval_later():
    rows = go(ch.CTL_TIMER)                       # 12:00-14:00: timer fans on, fog pulsing from sample 0
    assert rows[0].fog == 1 and rows[0].sprayed_kg > 0 and rows[6].sprayed_kg == 0
    still = go(ch.CTL_TIMER, schedule=lambda t: (False, False))
    assert rows[0].t_c == still[0].t_c            # first sample is taken before anything acts
    assert rows[5].t_in < still[5].t_in and still[0].fog == 1 and still[0].sprayed_kg == 0

def test_csv_round_trip_carries_the_label(tmp_path):
    rows = go(ch.CTL_COOLHERD)[:10]; p = tmp_path / "t.csv"
    sil.write_csv(rows, str(p))
    assert p.read_text().splitlines()[0] == "# SIL: same C source on PC, shed simulated"
    assert sil.read_csv(str(p)) == rows
```

- [ ] **Step 2: Run.** `.venv/bin/pytest host/tests/test_run.py -q` — expected: FAIL, module missing.
- [ ] **Step 3: Implement** `host/sil/run.py` with the CLI.
- [ ] **Step 4: Run.** `make test`, then `.venv/bin/python -m host.sil.run --weather data/weather/raichur_2022-05-01.csv --shed demo --ctl coolherd --days 1 --seed 1 --out results/smoke.csv` — expected: tests pass; a CSV with 8640 rows plus two header lines, in a few seconds.
- [ ] **Step 5: Commit.** `git add -A && git commit -m "feat(sil): lock-step runner and trace files"`

---

### Task 13: Metrics

**Files:**
- Create: `host/sil/metrics.py`, `host/tests/test_metrics.py`

**Interfaces:**
- Consumes: `Row` (Task 12).
- Produces: `RATINGS = {"fog_l_per_h": 110.0, "pump_kw": 0.084, "fan_kw": 0.90}` (spec section 5, "Assumed ratings"; two fans of 0.45 kW) and `def summarise(rows: list[Row], delta: float = 2.0, ratings: dict = RATINGS) -> dict[str, float]` with exactly these keys:

| Key | Definition (spec section 5 "Metrics") |
|---|---|
| `days` | `len(rows) / 8640` |
| `heat_load` | THI-hours above 72 per day, from `thi_d / 10` |
| `hours_above_72`, `hours_above_78`, `hours_above_84` | hours per day with `thi_d / 10` above the level |
| `heat_load_adj` | THI-hours above 72 per day, from `thi_adj` |
| `water_sprayed_l` | per day: fog on-time in hours × `fog_l_per_h` |
| `water_wasted_l` | per day: sum of `waste_kg` (1 kg = 1 L) |
| `fan_kwh`, `pump_kwh` | per day: on-time in hours × rating |
| `pulses` | per day: count of samples where `fog` is 1 and the previous sample's `fog` is 0 |
| `ineffective_pulses` | per day: pulses where `thi_d` at the pulse start minus the lowest `thi_d` in the 12 samples after it is below `delta × 10` |
| `hours_rh_above_90` | hours per day with `rh_c > 9000` |
| `pred_abs_err` | mean over pulses of `abs(thp_d at start − lowest thi_d in the next 12 samples) / 10`; `0.0` if there are no pulses |

- [ ] **Step 1: Write the failing tests**

```python
import dataclasses, pytest
from host.sil import metrics
from host.sil.run import Row

BASE = Row(n=0, t=0, t_out=30, rh_out=50, wind=1, t_in=30, rh_in=50, t_c=3000, rh_c=5000,
           thi_d=700, thp_d=700, fc_d=700, gain_d=0, eps_c=50, mu_c=100, zone=0, fan=0, fog=0,
           why=0, events=0, sprayed_kg=0.0, evap_kg=0.0, waste_kg=0.0, thi_adj=70.0)

def day(**first_hour):
    rows = [dataclasses.replace(BASE, n=k, t=10 * k) for k in range(8640)]
    for k in range(360): rows[k] = dataclasses.replace(rows[k], **first_hour)
    return rows

def test_heat_load_and_hours():
    m = metrics.summarise(day(thi_d=740, thi_adj=75.0))
    assert m["days"] == 1.0 and m["heat_load"] == pytest.approx(2.0) and m["heat_load_adj"] == pytest.approx(3.0)
    assert (m["hours_above_72"], m["hours_above_78"]) == (pytest.approx(1.0), 0.0)

def test_water_and_energy_are_on_time_times_rating():
    m = metrics.summarise(day(fan=1, fog=1, waste_kg=0.01))
    assert m["fan_kwh"] == pytest.approx(0.90) and m["pump_kwh"] == pytest.approx(0.084)
    assert m["water_sprayed_l"] == pytest.approx(110.0) and m["water_wasted_l"] == pytest.approx(3.6)

def test_pulses_and_their_effect():
    rows = day()
    for start, low in ((100, 790), (200, 770)):                 # drops of 1.0 and 3.0 THI
        for k in range(start, start + 13): rows[k] = dataclasses.replace(rows[k], thi_d=800)
        for k in range(start, start + 6): rows[k] = dataclasses.replace(rows[k], fog=1, thp_d=775)
        rows[start + 8] = dataclasses.replace(rows[start + 8], thi_d=low)
    m = metrics.summarise(rows)
    assert (m["pulses"], m["ineffective_pulses"]) == (2.0, 1.0)
    assert m["pred_abs_err"] == pytest.approx((1.5 + 0.5) / 2)

def test_no_pulses_and_humidity_hours():
    m = metrics.summarise(day(rh_c=9100))
    assert m["pred_abs_err"] == 0.0 and m["hours_rh_above_90"] == pytest.approx(1.0)
```

- [ ] **Step 2: Run.** `.venv/bin/pytest host/tests/test_metrics.py -q` — expected: FAIL, module missing.
- [ ] **Step 3: Implement** `summarise`.
- [ ] **Step 4: Run.** `make test` — expected: all passed.
- [ ] **Step 5: Commit.** `git add -A && git commit -m "feat(sil): comparison metrics"`

---

### Task 14: Calibration against the published trial

**Files:**
- Create: `host/twin/calibrate.py`, `host/sil/plots.py`, `host/tests/test_calibrate.py`
- Generates: `host/twin/calibration.json`, `docs/results/calibration.md`, `docs/results/fig_calibration.png`

**Interfaces:**
- Consumes: `run` with `schedule` (Task 12), `CAL_SHED`, `DEMO_SHED`, `with_fit` (Task 11), `summarise` (Task 13), `psychro.thi`.
- Produces:
  - `TARGETS = {"cooling": (2.6, 9.2), "rh_rise": (13.0, 47.0), "thi_drop": (0.3, 1.5)}` (spec 3.2 "Calibration target")
  - `def afternoon(rows) -> list[dict]`: one dict per local day with `cooling`, `rh_rise`, `thi_drop`, each the mean over 12:00–16:00 local of `t_out − t_in`, `rh_in − rh_out`, and `thi(t_out, rh_out) − thi(t_in, rh_in)`
  - `def score(days: list[dict]) -> tuple[int, float]`: the number of days with all three values inside their ranges, and the sum over days and quantities of the distance outside the range divided by the range width
  - `def fog_schedule(duty: float) -> Callable[[int], tuple[bool, bool]]`: no fans; fog between 10:00 and 17:00 local for the first `duty × 240` seconds of every 240-second period
  - `def main() -> None`
  - `host/sil/plots.py`: `LABEL = "SIL: same C source on PC, shed simulated"` and `def labelled(title: str, nrows: int = 1, ncols: int = 1)` returning `(fig, axes)` from `matplotlib` (backend `Agg`) with `LABEL` drawn as the figure's bottom-left text; `def save(fig, path: str) -> None`.

`main` does this:
1. Grid over `k_surf ∈ {0, 0.0005, 0.001, 0.002, 0.004}`, `k_mass ∈ {1, 2, 3, 5}`, spray rate ∈ {33, 66, 144} L/h, `duty ∈ {0.2, 0.5, 1.0}` (180 runs). Each run: `CAL_SHED` with those values, Raichur 1–7 May 2022, seed 1, `fog_schedule(duty)`. The trial's on and off times are not published, so duty is part of the fit and is reported as such.
2. Choose the highest day count, then the lowest distance. Write `host/twin/calibration.json` with `k_surf`, `k_mass`, `m_fog_l_per_h`, `duty`, `days_inside`, `distance`.
3. With the fitted `k_surf` and `k_mass` in `DEMO_SHED`, run CoolHerd on the Raichur and Chennai May weeks at `delta_d` 20 and 10, and record per run: hours per day in zone 2 or 3, pulses per day, `heat_load`, `water_sprayed_l`.
4. Write `docs/results/calibration.md`: the label; the three targets; the full grid as a table sorted by score; the chosen row; a plain statement of which targets the chosen row meets on how many of the 7 days; the step-3 table; and one sentence stating whether fog passes the Δ = 2 gate for at least one hour a day on average in the Raichur week. If no grid row puts all three quantities inside their ranges on any day, say so in the first paragraph and name the quantity that misses. Do not extend the grid to make it fit.
5. Save `docs/results/fig_calibration.png`: for the chosen row, the seven daily values of each quantity against its target band.

- [ ] **Step 1: Write the failing tests**

```python
import dataclasses, pytest
from host.twin import calibrate as cal
from host.sil import plots
from host.tests.test_metrics import BASE

def rows_for(t_out, rh_out, t_in, rh_in):
    start = 1651343400                                           # 00:00 IST
    return [dataclasses.replace(BASE, n=k, t=start + 10 * k, t_out=t_out, rh_out=rh_out,
                                t_in=t_in, rh_in=rh_in) for k in range(8640)]

def test_afternoon_means_use_the_papers_three_quantities():
    d = cal.afternoon(rows_for(39.8, 19.0, 30.6, 66.0))          # the trial's best case
    assert len(d) == 1
    assert d[0]["cooling"] == pytest.approx(9.2) and d[0]["rh_rise"] == pytest.approx(47.0)
    assert d[0]["thi_drop"] == pytest.approx(1.67, abs=0.01)     # just outside the published 1.5

def test_score_counts_days_inside_all_three_ranges():
    inside = {"cooling": 5.0, "rh_rise": 30.0, "thi_drop": 1.0}
    outside = {"cooling": 5.0, "rh_rise": 30.0, "thi_drop": 2.7}  # one range-width above
    assert cal.score([inside, inside]) == (2, 0.0)
    n, dist = cal.score([inside, outside])
    assert n == 1 and dist == pytest.approx(1.0)

def test_fog_schedule_is_local_time_and_duty():
    s = cal.fog_schedule(0.5); ten = 1651343400 + 10 * 3600
    assert s(ten - 10) == (False, False) and s(ten) == (False, True)
    assert s(ten + 110) == (False, True) and s(ten + 120) == (False, False)
    assert s(1651343400 + 17 * 3600) == (False, False)

def test_every_figure_carries_the_label(tmp_path):
    fig, _ = plots.labelled("x")
    assert any(t.get_text() == plots.LABEL for t in fig.texts)
    plots.save(fig, str(tmp_path / "f.png")); assert (tmp_path / "f.png").stat().st_size > 0
```

- [ ] **Step 2: Run.** `.venv/bin/pytest host/tests/test_calibrate.py -q` — expected: FAIL, module missing.
- [ ] **Step 3: Implement** `host/sil/plots.py` and `host/twin/calibrate.py`.
- [ ] **Step 4: Run.** `make test` — expected: all passed.
- [ ] **Step 5: Run the calibration.** `.venv/bin/python -m host.twin.calibrate` (180 week-long runs in pure Python: allow about ten minutes, or spread the grid over a `multiprocessing.Pool`) — expected: the three generated files exist; `calibration.md` starts with the label and contains a 180-row grid table. Read the report's first paragraph and step-3 table: this is the day-3 decision the spec's section 9 asks for. Do not change any parameter in response to it.
- [ ] **Step 6: Commit.** `git add -A && git commit -m "feat(twin): calibration against the published trial ranges, with report"`

---

### Task 15: Comparison, sweeps and report

**Files:**
- Create: `host/sil/compare.py`, `host/tests/test_compare.py`
- Generates: `results/*.csv` (not committed), `docs/results/comparison.md`, `docs/results/fig_*.png`

**Interfaces:**
- Consumes: everything above.
- Produces:
  - `WEEKS = {"raichur_may": ("data/weather/raichur_2022-05-01.csv", "2022-05-01"), "chennai_may": ("data/weather/chennai_2022-05-01.csv", "2022-05-01"), "raichur_feb": ("data/weather/raichur_2022-02-01.csv", "2022-02-01"), "chennai_jan": ("data/weather/chennai_2022-01-01.csv", "2022-01-01")}`
  - `VARIANTS`: an ordered dict of name to a function that edits a default `Config`: `timer`, `thermostat`, `thi_only`, `coolherd`, `coolherd_no_forecast` (`use_forecast = 0`), `coolherd_fixed_model` (`learn = 0`)
  - `def run_matrix(weeks: dict, variants: dict, shed, days: float, seed: int = 1) -> dict[tuple[str, str], dict]` mapping `(week, variant)` to `summarise(...)`
  - `def delta_curve(week: str, shed, days: float) -> list[tuple[float, dict]]` for Δ in 0, 0.5, …, 4.0, CoolHerd only, with `delta_max_d = min(delta_d, 10)`
  - `def sensitivity(week: str, shed, days: float) -> list[tuple[str, dict, dict]]`: for each of `q_inf × 0.5`, `q_inf × 2`, `m_fog × 0.5`, `m_fog × 2`, `d0 = 30e-6`, `d0 = 130e-6`, `n_cows = 10`, `n_cows = 30`, `k_mass × 0.5`, `k_mass × 2`, the label and the `thi_only` and `coolherd` summaries
  - `def write_report(matrix, curves, sens, path: str) -> None`
  - `def main() -> None`: full run, 7 days per week, `with_fit(DEMO_SHED)`

`write_report` writes `docs/results/comparison.md`:
1. First line is the label. Second paragraph states that the shed is a model, the weather is reanalysis, and nothing here is a measurement.
2. One table per week: rows are the six variants, columns are the metric keys of Task 13.
3. A table of CoolHerd against `timer` and against `thi_only` per week: percentage change in `heat_load`, `hours_above_72`, `water_sprayed_l`, `fan_kwh`. Beside it the proposal's targets (25 % and 20 %) labelled "hypothesis", with the plain word "met" or "not met" for each.
4. The Δ curve tables for the two May weeks, and the sensitivity table for `raichur_may` showing the CoolHerd-versus-THI-only change in `water_sprayed_l` and `heat_load` for each parameter change.
5. A "Stull at altitude" line: the largest absolute difference between `psychro.tw` and `psychro.tw_iter(…, 96.6)` over the Raichur May week's hourly outdoor air (96.6 kPa is the standard-atmosphere pressure at 400 m).
6. Figures, all through `plots.labelled`: `fig_day_raichur.png` and `fig_day_chennai.png` (3 May: outdoor THI, shed THI for the four controllers, fog and fan bars); `fig_bars.png` (heat load, water, fan energy per controller per week, with daily range); `fig_psychro.png` (one arrow per CoolHerd and THI-only pulse from the air at pulse start to the air at its THI minimum, on T against humidity ratio axes, coloured by THI change); `fig_learning.png` (predicted against reached THI per pulse, and ε and μ over time); `fig_delta.png`; `fig_sensitivity.png`.

- [ ] **Step 1: Write the failing tests**

```python
import re
from host.sil import compare
from host.twin.sheds import DEMO_SHED

SMALL = {"fixture": ("host/tests/fixtures/wx_small.csv", None)}      # None = start at the file's first hour

def test_matrix_covers_every_variant_with_identical_weather():
    m = compare.run_matrix(SMALL, compare.VARIANTS, DEMO_SHED, days=2 / 24)
    assert list(compare.VARIANTS) == ["timer", "thermostat", "thi_only", "coolherd",
                                      "coolherd_no_forecast", "coolherd_fixed_model"]
    assert set(m) == {("fixture", v) for v in compare.VARIANTS}
    assert m[("fixture", "timer")]["water_sprayed_l"] > 0

def test_report_is_labelled_and_states_targets_as_hypotheses(tmp_path):
    m = compare.run_matrix(SMALL, compare.VARIANTS, DEMO_SHED, days=2 / 24)
    p = tmp_path / "r.md"
    compare.write_report(m, {}, [], str(p))
    text = p.read_text()
    assert text.splitlines()[0] == "SIL: same C source on PC, shed simulated"
    assert "hypothesis" in text and re.search(r"\b(met|not met)\b", text)
    assert "measured" not in text.lower()          # the report may say "not a measurement", never "measured"
    for v in compare.VARIANTS: assert v in text
```

- [ ] **Step 2: Run.** `.venv/bin/pytest host/tests/test_compare.py -q` — expected: FAIL, module missing.
- [ ] **Step 3: Implement** `host/sil/compare.py`. A week tuple's second item is a local date whose 00:00 IST is the start, or `None` for the file's first hour.
- [ ] **Step 4: Run.** `make test` — expected: all passed.
- [ ] **Step 5: Run the comparison.** `.venv/bin/python -m host.sil.compare` — expected: `docs/results/comparison.md` and seven `fig_*.png` files. Open each figure and check the label is visible and no axis is empty.
- [ ] **Step 6: Commit.** `git add -A && git commit -m "feat(sil): four-controller comparison, delta curve, sensitivity, report"`

---

## What this plan leaves for the next ones

- **Plan 2, MQTT link and dashboard (PC only).** The twin as an MQTT client using the Task 9 line formats, a board emulator that wraps `Controller` behind the same topics so the whole loop can be tested without hardware, the logger with block-sequence acknowledgement, and the static dashboard with Tamil, Hindi and English alert strings.
- **Plan 3, firmware port (needs the board).** The QuickConnect Studio project, `port/` files, `configuration.xml` edits for the flash and watchdog, and the on-board checks from the spec's section 7. It will add `ctl_export` and `ctl_import` to `core/` for the persisted state block.
- **Plan 4, BLE build and deliverables.** The DA14531 build, HIL runs and the HIL-versus-SIL equivalence check, video and report.

## Self-review notes

- Spec coverage: sections 3.2 (psychrometrics, prediction with μ, plant, sensor, adjusted THI, parameters, calibration, weather, sample-counted clock), 3.3 (source layout for `core/` and `host/`, message formats, log record format), 4 (every row) and 5 (controllers, ablations, fairness rules 1, 2 and 4, metrics, assumed ratings, plots 1–7, SIL labelling) are each implemented by a task above. Fairness rule 3 (controllers selectable in one firmware) is satisfied by `cfg->ctl`.
- Not in this plan by design: everything under `port/`, the MQTT transport, the flash block ring and its sequence numbers (the record and header word 0 are here; the block ring belongs to `store.c`), LEDs and switch, watchdog, BLE, the real-sensor tests, HIL runs. They are in the plans named above.
- One spec default was added here because the spec leaves it "configurable": `severe_thih_d = 1000` (100 THI-hours).
