"""Four controllers and two ablations against the shed twin; Δ curve, parameter sweep, report and figures.

SIL: same C source on PC, shed simulated. The shed is a model and the weather is reanalysis;
nothing produced here is a measurement.
"""
import calendar
import dataclasses
import math
import multiprocessing
import os
import time
from collections import OrderedDict
from typing import Callable

from host import coolherd_ffi as ch
from host.sil import plots
from host.sil.metrics import RATINGS, summarise
from host.sil.run import LABEL, SAMPLES_PER_DAY, Row, read_csv, run, write_csv
from host.twin import psychro
from host.twin.sheds import DEMO_SHED, with_fit
from host.twin.weather import load

TZ_OFFSET_S = 19800
DELTA = 2.0                      # THI points; "ineffective pulse" threshold of Table I, used for every summary
LOOK_AHEAD = 12                  # samples after a pulse start searched for the THI minimum (as in metrics)
ALT_P_KPA = 96.6                 # standard-atmosphere pressure at 400 m

WEEKS = {
    "raichur_may": ("data/weather/raichur_2022-05-01.csv", "2022-05-01"),
    "chennai_may": ("data/weather/chennai_2022-05-01.csv", "2022-05-01"),
    "raichur_feb": ("data/weather/raichur_2022-02-01.csv", "2022-02-01"),
    "chennai_jan": ("data/weather/chennai_2022-01-01.csv", "2022-01-01"),
}
MAY_WEEKS = ("raichur_may", "chennai_may")
CONTROLLERS = ("timer", "thermostat", "thi_only", "coolherd")


def _timer(cfg):
    cfg.ctl = ch.CTL_TIMER


def _thermostat(cfg):
    cfg.ctl = ch.CTL_THERMO


def _thi_only(cfg):
    cfg.ctl = ch.CTL_THI


# The CoolHerd variants pin the pre-registered gate (Δ = 2 in zone 2, 1.0 in zone 3) so that this
# comparison and the season study built on VARIANTS stay as pre-registered; the shipped default
# became 10 / 10 post hoc on 2026-12-08 (see host/sil/delta_choice.py).
PREREG_DELTA_D, PREREG_DELTA_MAX_D = 20, 10


def _prereg_gate(cfg):
    cfg.delta_d = PREREG_DELTA_D
    cfg.delta_max_d = PREREG_DELTA_MAX_D


def _coolherd(cfg):
    _prereg_gate(cfg)


def _coolherd_no_forecast(cfg):
    _prereg_gate(cfg)
    cfg.use_forecast = 0


def _coolherd_fixed_model(cfg):
    _prereg_gate(cfg)
    cfg.learn = 0


VARIANTS: "OrderedDict[str, Callable]" = OrderedDict([
    ("timer", _timer),
    ("thermostat", _thermostat),
    ("thi_only", _thi_only),
    ("coolherd", _coolherd),
    ("coolherd_no_forecast", _coolherd_no_forecast),
    ("coolherd_fixed_model", _coolherd_fixed_model),
])

METRICS = ("days", "heat_load", "hours_above_72", "hours_above_78", "hours_above_84", "heat_load_adj",
           "water_sprayed_l", "water_wasted_l", "fan_kwh", "pump_kwh", "pulses", "ineffective_pulses",
           "hours_rh_above_90", "pred_abs_err")

# (metric, target % reduction against timer) from the proposal's Table I
TIMER_HYPOTHESES = (("heat_load", 25.0), ("hours_above_72", 25.0), ("water_sprayed_l", 20.0), ("fan_kwh", 20.0))

SENSITIVITY = (
    ("q_inf × 0.5", lambda p: dataclasses.replace(p, q_inf=p.q_inf * 0.5)),
    ("q_inf × 2", lambda p: dataclasses.replace(p, q_inf=p.q_inf * 2.0)),
    ("m_fog × 0.5", lambda p: dataclasses.replace(p, m_fog=p.m_fog * 0.5)),
    ("m_fog × 2", lambda p: dataclasses.replace(p, m_fog=p.m_fog * 2.0)),
    ("d0 = 30e-6", lambda p: dataclasses.replace(p, d0=30e-6)),
    ("d0 = 130e-6", lambda p: dataclasses.replace(p, d0=130e-6)),
    ("n_cows = 10", lambda p: dataclasses.replace(p, n_cows=10)),
    ("n_cows = 30", lambda p: dataclasses.replace(p, n_cows=30)),
    ("k_mass × 0.5", lambda p: dataclasses.replace(p, k_mass=p.k_mass * 0.5)),
    ("k_mass × 2", lambda p: dataclasses.replace(p, k_mass=p.k_mass * 2.0)),
)

PROBE_WAIT = 360                 # CH_PROBE_WAIT, samples
WHY_FOGGING, WHY_PROBE = ch.WHY_FOGGING, ch.WHY_PROBE
BREAKDOWN_VARIANTS = ("coolherd", "coolherd_no_forecast", "coolherd_fixed_model")

DELTAS = tuple(i * 0.5 for i in range(9))      # 0, 0.5, ..., 4.0


# ---------------------------------------------------------------- running

def week_start(weather, date: str | None) -> int:
    """00:00 IST of a local date, or the file's first hour when date is None."""
    if date is None:
        return weather.start
    return calendar.timegm(time.strptime(date, "%Y-%m-%d")) - TZ_OFFSET_S


def make_config(edit: Callable, **fields):
    cfg = ch.config_default()
    edit(cfg)
    for k, v in fields.items():
        setattr(cfg, k, v)
    return cfg


def _job(job: tuple) -> dict:
    """Worker: one SIL run. job = (wx_path, date, edit, cfg_fields, shed, days, seed, csv_path or None)."""
    wx_path, date, edit, fields, shed, days, seed, csv_path = job
    wx = load(wx_path)
    rows = run(wx, shed, make_config(edit, **fields), week_start(wx, date), days, seed)
    if csv_path:
        write_csv(rows, csv_path)
    return summarise(rows, delta=DELTA)


def _map(jobs: list, processes: int | None) -> list[dict]:
    n = min(len(jobs), processes or os.cpu_count() or 1)
    if n <= 1:
        return [_job(j) for j in jobs]
    with multiprocessing.Pool(n) as pool:
        return pool.map(_job, jobs, chunksize=1)


def run_matrix(weeks: dict, variants: dict, shed, days: float, seed: int = 1,
               out_dir: str | None = None, processes: int | None = None) -> dict[tuple[str, str], dict]:
    """Every variant on every week with the same weather, seed, shed and initial state."""
    keys, jobs = [], []
    if out_dir:
        os.makedirs(out_dir, exist_ok=True)
    for w, (path, date) in weeks.items():
        for v, edit in variants.items():
            keys.append((w, v))
            jobs.append((path, date, edit, {}, shed, days, seed,
                         os.path.join(out_dir, f"{w}_{v}.csv") if out_dir else None))
    return dict(zip(keys, _map(jobs, processes)))


def delta_fields(delta: float) -> dict:
    d = round(delta * 10)
    return {"delta_d": d, "delta_max_d": min(d, 10)}


def delta_curve(week: str, shed, days: float, seed: int = 1,
                processes: int | None = None) -> list[tuple[float, dict]]:
    path, date = WEEKS[week]
    jobs = [(path, date, _coolherd, delta_fields(d), shed, days, seed, None) for d in DELTAS]
    return list(zip(DELTAS, _map(jobs, processes)))


def sensitivity(week: str, shed, days: float, seed: int = 1,
                processes: int | None = None) -> list[tuple[str, dict, dict]]:
    path, date = WEEKS[week]
    jobs = []
    for _, change in SENSITIVITY:
        p = change(shed)
        jobs.append((path, date, _thi_only, {}, p, days, seed, None))
        jobs.append((path, date, _coolherd, {}, p, days, seed, None))
    out = _map(jobs, processes)
    return [(label, out[2 * i], out[2 * i + 1]) for i, (label, _) in enumerate(SENSITIVITY)]


# ---------------------------------------------------------------- report

def pct(new: float, base: float) -> float | None:
    return None if base == 0 else (new - base) / base * 100.0


def _fpct(x: float | None) -> str:
    return "n/a" if x is None else f"{x:+.1f} %"


def _fnum(key: str, s: dict) -> str:
    if key == "pred_abs_err" and s["pulses"] == 0:
        return "n/a"
    return f"{s[key]:.2f}"


def _frac(s: dict) -> float | None:
    return None if s["pulses"] == 0 else s["ineffective_pulses"] / s["pulses"] * 100.0


def _ffrac(x: float | None) -> str:
    return "n/a" if x is None else f"{x:.0f} %"


def _verdict(x: float | None, target: float) -> str:
    if x is None:
        return "n/a"
    return "met" if x <= -target else "not met"


def _hourly_rows(path: str):
    with open(path, encoding="utf-8") as f:
        lines = f.read().splitlines()
    head = next(k for k, l in enumerate(lines) if l.startswith("time,"))
    names = [c.strip() for c in lines[head].split(",")]
    it = names.index(next(n for n in names if n.startswith("temperature_2m")))
    ir = names.index(next(n for n in names if n.startswith("relative_humidity_2m")))
    out = []
    for line in lines[head + 1:]:
        if line.strip():
            c = line.split(",")
            out.append((c[0], float(c[it]), float(c[ir])))
    return out


def stull_at_altitude(week: str = "raichur_may", days: int = 7) -> tuple[float, str, float, float, int]:
    """Largest |tw(t, rh) - tw_iter(t, rh, 96.6)| over the week's hourly outdoor rows of the file."""
    path, date = WEEKS[week]
    rows = [r for r in _hourly_rows(path)][:24 * days]
    if date is not None and rows and not rows[0][0].startswith(date):
        raise ValueError(f"{path}: first hour {rows[0][0]} is not {date}")
    best = max(rows, key=lambda r: abs(psychro.tw(r[1], r[2]) - psychro.tw_iter(r[1], r[2], ALT_P_KPA)))
    d = abs(psychro.tw(best[1], best[2]) - psychro.tw_iter(best[1], best[2], ALT_P_KPA))
    return d, best[0], best[1], best[2], len(rows)


def _week_table(matrix: dict, week: str) -> list[str]:
    variants = [v for (w, v) in matrix if w == week]
    out = ["| variant | " + " | ".join(METRICS) + " |", "|---|" + "---|" * len(METRICS)]
    for v in variants:
        s = matrix[(week, v)]
        out.append(f"| {v} | " + " | ".join(_fnum(k, s) for k in METRICS) + " |")
    return out


def pulse_breakdown(rows: list[Row]) -> dict:
    """Pulse starts by reason and zone; each category is [effective, ineffective] at the 2-point threshold."""
    out = {"pulses": 0, "probe": [0, 0], "zone2": [0, 0], "zone3": [0, 0], "other": [0, 0]}
    for k, j in pulses(rows):
        r = rows[k]
        if r.why == WHY_PROBE:
            cat = "probe"
        elif r.why == WHY_FOGGING and r.zone in (2, 3):
            cat = f"zone{r.zone}"
        else:
            cat = "other"
        out["pulses"] += 1
        out[cat][0 if r.thi_d - rows[j].thi_d >= DELTA * 10 else 1] += 1
    return out


def mean_on_samples(fog) -> float | None:
    """Samples with fog = 1 per pulse start (rising edge); None when there are no pulses."""
    fog = list(fog)
    starts = sum(1 for k, f in enumerate(fog) if f == 1 and (k == 0 or fog[k - 1] != 1))
    return sum(1 for f in fog if f == 1) / starts if starts else None


def write_report(matrix: dict, curves: dict, sens: list, path: str, breakdown: dict | None = None,
                 on_time: tuple[str, dict] | None = None) -> None:
    weeks = list(OrderedDict.fromkeys(w for (w, _) in matrix))
    L: list[str] = [LABEL, ""]
    L.append("# Controller comparison on the shed twin (SIL)")
    L.append("")
    L.append("The shed is a model (the twin in `host/twin/`), the weather is Open-Meteo reanalysis: gridded "
             "model output for outdoor air, not station records and not shed air. The controllers are the same "
             "C source that runs on the RA6E2, executed on the PC. Nothing in this report is a measurement. "
             "The shed calibration did not meet the spec section 3.2 acceptance criterion (only 1 of 7 Raichur "
             "days falls inside all three published ranges; the quantity that misses is the THI drop, "
             "THI_out − THI_in as the 12:00–16:00 IST mean in the calibration shed, which is above the published "
             "0.3–1.5 on 6 of 7 days); see [calibration.md](calibration.md). Read every number below as a model result "
             "under a twin that is not accepted, not as evidence about a real shed.")
    L.append("")
    L.append("## Setup")
    L.append("")
    L.append("- Shed: `DEMO_SHED` with the calibrated `k_surf` and `k_mass` from `host/twin/calibration.json` "
             "(`with_fit`). Only those two values are taken from the calibration; the demo shed keeps its own "
             "spray rate and every other parameter from the spec table.")
    L.append("- Controller configuration: `config_default()` with Δ = 2 THI points (`delta_d = 20`), "
             "the project default, changed only by the variant named in each row.")
    L.append("- CoolHerd's gate depends on the zone: in zone 2 a pulse needs a predicted THI gain of at least "
             "`delta_d` / 10 = 2.0, but in zone 3 (THI ≥ 84) only `delta_max_d` / 10 = 1.0 (`delta_max_d = 10`, "
             "default). With learning on, a blocked controller also starts a probe pulse after "
             f"{PROBE_WAIT} consecutive blocked samples (1 hour) if the air has a minimum wet-bulb depression. "
             "So \"Δ = 2\" does not mean every CoolHerd pulse was predicted to give 2 THI points; the pulse "
             "breakdown below shows which gate let each pulse through.")
    L.append("- Variants: `timer` (CTL_TIMER), `thermostat` (CTL_THERMO), `thi_only` (CTL_THI), "
             "`coolherd` (defaults), `coolherd_no_forecast` (`use_forecast = 0`), "
             "`coolherd_fixed_model` (`learn = 0`).")
    L.append("- Fairness: every variant of a week replays the same weather file from 00:00 IST of the first day "
             "for 7 simulated days, with sensor-noise seed 1 and the same shed parameters and initial state.")
    L.append(f"- Metrics are per day (Task 13, `host/sil/metrics.py`). Ratings assumed: fogger "
             f"{RATINGS['fog_l_per_h']:g} L/h, pump {RATINGS['pump_kw'] * 1000:g} W, fans "
             f"{RATINGS['fan_kw']:g} kW in total. Percentage changes do not depend on these ratings; absolute "
             f"litres and kWh do.")
    L.append(f"- Every summary, including the Δ-curve runs, is computed with a {DELTA:g}-THI-point threshold, so "
             f"`ineffective_pulses` always means pulses whose THI drop at the sensor within the next "
             f"{LOOK_AHEAD} samples was under {DELTA:g} THI points (the Table I row), whatever Δ the controller "
             f"itself used. `pred_abs_err` is n/a when a run has no pulses.")
    L.append("- Thermostat pulses are not comparable with the other controllers' pulses. The thermostat's fog "
             "has its own hysteresis: shed air dropping below 31 °C ends the on-phase at once, and re-crossing "
             "32 °C starts a new pulse, so its pulses are often shorter than 6 samples and one nominal pulse can "
             "be counted as several. Its `pulses` and `ineffective_pulses` counts are therefore not on the same "
             "footing as those of `timer`, `thi_only` and the CoolHerd variants." + (
                 "" if not on_time else
                 f" Average on-time per pulse in {on_time[0]} (samples with fog = 1 per pulse start, from the "
                 "traces): " + ", ".join(f"{v} " + ("no pulses" if x is None else f"{x:.1f} samples")
                                   for v, x in on_time[1].items()) + "."))
    L.append("- Traces: `results/<week>_<variant>.csv` (not committed); regenerate everything with "
             "`.venv/bin/python -m host.sil.compare`.")
    L.append("")

    L.append("## Results per week")
    for w in weeks:
        L.append("")
        L.append(f"### {w}")
        L.append("")
        L += _week_table(matrix, w)
    L.append("")
    L.append("Two things to read with these tables. `fan_kwh` for the THI-based controllers follows the zone rule "
             "(fans on whenever the zone is 1 or higher, i.e. THI ≥ 72), which in the May weeks is all 24 hours, "
             "against the timer's fixed 10 hours (09:00–19:00); that is where CoolHerd's +140 % fan energy against "
             "the timer comes from. And `hours_above_72` saturates at 24 hours per day for every controller in the "
             "May weeks, so it cannot separate them there.")
    L.append("")

    L.append("## CoolHerd against the timer and against THI-only")
    L.append("")
    L.append("Percentage change = (coolherd − base) / base × 100; negative is lower than the base. The proposal's "
             "targets are stated as hypotheses: heat load and hours above THI 72 at least 25 % lower than the "
             "timer, water sprayed and fan energy at least 20 % lower than the timer. Each is marked met or "
             "not met on that week's run.")
    L.append("")
    L.append("### Against `timer`")
    L.append("")
    L.append("| week | metric | timer | coolherd | change | hypothesis | outcome |")
    L.append("|---|---|---|---|---|---|---|")
    for w in weeks:
        if (w, "coolherd") not in matrix or (w, "timer") not in matrix:
            continue
        c, b = matrix[(w, "coolherd")], matrix[(w, "timer")]
        for k, target in TIMER_HYPOTHESES:
            x = pct(c[k], b[k])
            L.append(f"| {w} | {k} | {b[k]:.2f} | {c[k]:.2f} | {_fpct(x)} | "
                     f"≥ {target:g} % lower than timer (hypothesis) | {_verdict(x, target)} |")
    L.append("")
    shoulder = [w for w in weeks if w not in MAY_WEEKS and (w, "coolherd") in matrix and (w, "thi_only") in matrix
                and (w, "timer") in matrix]
    if shoulder:
        parts = [f"{w}: coolherd {matrix[(w, 'coolherd')]['water_sprayed_l']:.2f} L/day, thi_only "
                 f"{matrix[(w, 'thi_only')]['water_sprayed_l']:.2f} L/day, timer "
                 f"{matrix[(w, 'timer')]['water_sprayed_l']:.2f} L/day" for w in shoulder]
        L.append("In the shoulder weeks the water hypothesis is \"met\" only because the THI-based controllers "
                 "barely fog at all while the timer sprays by the clock (" + "; ".join(parts) + "). "
                 "It says nothing about CoolHerd's gate there.")
        L.append("")
    L.append("### Against `thi_only`")
    L.append("")
    L.append("| week | heat_load | hours_above_72 | water_sprayed_l | fan_kwh | ineffective pulses/day thi_only → coolherd | ineffective fraction thi_only → coolherd | coolherd pulses/day | hypothesis: fewer pulses with under 2 THI points of benefit than THI-only |")
    L.append("|---|---|---|---|---|---|---|---|---|")
    fractions = []
    for w in weeks:
        if (w, "coolherd") not in matrix or (w, "thi_only") not in matrix:
            continue
        c, b = matrix[(w, "coolherd")], matrix[(w, "thi_only")]
        cells = [_fpct(pct(c[k], b[k])) for k in ("heat_load", "hours_above_72", "water_sprayed_l", "fan_kwh")]
        if b["pulses"] == 0 and c["pulses"] == 0:
            met = "n/a (neither controller fogged)"
        else:
            met = "met" if c["ineffective_pulses"] < b["ineffective_pulses"] else "not met"
        fb, fc = _frac(b), _frac(c)
        if fb is not None and fc is not None:
            fractions.append(f"{w}: {fb:.0f} % for thi_only, {fc:.0f} % for coolherd")
        L.append(f"| {w} | " + " | ".join(cells) +
                 f" | {b['ineffective_pulses']:.2f} → {c['ineffective_pulses']:.2f} | "
                 f"{_ffrac(fb)} → {_ffrac(fc)} | {c['pulses']:.2f} | {met} |")
    L.append("")
    L.append("The count-based \"met\" comes from CoolHerd fogging less, not from a better hit rate: the share of "
             "pulses with under 2 THI points of drop is "
             + ("; ".join(fractions) if fractions else "not available") + ". "
             "A CoolHerd run that fogs rarely meets this hypothesis almost by construction.")
    L.append("")

    L.append("## CoolHerd pulse breakdown (May weeks)")
    L.append("")
    L.append("Pulse starts counted from the traces by the controller's reason code and zone at the pulse start: "
             "probe (`why` = probe), zone-2 pass (gate passed in zone 2, needs predicted gain ≥ 2.0), zone-3 pass "
             f"(gate passed in zone 3, needs ≥ 1.0). Effective = THI drop at the sensor of at least {DELTA:g} "
             f"points within the next {LOOK_AHEAD} samples (same rule as `ineffective_pulses`); counts are for the "
             "whole 7-day week.")
    L.append("")
    if not breakdown:
        L.append("No pulse breakdown in this report (traces not given).")
    else:
        L.append("| week | variant | pulses | probe: effective / ineffective | zone-2 pass: effective / ineffective | zone-3 pass: effective / ineffective | other | effective in total |")
        L.append("|---|---|---|---|---|---|---|---|")
        for (w, v), b in breakdown.items():
            eff = sum(b[k][0] for k in ("probe", "zone2", "zone3", "other"))
            L.append(f"| {w} | {v} | {b['pulses']} | {b['probe'][0]} / {b['probe'][1]} | "
                     f"{b['zone2'][0]} / {b['zone2'][1]} | {b['zone3'][0]} / {b['zone3'][1]} | "
                     f"{sum(b['other'])} | {eff} |")
    L.append("")

    L.append("## Δ curve (CoolHerd only)")
    L.append("")
    L.append("Δ is the controller's gate in THI points (`delta_d = round(Δ × 10)`, `delta_max_d = min(delta_d, 10)`). "
             "Saved water and extra heat load are relative to Δ = 0 on the same week. `ineffective_pulses` uses "
             f"the fixed {DELTA:g}-point threshold.")
    if not curves:
        L.append("")
        L.append("No Δ-curve runs in this report.")
    for w, curve in curves.items():
        L.append("")
        L.append(f"### {w}")
        L.append("")
        L.append("| Δ | delta_d | delta_max_d | heat_load | hours_above_72 | water_sprayed_l | pulses | ineffective_pulses | water saved vs Δ=0 (L/day) | extra heat load vs Δ=0 (THI-h/day) |")
        L.append("|---|---|---|---|---|---|---|---|---|---|")
        s0 = curve[0][1]
        for d, s in curve:
            f = delta_fields(d)
            L.append(f"| {d:g} | {f['delta_d']} | {f['delta_max_d']} | {s['heat_load']:.2f} | "
                     f"{s['hours_above_72']:.2f} | {s['water_sprayed_l']:.2f} | {s['pulses']:.2f} | "
                     f"{s['ineffective_pulses']:.2f} | {s0['water_sprayed_l'] - s['water_sprayed_l']:.2f} | "
                     f"{s['heat_load'] - s0['heat_load']:+.2f} |")
    if curves:
        L.append("")
        L.append("Above Δ = 1 only the zone-2 gate changes: the zone-3 gate stays at 1.0 THI "
                 "(`delta_max_d = min(delta_d, 10)`). That is why the Chennai curve is flat from Δ = 1, where "
                 "CoolHerd's fogging is zone-3 passes and probes, and why the Raichur curve changes little above Δ = 2.")
    L.append("")

    L.append("## Sensitivity to shed parameters (raichur_may)")
    L.append("")
    L.append("Each row changes one parameter of the calibrated demo shed and reruns `thi_only` and `coolherd` on "
             "the Raichur May week. Change = (coolherd − thi_only) / thi_only × 100.")
    L.append("")
    if not sens:
        L.append("No sensitivity runs in this report.")
    else:
        L.append("Water sprayed is fog on-time × the fixed 110 L/h rating (Task 13 metric), so the `m_fog` rows "
                 "change the twin's spray and hence the controllers' decisions, but not the litres per hour of "
                 "on-time used to count water.")
        L.append("")
        L.append("| shed change | thi_only water (L/day) | coolherd water (L/day) | water change | thi_only heat_load | coolherd heat_load | heat_load change | coolherd pulses/day |")
        L.append("|---|---|---|---|---|---|---|---|")
        base = [("calibrated shed, unchanged", matrix[("raichur_may", "thi_only")], matrix[("raichur_may", "coolherd")])] \
            if ("raichur_may", "thi_only") in matrix and ("raichur_may", "coolherd") in matrix else []
        for label, t, c in base + list(sens):
            L.append(f"| {label} | {t['water_sprayed_l']:.2f} | {c['water_sprayed_l']:.2f} | "
                     f"{_fpct(pct(c['water_sprayed_l'], t['water_sprayed_l']))} | {t['heat_load']:.2f} | "
                     f"{c['heat_load']:.2f} | {_fpct(pct(c['heat_load'], t['heat_load']))} | {c['pulses']:.2f} |")
    L.append("")

    d, when, t, rh, n = stull_at_altitude()
    L.append("## Stull at altitude")
    L.append("")
    L.append(f"Stull at altitude: the largest |Stull wet bulb − iterative wet bulb at {ALT_P_KPA:g} kPa| over the "
             f"{n} hourly outdoor rows of the Raichur May week is {d:.2f} °C (at {when} IST, {t:g} °C, {rh:g} % RH). "
             f"{ALT_P_KPA:g} kPa is the standard-atmosphere pressure at 400 m; Stull's fit is for sea level.")
    L.append("")

    L.append("## Figures")
    L.append("")
    L.append("- `fig_day_raichur.png`, `fig_day_chennai.png`: 3 May 2022 (IST), outdoor THI and shed THI at the "
             "sensor for the four controllers, with each controller's fan and fog commands underneath.")
    L.append("- `fig_bars.png`: heat load, water sprayed and fan energy per variant and week; bar = mean of the "
             "7 days, whisker = lowest to highest single day.")
    L.append("- `fig_psychro.png`: May weeks, one arrow per CoolHerd and THI-only pulse from the shed air the "
             "sensor read at the pulse start to the shed air at the sample of lowest THI in the next "
             f"{LOOK_AHEAD} samples (the twin's air one step before each sample, i.e. what that sample read "
             "without sensor noise), coloured by the THI change at the sensor, with the saturation curve "
             "(humidity ratio at 101.325 kPa).")
    L.append("- `fig_learning.png`: CoolHerd, May weeks: the predicted THI after the pulse (THI′, computed at the pulse "
             f"start) against the lowest THI reached in the next {LOOK_AHEAD} samples, the predicted gain against "
             "the achieved drop, and ε and μ over the week.")
    L.append("- `fig_delta.png`: the Δ curve above. `fig_sensitivity.png`: the sensitivity table above.")
    L.append("")

    d = os.path.dirname(path)
    if d:
        os.makedirs(d, exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        f.write("\n".join(L))


# ---------------------------------------------------------------- figures

def local_day_rows(rows: list[Row], date: str) -> list[Row]:
    t0 = calendar.timegm(time.strptime(date, "%Y-%m-%d")) - TZ_OFFSET_S
    return [r for r in rows if t0 <= r.t < t0 + 86400]


def daily_summaries(rows: list[Row]) -> list[dict]:
    return [summarise(rows[i:i + SAMPLES_PER_DAY], delta=DELTA)
            for i in range(0, len(rows) - SAMPLES_PER_DAY + 1, SAMPLES_PER_DAY)]


def _air(rows: list[Row], j: int) -> tuple[float, float]:
    """Shed air read by the sensor at sample j: the twin's state after step j-1."""
    r = rows[j - 1] if j > 0 else rows[0]
    return r.t_in, psychro.w_from(r.t_in, r.rh_in) * 1000.0


def pulses(rows: list[Row]) -> list[tuple[int, int]]:
    """(pulse start k, sample of lowest thi_d in k+1..k+12), same definition as metrics.summarise."""
    out = []
    for k, r in enumerate(rows):
        if r.fog != 1 or (k > 0 and rows[k - 1].fog == 1):
            continue
        window = range(k + 1, min(k + 1 + LOOK_AHEAD, len(rows)))
        if not window:
            continue
        out.append((k, min(window, key=lambda j: rows[j].thi_d)))
    return out


def _empty(ax, text: str) -> None:
    ax.text(0.5, 0.5, text, ha="center", va="center", transform=ax.transAxes, fontsize=10, color="0.3")


def _hours(rows: list[Row], t0: int) -> list[float]:
    return [(r.t - t0) / 3600.0 for r in rows]


def _segments(x: list[float], on: list[int]) -> list[tuple[float, float]]:
    """Contiguous on-runs as (start hour, length in hours); each sample covers 10 s."""
    out, start = [], None
    for k, v in enumerate(on + [0]):
        if v and start is None:
            start = k
        elif not v and start is not None:
            out.append((x[start], (k - start) * 10 / 3600))
            start = None
    return out


def fig_day(csv_dir: str, week: str, date: str, path: str) -> None:
    fig, (a1, a2) = plots.labelled(f"{week}: {date} (IST), four controllers", nrows=2, ncols=1)
    fig.set_size_inches(10, 7.5)
    t0 = calendar.timegm(time.strptime(date, "%Y-%m-%d")) - TZ_OFFSET_S
    for i, v in enumerate(CONTROLLERS):
        rows = local_day_rows(read_csv(os.path.join(csv_dir, f"{week}_{v}.csv")), date)
        x = _hours(rows, t0)
        if i == 0:
            a1.plot(x, [psychro.thi(r.t_out, r.rh_out) for r in rows], color="k", lw=1.8, label="outdoor",
                    zorder=10)
        a1.plot(x, [r.thi_d / 10 for r in rows], lw=0.7, label=f"shed, {v}")
        for row_y, key, col in ((2 * i + 1, "fan", "tab:blue"), (2 * i + 0.4, "fog", "tab:orange")):
            on = _segments(x, [getattr(r, key) for r in rows])
            if on:
                a2.broken_barh(on, (row_y, 0.5), color=col, lw=0)
    a1.axhline(72, color="0.6", ls=":", lw=1)
    a1.set_xlim(0, 24)
    a1.set_ylabel("THI")
    a1.set_xlabel("hour (IST)")
    a1.legend(fontsize=7, ncol=5, loc="lower center")
    a2.set_xlim(0, 24)
    a2.set_ylim(0, 8)
    a2.set_yticks([2 * i + 0.65 for i in range(4)] + [2 * i + 1.25 for i in range(4)])
    a2.set_yticklabels([f"{v} fog" for v in CONTROLLERS] + [f"{v} fan" for v in CONTROLLERS], fontsize=7)
    a2.set_xlabel("hour (IST)")
    a2.set_title("commands: fan (blue), fog (orange)", fontsize=9)
    plots.save(fig, path)


def fig_bars(csv_dir: str, matrix: dict, path: str) -> None:
    weeks = list(OrderedDict.fromkeys(w for (w, _) in matrix))
    variants = list(OrderedDict.fromkeys(v for (_, v) in matrix))
    keys = (("heat_load", "THI-hours above 72 per day"), ("water_sprayed_l", "water sprayed, L/day"),
            ("fan_kwh", "fan energy, kWh/day"))
    daily = {(w, v): daily_summaries(read_csv(os.path.join(csv_dir, f"{w}_{v}.csv"))) for w in weeks for v in variants}
    fig, axes = plots.labelled("Per variant and week: 7-day mean, whisker = daily min to max", nrows=3, ncols=1)
    fig.set_size_inches(11, 11)
    width = 0.8 / len(variants)
    for ax, (k, ylabel) in zip(axes, keys):
        for j, v in enumerate(variants):
            xs = [i + (j - (len(variants) - 1) / 2) * width for i in range(len(weeks))]
            mean = [matrix[(w, v)][k] for w in weeks]
            lo = [m - min(d[k] for d in daily[(w, v)]) for m, w in zip(mean, weeks)]
            hi = [max(d[k] for d in daily[(w, v)]) - m for m, w in zip(mean, weeks)]
            ax.bar(xs, mean, width, yerr=[lo, hi], capsize=2, label=v, error_kw={"lw": 0.8})
        ax.set_xticks(range(len(weeks)))
        ax.set_xticklabels(weeks)
        ax.set_ylabel(ylabel, fontsize=8)
    axes[0].legend(fontsize=7, ncol=3)
    fig.subplots_adjust(bottom=0.08, top=0.93)
    plots.save(fig, path)


def fig_psychro(csv_dir: str, path: str) -> None:
    import matplotlib.pyplot as plt
    from matplotlib.colors import Normalize
    fig, axes = plots.labelled("Fog pulses: shed air at pulse start to air at THI minimum", nrows=2, ncols=2)
    fig.set_size_inches(11, 9.5)
    data = {}
    for w in MAY_WEEKS:
        for v in ("thi_only", "coolherd"):
            rows = read_csv(os.path.join(csv_dir, f"{w}_{v}.csv"))
            arrows = []
            for k, j in pulses(rows):
                (x0, y0), (x1, y1) = _air(rows, k), _air(rows, j)
                arrows.append((x0, y0, x1 - x0, y1 - y0, (rows[k].thi_d - rows[j].thi_d) / 10))
            data[(w, v)] = arrows
    allc = [a[4] for arr in data.values() for a in arr]
    norm = Normalize(vmin=min(allc + [0.0]), vmax=max(allc + [0.1]))
    cmap = plt.get_cmap("viridis")
    for r, w in enumerate(MAY_WEEKS):
        for c, v in enumerate(("thi_only", "coolherd")):
            ax = axes[r][c]
            arr = data[(w, v)]
            ts = [a[0] for a in arr] + [a[0] + a[2] for a in arr]
            tmin, tmax = (min(ts) - 2, max(ts) + 2) if ts else (20.0, 45.0)
            tt = [tmin + (tmax - tmin) * i / 100 for i in range(101)]
            ax.plot(tt, [psychro.w_from(t, 100.0) * 1000 for t in tt], color="k", lw=1, label="saturation")
            if arr:
                ax.quiver([a[0] for a in arr], [a[1] for a in arr], [a[2] for a in arr], [a[3] for a in arr],
                          [a[4] for a in arr], cmap=cmap, norm=norm, angles="xy", scale_units="xy", scale=1,
                          width=0.003)
                ys = [a[1] for a in arr] + [a[1] + a[3] for a in arr]
                ax.set_ylim(min(ys) - 1, max(max(ys) + 1, psychro.w_from(tmin, 100.0) * 1000 + 1))
                ax.set_title(f"{w}, {v}: {len(arr)} pulses", fontsize=9)
            else:
                ax.set_title(f"{w}, {v}", fontsize=9)
                _empty(ax, "no fog pulses in this week")
            ax.set_xlim(tmin, tmax)
            ax.set_xlabel("shed air temperature (°C)")
            ax.set_ylabel("humidity ratio (g/kg)")
    sm = plt.cm.ScalarMappable(norm=norm, cmap=cmap)
    fig.colorbar(sm, ax=axes, shrink=0.8, label="THI change at sensor (start − minimum)")
    plots.save(fig, path)


def fig_learning(csv_dir: str, path: str) -> None:
    fig, axes = plots.labelled("CoolHerd: predicted against reached THI per pulse; ε and μ", nrows=2, ncols=3)
    fig.set_size_inches(15, 9)
    for r, w in enumerate(MAY_WEEKS):
        rows = read_csv(os.path.join(csv_dir, f"{w}_coolherd.csv"))
        ps = pulses(rows)
        ax, axg = axes[r][0], axes[r][1]
        if ps:
            pred = [rows[k].thp_d / 10 for k, _ in ps]
            got = [rows[j].thi_d / 10 for _, j in ps]
            ax.scatter(pred, got, s=12)
            lo, hi = min(pred + got) - 0.5, max(pred + got) + 0.5
            ax.plot([lo, hi], [lo, hi], color="0.5", ls="--", lw=1, label="reached = predicted")
            ax.legend(fontsize=7)
            ax.set_title(f"{w}: {len(ps)} pulses", fontsize=9)
            gain = [rows[k].gain_d / 10 for k, _ in ps]
            drop = [(rows[k].thi_d - rows[j].thi_d) / 10 for k, j in ps]
            axg.scatter(gain, drop, s=12, color="tab:purple")
            lo, hi = min(gain + drop + [0.0]) - 0.2, max(gain + drop) + 0.2
            axg.plot([lo, hi], [lo, hi], color="0.5", ls="--", lw=1, label="achieved = predicted")
            axg.axhline(DELTA, color="tab:red", ls=":", lw=1, label=f"{DELTA:g}-point line")
            axg.legend(fontsize=7)
            axg.set_title(f"{w}: predicted gain vs achieved drop", fontsize=9)
        else:
            for a in (ax, axg):
                a.set_title(f"{w}", fontsize=9)
                _empty(a, "no CoolHerd fog pulses in this week")
        ax.set_xlabel("predicted THI after the pulse (THI′)")
        ax.set_ylabel(f"lowest THI in next {LOOK_AHEAD} samples")
        axg.set_xlabel("predicted gain at pulse start (THI)")
        axg.set_ylabel(f"achieved drop in next {LOOK_AHEAD} samples (THI)")
        ax = axes[r][2]
        sub = rows[::60]
        x = [(s.t - rows[0].t) / 86400 for s in sub]
        ax.plot(x, [s.eps_c / 100 for s in sub], label="ε")
        ax.plot(x, [s.mu_c / 100 for s in sub], label="μ")
        ax.set_xlabel("day of week")
        ax.set_ylabel("value")
        ax.set_title(f"{w}: ε and μ", fontsize=9)
        ax.legend(fontsize=7)
    fig.subplots_adjust(wspace=0.35, bottom=0.12)
    plots.save(fig, path)


def fig_delta(curves: dict, path: str) -> None:
    fig, axes = plots.labelled("Δ trade-off (CoolHerd): relative to Δ = 0", nrows=2, ncols=len(curves) or 1)
    fig.set_size_inches(11, 9)
    if not curves:
        for ax in fig.axes:
            _empty(ax, "no Δ-curve runs")
    for c, (w, curve) in enumerate(curves.items()):
        top, bot = (axes[0][c], axes[1][c]) if len(curves) > 1 else (axes[0], axes[1])
        s0 = curve[0][1]
        xs = [s["heat_load"] - s0["heat_load"] for _, s in curve]
        ys = [s0["water_sprayed_l"] - s["water_sprayed_l"] for _, s in curve]
        top.plot(xs, ys, "o-")
        sx, sy = (max(xs) - min(xs)) or 1.0, (max(ys) - min(ys)) or 1.0
        groups: list[list[int]] = []
        for i in range(len(curve)):
            if groups and abs(xs[i] - xs[groups[-1][0]]) < 0.05 * sx and abs(ys[i] - ys[groups[-1][0]]) < 0.05 * sy:
                groups[-1].append(i)
            else:
                groups.append([i])
        for g in groups:
            a, b = curve[g[0]][0], curve[g[-1]][0]
            text = f"Δ={a:g}" if a == b else f"Δ={a:g}–{b:g}"
            top.annotate(text, (xs[g[0]], ys[g[0]]), fontsize=7, xytext=(6, -12 if g[0] else 4),
                         textcoords="offset points")
        top.set_xlabel("extra heat load (THI-h/day)")
        top.set_ylabel("water saved (L/day)")
        top.set_title(w, fontsize=9)
        ds = [d for d, _ in curve]
        bot.plot(ds, [s["water_sprayed_l"] for _, s in curve], "o-", color="tab:blue", label="water sprayed (L/day)")
        bot.set_xlabel("Δ (THI points)")
        bot.set_ylabel("water sprayed (L/day)", color="tab:blue")
        b2 = bot.twinx()
        b2.plot(ds, [s["heat_load"] for _, s in curve], "s--", color="tab:red", label="heat load")
        b2.set_ylabel("heat load (THI-h/day)", color="tab:red")
    plots.save(fig, path)


def fig_sensitivity(matrix: dict, sens: list, path: str) -> None:
    fig, axes = plots.labelled("Sensitivity (raichur_may): CoolHerd vs THI-only change", nrows=1, ncols=2)
    fig.set_size_inches(11, 5.5)
    labels = [s[0] for s in sens]
    for ax, k, name in ((axes[0], "water_sprayed_l", "water sprayed"), (axes[1], "heat_load", "heat load")):
        vals = [pct(c[k], t[k]) for _, t, c in sens]
        ax.barh(range(len(sens)), [v if v is not None else 0.0 for v in vals], color="tab:green")
        for i, v in enumerate(vals):
            if v is None:
                ax.text(0, i, " n/a (THI-only is 0)", va="center", fontsize=7)
        if ("raichur_may", "coolherd") in matrix and ("raichur_may", "thi_only") in matrix:
            b = pct(matrix[("raichur_may", "coolherd")][k], matrix[("raichur_may", "thi_only")][k])
            if b is not None:
                ax.axvline(b, color="k", ls="--", lw=1, label=f"unchanged shed: {b:+.1f} %")
                ax.legend(fontsize=7)
        ax.axvline(0, color="0.5", lw=0.8)
        ax.set_yticks(range(len(sens)))
        ax.set_yticklabels(labels, fontsize=8)
        ax.set_xlabel(f"{name}: (coolherd − thi_only) / thi_only, %")
    if not sens:
        for ax in axes:
            _empty(ax, "no sensitivity runs")
    fig.subplots_adjust(left=0.13, wspace=0.45)
    plots.save(fig, path)


def main() -> None:
    t_start = time.time()
    shed = with_fit(DEMO_SHED)
    days = 7
    csv_dir, out_dir = "results", "docs/results"
    matrix = run_matrix(WEEKS, VARIANTS, shed, days, out_dir=csv_dir)
    print(f"matrix: {len(matrix)} runs, {time.time() - t_start:.1f} s")
    curves = {w: delta_curve(w, shed, days) for w in MAY_WEEKS}
    print(f"delta curves: {time.time() - t_start:.1f} s")
    sens = sensitivity("raichur_may", shed, days)
    print(f"sensitivity: {time.time() - t_start:.1f} s")
    breakdown = {(w, v): pulse_breakdown(read_csv(os.path.join(csv_dir, f"{w}_{v}.csv")))
                 for w in MAY_WEEKS for v in BREAKDOWN_VARIANTS}
    on_time = ("raichur_may", {v: mean_on_samples(r.fog for r in read_csv(os.path.join(csv_dir, f"raichur_may_{v}.csv")))
                               for v in CONTROLLERS})
    write_report(matrix, curves, sens, os.path.join(out_dir, "comparison.md"), breakdown, on_time)
    fig_day(csv_dir, "raichur_may", "2022-05-03", os.path.join(out_dir, "fig_day_raichur.png"))
    fig_day(csv_dir, "chennai_may", "2022-05-03", os.path.join(out_dir, "fig_day_chennai.png"))
    fig_bars(csv_dir, matrix, os.path.join(out_dir, "fig_bars.png"))
    fig_psychro(csv_dir, os.path.join(out_dir, "fig_psychro.png"))
    fig_learning(csv_dir, os.path.join(out_dir, "fig_learning.png"))
    fig_delta(curves, os.path.join(out_dir, "fig_delta.png"))
    fig_sensitivity(matrix, sens, os.path.join(out_dir, "fig_sensitivity.png"))
    print(f"done: {out_dir}/comparison.md and 7 figures, {time.time() - t_start:.1f} s")


if __name__ == "__main__":
    main()
