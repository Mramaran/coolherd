"""Post-hoc report: the shipped fog gate Δ = 1.0 THI in zone 2 and zone 3 (delta_d = delta_max_d = 10).

SIL: same C source on PC, shed simulated. The shed is a model and the weather is reanalysis; nothing
produced here is a measurement. This gate was chosen on 2026-12-08 after seeing the results on these
same four weeks; the pre-registered result (Δ = 2) is host/sil/compare.py and docs/results/comparison.md.
"""
import multiprocessing
import os
import time
from collections import OrderedDict
from typing import Callable

from host import coolherd_ffi as ch
from host.sil import compare, plots
from host.sil.compare import (DELTA, LOOK_AHEAD, MAY_WEEKS, METRICS, SENSITIVITY, TIMER_HYPOTHESES, WEEKS,
                              make_config, pct, pulses, week_start)
from host.sil.metrics import RATINGS, summarise
from host.sil.run import LABEL, SAMPLE_S, SAMPLES_PER_DAY, Row, run, write_csv
from host.twin.sheds import DEMO_SHED, with_fit
from host.twin.weather import load

DELTA_D, DELTA_MAX_D = 10, 10          # the shipped default since 2026-12-08 (post hoc)
LOW = 1.0                              # second effectiveness threshold, THI points (the new gate)
CATS = ("probe", "zone2", "zone3", "other")
CAT_NAMES = {"probe": "probe", "zone2": "zone-2 pass", "zone3": "zone-3 pass", "other": "other"}
SENS_WEEK = "raichur_may"


def _coolherd_1_1(cfg):
    cfg.delta_d = DELTA_D
    cfg.delta_max_d = DELTA_MAX_D


VARIANTS: "OrderedDict[str, Callable]" = OrderedDict([
    ("timer", compare.VARIANTS["timer"]),
    ("thermostat", compare.VARIANTS["thermostat"]),
    ("thi_only", compare.VARIANTS["thi_only"]),
    ("coolherd_d2", compare.VARIANTS["coolherd"]),      # pre-registered: delta_d 20, delta_max_d 10
    ("coolherd_1_1", _coolherd_1_1),
])
NEW, OLD = "coolherd_1_1", "coolherd_d2"
SHORT = {"timer": "timer", "thermostat": "thermostat", "thi_only": "THI-only",
         "coolherd_d2": "CoolHerd Δ=2 (pre-reg.)", "coolherd_1_1": "CoolHerd 1/1 (post-hoc)"}


# ---------------------------------------------------------------- running

def breakdown(rows: list[Row]) -> dict:
    """Per category: [pulses, effective at ≥ DELTA, effective at ≥ LOW, fog-on samples]."""
    out = {c: [0, 0, 0, 0] for c in CATS}
    for k, j in pulses(rows):
        r = rows[k]
        if r.why == ch.WHY_PROBE:
            cat = "probe"
        elif r.why == ch.WHY_FOGGING and r.zone in (2, 3):
            cat = f"zone{r.zone}"
        else:
            cat = "other"
        drop = r.thi_d - rows[j].thi_d
        on = 0
        while k + on < len(rows) and rows[k + on].fog == 1:
            on += 1
        b = out[cat]
        b[0] += 1
        b[1] += drop >= DELTA * 10
        b[2] += drop >= LOW * 10
        b[3] += on
    out["days"] = len(rows) / SAMPLES_PER_DAY
    z2 = [r for r in rows if r.zone == 2]
    out["zone2_samples"] = len(z2)
    out["zone2_gain_1_2"] = sum(1 for r in z2 if 10 <= r.gain_d < 20)
    out["zone2_gain_2"] = sum(1 for r in z2 if r.gain_d >= 20)
    return out


def cat_water(b: dict, cat: str) -> float:
    """Litres per day sprayed by pulses of one category, at the Task 13 rating."""
    return b[cat][3] * SAMPLE_S / 3600 * RATINGS["fog_l_per_h"] / b["days"]


def probe_share(b: dict) -> float | None:
    total = sum(cat_water(b, c) for c in CATS)
    return None if total == 0 else cat_water(b, "probe") / total * 100.0


def gate_passes(b: dict) -> int:
    return b["zone2"][0] + b["zone3"][0]


def _job(job: tuple) -> tuple[dict, dict]:
    """Worker: one SIL run. job = (wx_path, date, edit, shed, days, seed, csv_path or None)."""
    wx_path, date, edit, shed, days, seed, csv_path = job
    wx = load(wx_path)
    rows = run(wx, shed, make_config(edit), week_start(wx, date), days, seed)
    if csv_path:
        write_csv(rows, csv_path)
    return summarise(rows, delta=DELTA), breakdown(rows)


def _map(jobs: list, processes: int | None) -> list:
    n = min(len(jobs), processes or os.cpu_count() or 1)
    if n <= 1:
        return [_job(j) for j in jobs]
    with multiprocessing.Pool(n) as pool:
        return pool.map(_job, jobs, chunksize=1)


def collect(weeks: dict, shed, days: float, seed: int = 1, csv_dir: str | None = None,
            sens_week: str | None = SENS_WEEK, processes: int | None = None) -> dict:
    keys, jobs = [], []
    if csv_dir:
        os.makedirs(csv_dir, exist_ok=True)
    for w, (path, date) in weeks.items():
        for v, edit in VARIANTS.items():
            keys.append(("m", w, v))
            jobs.append((path, date, edit, shed, days, seed,
                         os.path.join(csv_dir, f"{w}_{v}.csv") if csv_dir else None))
    if sens_week in weeks:
        path, date = weeks[sens_week]
        for label, change in SENSITIVITY:
            for v in ("thi_only", OLD, NEW):
                keys.append(("s", label, v))
                jobs.append((path, date, VARIANTS[v], change(shed), days, seed, None))
    res = dict(zip(keys, _map(jobs, processes)))
    data = {"weeks": list(weeks), "matrix": {}, "bd": {}, "sens": OrderedDict(), "sens_week": None}
    for key, (s, b) in res.items():
        if key[0] == "m":
            data["matrix"][key[1:]] = s
            data["bd"][key[1:]] = b
        else:
            data["sens_week"] = sens_week
            data["sens"].setdefault(key[1], {})[key[2]] = (s, b)
    return data


# ---------------------------------------------------------------- report

def _fpct(x: float | None) -> str:
    return "n/a" if x is None else f"{x:+.1f} %"


def _frac(s: dict) -> float | None:
    return None if s["pulses"] == 0 else s["ineffective_pulses"] / s["pulses"] * 100.0


def _ffrac(x: float | None) -> str:
    return "n/a" if x is None else f"{x:.0f} %"


def _verdict(x: float | None, target: float) -> str:
    if x is None:
        return "n/a"
    return "met" if x <= -target else "not met"


def _fnum(key: str, s: dict) -> str:
    if key == "pred_abs_err" and s["pulses"] == 0:
        return "n/a"
    return f"{s[key]:.2f}"


def _ineff_verdict(c: dict, b: dict) -> str:
    if b["pulses"] == 0 and c["pulses"] == 0:
        return "n/a (neither fogged)"
    return "met" if c["ineffective_pulses"] < b["ineffective_pulses"] else "not met"


def _ratio(a: float, b: float) -> str:
    return "n/a" if b == 0 else f"{a / b:.1f} : 1"


def timer_verdicts(m: dict, weeks: list[str], variant: str) -> dict:
    out = {}
    for w in weeks:
        if (w, variant) in m and (w, "timer") in m:
            for k, target in TIMER_HYPOTHESES:
                out[(w, k)] = _verdict(pct(m[(w, variant)][k], m[(w, "timer")][k]), target)
    return out


def thi_verdicts(m: dict, weeks: list[str], variant: str) -> dict:
    return {w: _ineff_verdict(m[(w, variant)], m[(w, "thi_only")])
            for w in weeks if (w, variant) in m and (w, "thi_only") in m}


def write_report(data: dict, path: str) -> None:
    m, bd, weeks = data["matrix"], data["bd"], data["weeks"]
    may = [w for w in MAY_WEEKS if w in weeks]
    L: list[str] = [LABEL, ""]
    L.append("# Post-hoc: shipping the fog gate at Δ = 1.0 THI in both zones")
    L.append("")
    L.append("This is a post-hoc report. The firmware default gate was changed from Δ = 2 to Δ = 1.0 THI in zone 2 "
             "and in zone 3 (`delta_d = 10`, `delta_max_d = 10`, learning and probes on) on 8 December 2026, AFTER "
             "seeing the simulated results on these same four weeks. The pre-registered result is Δ = 2 "
             "(`delta_d = 20`, `delta_max_d = 10`) and stays reported as such in [comparison.md](comparison.md). "
             "The shed twin did not meet the spec section 3.2 calibration criterion (its THI drop is above the "
             "published 0.3–1.5 on 6 of 7 Raichur days; see [calibration.md](calibration.md)), so the twin is if "
             "anything optimistic about what a fog pulse does. Nothing here is a measurement: the controller is "
             "the repository's C source run on the PC, the shed is the twin, the weather is reanalysis. "
             "No held-out week was used; every week below is one the choice was made on.")
    L.append("")
    L.append("## Setup")
    L.append("")
    L.append("- Shed `with_fit(DEMO_SHED)`, sensor-noise seed 1, 7 simulated days from 00:00 IST of the same start "
             "dates as comparison.md (`compare.WEEKS`). No shed parameter, model or calibration was changed.")
    L.append("- Variants: `timer`, `thermostat`, `thi_only` and `coolherd_d2` use exactly the configurations of "
             "comparison.md (`compare.VARIANTS`; `coolherd_d2` is its `coolherd` row with the pre-registered "
             "`delta_d = 20`, `delta_max_d = 10`), so their numbers are the same runs as comparison.md. "
             "`coolherd_1_1` is `config_default()` with `delta_d = 10`, `delta_max_d = 10`, which is the shipped "
             "default; it is also the Δ = 1 point of comparison.md's Δ curve (`delta_max_d = min(delta_d, 10)`).")
    L.append(f"- Metrics per day as in Task 13 (`host/sil/metrics.py`); `ineffective_pulses` keeps the Table I "
             f"threshold of {DELTA:g} THI points within {LOOK_AHEAD} samples, whatever gate the controller used.")
    L.append("- Regenerate with `.venv/bin/python -m host.sil.delta_choice`; traces go to "
             "`results/delta_choice/` (not committed).")
    L.append("")

    L.append("## Why Δ = 1")
    L.append("")
    L.append("The design document named this fallback before any run (section 7, risk 2): if fog in the calibrated "
             "twin is worth under 2 THI points even in dry air, CoolHerd would almost never fog, and the document "
             "says to consider Δ = 1 as the default and say why. Δ = 1 was not picked from a grid: it is that named "
             "value, and the zone-3 gate was already 1.0. comparison.md's Δ curve shows where the two settings "
             "differ; the runs below repeat its Δ = 1 and Δ = 2 points.")
    L.append("")
    for w in may:
        if (w, OLD) in bd:
            b = bd[(w, OLD)]
            n = b["zone2_samples"]
            if n:
                L.append(f"- {w}, pre-registered Δ = 2 run: of the {n / SAMPLES_PER_DAY * 24 / b['days']:.2f} h/day "
                         f"in zone 2, the controller's predicted gain was between 1.0 and 2.0 THI on "
                         f"{b['zone2_gain_1_2'] / n * 100:.0f} % and at least 2.0 on {b['zone2_gain_2'] / n * 100:.0f} %. "
                         f"Zone-2 gate passes: {b['zone2'][0]} in the week, of which {b['zone2'][1]} dropped THI "
                         f"by at least 2.0.")
    if may:
        L.append("")
    if may:
        L.append("Raichur-versus-Chennai water contrast (L/day sprayed; ratio = Raichur : Chennai). The project's "
                 "claim is that the chip fogs dry air and refuses humid air:")
        L.append("")
        L.append("| variant | raichur_may | chennai_may | ratio |")
        L.append("|---|---|---|---|")
        for v in VARIANTS:
            if all((w, v) in m for w in MAY_WEEKS):
                a, b = m[("raichur_may", v)]["water_sprayed_l"], m[("chennai_may", v)]["water_sprayed_l"]
                L.append(f"| {v} | {a:.2f} | {b:.2f} | {_ratio(a, b)} |")
        L.append("")

    L.append("## Results per week")
    for w in weeks:
        L.append("")
        L.append(f"### {w}")
        L.append("")
        L.append("| variant | " + " | ".join(METRICS) + " |")
        L.append("|---|" + "---|" * len(METRICS))
        for v in VARIANTS:
            if (w, v) in m:
                L.append(f"| {v} | " + " | ".join(_fnum(k, m[(w, v)]) for k in METRICS) + " |")
    L.append("")

    L.append("## Hypotheses against `timer`")
    L.append("")
    L.append("The proposal's Table I targets, stated as hypotheses: heat load and hours above THI 72 at least 25 % "
             "lower than the timer, water sprayed and fan energy at least 20 % lower. Change = (coolherd − timer) / "
             "timer × 100. The Δ = 2 outcome column is the pre-registered result from the same runs.")
    L.append("")
    L.append("| week | metric | timer | CoolHerd 1/1 | change 1/1 | outcome 1/1 | change Δ=2 | outcome Δ=2 (pre-registered) |")
    L.append("|---|---|---|---|---|---|---|---|")
    v_new, v_old = timer_verdicts(m, weeks, NEW), timer_verdicts(m, weeks, OLD)
    for w in weeks:
        if (w, NEW) not in m or (w, "timer") not in m:
            continue
        t = m[(w, "timer")]
        for k, _ in TIMER_HYPOTHESES:
            L.append(f"| {w} | {k} | {t[k]:.2f} | {m[(w, NEW)][k]:.2f} | {_fpct(pct(m[(w, NEW)][k], t[k]))} | "
                     f"{v_new[(w, k)]} | {_fpct(pct(m[(w, OLD)][k], t[k]))} | {v_old.get((w, k), 'n/a')} |")
    L.append("")

    L.append("## Against `thi_only`")
    L.append("")
    L.append("Change = (coolherd − thi_only) / thi_only × 100. Hypothesis: fewer pulses with under "
             f"{DELTA:g} THI points of benefit than THI-only (count per day). The ineffective fraction is "
             "ineffective pulses / pulses.")
    L.append("")
    L.append("| week | variant | heat_load | hours_above_72 | water_sprayed_l | fan_kwh | ineffective pulses/day thi_only → coolherd | ineffective fraction thi_only → coolherd | hypothesis |")
    L.append("|---|---|---|---|---|---|---|---|---|")
    t_new, t_old = thi_verdicts(m, weeks, NEW), thi_verdicts(m, weeks, OLD)
    for w in weeks:
        if (w, "thi_only") not in m:
            continue
        b = m[(w, "thi_only")]
        for v, verdicts in ((NEW, t_new), (OLD, t_old)):
            if (w, v) not in m:
                continue
            c = m[(w, v)]
            cells = [_fpct(pct(c[k], b[k])) for k in ("heat_load", "hours_above_72", "water_sprayed_l", "fan_kwh")]
            L.append(f"| {w} | {v} | " + " | ".join(cells) +
                     f" | {b['ineffective_pulses']:.2f} → {c['ineffective_pulses']:.2f} | "
                     f"{_ffrac(_frac(b))} → {_ffrac(_frac(c))} | {verdicts[w]} |")
    L.append("")

    L.append("## Pulse breakdown (May weeks)")
    L.append("")
    L.append("Pulse starts over the whole 7-day week by the controller's reason and zone at the start: probe, "
             "zone-2 pass, zone-3 pass. Each cell is pulses / effective at ≥ 2 THI / effective at ≥ 1 THI "
             f"(THI drop at the sensor within the next {LOOK_AHEAD} samples). Water is the litres per day "
             f"sprayed by that category at {RATINGS['fog_l_per_h']:g} L/h.")
    L.append("")
    if not may:
        L.append("No May weeks in this run.")
    else:
        L.append("| week | variant | probe | zone-2 pass | zone-3 pass | other | probe water L/day | gate-passed water L/day |")
        L.append("|---|---|---|---|---|---|---|---|")
        for w in may:
            for v in (OLD, NEW):
                b = bd[(w, v)]
                cells = [f"{b[c][0]} / {b[c][1]} / {b[c][2]}" for c in CATS]
                L.append(f"| {w} | {v} | " + " | ".join(cells) + f" | {cat_water(b, 'probe'):.2f} | "
                         f"{cat_water(b, 'zone2') + cat_water(b, 'zone3'):.2f} |")
        L.append("")
        for w in may:
            b = bd[(w, NEW)]
            passed = gate_passes(b)
            hit = b["zone2"][2] + b["zone3"][2]
            L.append(f"- {w}, CoolHerd 1/1: {passed} gate-passed pulses, of which {hit} "
                     f"({_ffrac(hit / passed * 100 if passed else None)}) dropped THI by at least 1.0, the gate's "
                     f"own threshold, and {b['zone2'][1] + b['zone3'][1]} by at least 2.0.")
        L.append("")

    sens, sw = data["sens"], data["sens_week"]
    L.append(f"## Robustness: shed sensitivity ({sw or SENS_WEEK})")
    L.append("")
    fallback, mostly = [], []
    if not sens:
        L.append("No sensitivity runs in this report.")
    else:
        L.append("The same ten single-parameter shed changes as comparison.md. Change = (coolherd − thi_only) / "
                 "thi_only × 100. \"Gate passes\" and \"probes\" are CoolHerd 1/1 pulse counts for the week; "
                 "\"probe water\" is the share of CoolHerd 1/1's water sprayed by probe pulses.")
        L.append("")
        L.append("| shed change | thi_only water | 1/1 water | 1/1 water change | Δ=2 water change | thi_only heat_load | 1/1 heat_load | 1/1 heat_load change | Δ=2 heat_load change | 1/1 gate passes | 1/1 probes | 1/1 probe water |")
        L.append("|---|---|---|---|---|---|---|---|---|---|---|---|")
        rows = []
        if sw and (sw, "thi_only") in m:
            rows.append(("calibrated shed, unchanged", {v: (m[(sw, v)], bd[(sw, v)]) for v in ("thi_only", OLD, NEW)}))
        rows += list(sens.items())
        for label, r in rows:
            t, (o, _), (c, b) = r["thi_only"][0], r[OLD], r[NEW]
            L.append(f"| {label} | {t['water_sprayed_l']:.2f} | {c['water_sprayed_l']:.2f} | "
                     f"{_fpct(pct(c['water_sprayed_l'], t['water_sprayed_l']))} | "
                     f"{_fpct(pct(o['water_sprayed_l'], t['water_sprayed_l']))} | {t['heat_load']:.2f} | "
                     f"{c['heat_load']:.2f} | {_fpct(pct(c['heat_load'], t['heat_load']))} | "
                     f"{_fpct(pct(o['heat_load'], t['heat_load']))} | {gate_passes(b)} | {b['probe'][0]} | "
                     f"{_ffrac(probe_share(b))} |")
            if b["probe"][0] > 0 and gate_passes(b) == 0:
                fallback.append(label)
            elif (probe_share(b) or 0.0) >= 50.0:
                mostly.append((label, probe_share(b)))
        L.append("")
    mostly += [(w, probe_share(bd[(w, NEW)])) for w in weeks if (w, NEW) in bd
               and gate_passes(bd[(w, NEW)]) > 0 and (probe_share(bd[(w, NEW)]) or 0.0) >= 50.0]
    week_fallback = [w for w in weeks if (w, NEW) in bd and bd[(w, NEW)]["probe"][0] > 0 and gate_passes(bd[(w, NEW)]) == 0]
    no_fog = [w for w in weeks if (w, NEW) in m and m[(w, NEW)]["pulses"] == 0]
    parts = []
    if fallback:
        parts.append("in the sensitivity cases " + ", ".join(f"`{x}`" for x in fallback))
    if week_fallback:
        parts.append("in the weeks " + ", ".join(week_fallback))
    if parts:
        L.append("Probe-only fallback: CoolHerd 1/1 fogs only through probes (no gate-passed pulse at all) "
                 + "; ".join(parts) + ".")
    else:
        L.append("Probe-only fallback: in no week and no sensitivity case here does CoolHerd 1/1 fog only "
                 "through probes; every run that fogged had at least one gate-passed pulse.")
    if mostly:
        L.append("Mostly probe fogging (gate-passed pulses exist, but probes spray at least half of CoolHerd "
                 "1/1's water): " + ", ".join(f"`{x}` ({_ffrac(f)} probe water)" for x, f in mostly)
                 + ". There the 1/1 gate refuses nearly every pulse; compare the Δ = 2 column of the same row.")
    if no_fog:
        L.append(f"CoolHerd 1/1 did not fog at all in: {', '.join(no_fog)}.")
    L.append("")

    L.append("## Costs of Δ = 1")
    L.append("")
    costs = []
    for w in weeks:
        if (w, NEW) in m and (w, OLD) in m:
            c, o = m[(w, NEW)], m[(w, OLD)]
            costs.append(f"{w}: water {o['water_sprayed_l']:.2f} → {c['water_sprayed_l']:.2f} L/day "
                         f"({c['water_sprayed_l'] - o['water_sprayed_l']:+.2f}), heat load {o['heat_load']:.2f} → "
                         f"{c['heat_load']:.2f} THI-h/day ({c['heat_load'] - o['heat_load']:+.2f}), water wasted "
                         f"{o['water_wasted_l']:.2f} → {c['water_wasted_l']:.2f} L/day, ineffective fraction at "
                         f"{DELTA:g} THI {_ffrac(_frac(o))} → {_ffrac(_frac(c))}")
    if costs:
        L.append("Against the pre-registered Δ = 2 on the same runs:")
        L.append("")
        L += [f"- {x}." for x in costs]
        L.append("")
    flips = [f"{w} {k}: {v_old[(w, k)]} at Δ = 2 → {v} at 1/1" for (w, k), v in v_new.items()
             if (w, k) in v_old and v != v_old[(w, k)]]
    flips += [f"{w} fewer ineffective pulses than THI-only: {t_old[w]} at Δ = 2 → {v} at 1/1"
              for w, v in t_new.items() if w in t_old and v != t_old[w]]
    if flips:
        L.append("Hypotheses whose outcome changes relative to the pre-registered Δ = 2:")
        L.append("")
        L += [f"- {x}." for x in flips]
    else:
        L.append("No hypothesis outcome changes relative to the pre-registered Δ = 2.")
    L.append("")
    L.append("Other costs stated plainly: the gate value was chosen after seeing these weeks and no held-out week "
             "was used, so the 1/1 numbers are in-sample; the twin is not accepted by the calibration criterion "
             "and gives THI drops above the published field range, which favours any setting that fogs more; "
             "the setting with probes switched off was not run here (`learn = 0` switches off learning and "
             "probes together), so nothing here shows how 1/1 behaves without probes; and the heat-load "
             "difference between the settings should be read next to the water difference in the tables above.")
    L.append("")

    L.append("## Figures")
    L.append("")
    L.append("- `fig_delta_choice.png`: May weeks, water sprayed and heat load per variant (7-day mean).")
    L.append("- `fig_delta_choice_pulses.png`: May weeks, CoolHerd pulses by category for Δ = 2 and 1/1, "
             "with the part that dropped THI by at least 1.0.")
    L.append("- `fig_delta_choice_sensitivity.png`: the robustness table, CoolHerd against THI-only per shed change.")
    L.append("")

    d = os.path.dirname(path)
    if d:
        os.makedirs(d, exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        f.write("\n".join(L))


# ---------------------------------------------------------------- figures

def _empty(ax, text: str) -> None:
    ax.text(0.5, 0.5, text, ha="center", va="center", transform=ax.transAxes, fontsize=10, color="0.3")


def fig_bars(data: dict, path: str) -> None:
    m = data["matrix"]
    may = [w for w in MAY_WEEKS if w in data["weeks"]]
    fig, axes = plots.labelled("Post-hoc Δ = 1/1 against the other controllers (May weeks)", nrows=2, ncols=2)
    fig.set_size_inches(11, 8)
    vs = list(VARIANTS)
    colors = ["0.6", "0.45", "tab:orange", "tab:blue", "tab:green"]
    for c in range(2):
        for r, (k, unit) in enumerate((("water_sprayed_l", "water sprayed (L/day)"), ("heat_load", "heat load (THI-h/day)"))):
            ax = axes[r][c]
            if c >= len(may):
                _empty(ax, "week not in this run")
                continue
            w = may[c]
            vals = [m[(w, v)][k] for v in vs]
            ax.bar(range(len(vs)), vals, color=colors)
            for i, x in enumerate(vals):
                ax.text(i, x, f"{x:.1f}", ha="center", va="bottom", fontsize=7)
            ax.set_xticks(range(len(vs)))
            ax.set_xticklabels([SHORT[v] for v in vs], rotation=25, ha="right", fontsize=7)
            ax.set_ylabel(unit)
            if k == "heat_load":
                lo = min(vals)
                ax.set_ylim(lo * 0.97, max(vals) * 1.01)
            ax.set_title(w, fontsize=9)
    fig.subplots_adjust(bottom=0.17, hspace=0.6)
    plots.save(fig, path)


def fig_pulses(data: dict, path: str) -> None:
    bd = data["bd"]
    may = [w for w in MAY_WEEKS if w in data["weeks"]]
    fig, axes = plots.labelled("CoolHerd pulses per week by reason; dark = THI drop ≥ 1.0", nrows=1, ncols=2)
    fig.set_size_inches(11, 5)
    cats = ("probe", "zone2", "zone3")
    for c in range(2):
        ax = axes[c]
        if c >= len(may):
            _empty(ax, "week not in this run")
            continue
        w = may[c]
        width = 0.38
        for i, (v, col) in enumerate(((OLD, "tab:blue"), (NEW, "tab:green"))):
            b = bd[(w, v)]
            xs = [j + (i - 0.5) * width for j in range(len(cats))]
            ax.bar(xs, [b[k][0] for k in cats], width, color=col, alpha=0.35, label=f"{SHORT[v]}: all")
            ax.bar(xs, [b[k][2] for k in cats], width, color=col, label=f"{SHORT[v]}: drop ≥ 1.0")
        ax.set_xticks(range(len(cats)))
        ax.set_xticklabels([CAT_NAMES[k] for k in cats])
        ax.set_ylabel("pulses in 7 days")
        ax.set_title(w, fontsize=9)
    h, lab = fig.axes[0].get_legend_handles_labels()
    if h:
        fig.legend(h, lab, loc="lower center", ncol=4, fontsize=7, bbox_to_anchor=(0.5, 0.06))
    fig.subplots_adjust(bottom=0.28)
    plots.save(fig, path)


def fig_sensitivity(data: dict, path: str) -> None:
    m, bd, sens, sw = data["matrix"], data["bd"], data["sens"], data["sens_week"]
    fig, axes = plots.labelled(f"Sensitivity ({sw or SENS_WEEK}): CoolHerd vs THI-only, % change", nrows=1, ncols=2)
    fig.set_size_inches(11, 5.5)
    rows = []
    if sw and (sw, "thi_only") in m:
        rows.append(("unchanged shed", {v: (m[(sw, v)], bd[(sw, v)]) for v in ("thi_only", OLD, NEW)}))
    rows += list(sens.items())
    for ax, k, name in ((axes[0], "water_sprayed_l", "water sprayed"), (axes[1], "heat_load", "heat load")):
        if not rows:
            _empty(ax, "no sensitivity runs")
            continue
        ys = range(len(rows))
        for v, col, mark, face in ((OLD, "tab:blue", "s", "none"), (NEW, "tab:green", "o", "tab:green")):
            vals = [pct(r[v][0][k], r["thi_only"][0][k]) for _, r in rows]
            ax.scatter([x if x is not None else 0.0 for x in vals], ys, edgecolors=col, facecolors=face,
                       marker=mark, s=55 if face == "none" else 25, label=SHORT[v])
        ax.axvline(0, color="0.5", lw=0.8)
        ax.set_yticks(list(ys))
        ax.set_yticklabels([label for label, _ in rows], fontsize=8)
        ax.invert_yaxis()
        ax.set_xlabel(f"{name}: (coolherd − thi_only) / thi_only, %")
    h, lab = axes[0].get_legend_handles_labels()
    if h:
        fig.legend(h, lab, loc="lower center", ncol=2, fontsize=8, bbox_to_anchor=(0.5, 0.05))
    fig.subplots_adjust(left=0.15, wspace=0.5, bottom=0.27)
    plots.save(fig, path)


def main() -> None:
    t0 = time.time()
    shed = with_fit(DEMO_SHED)
    cfg = ch.config_default()
    if (cfg.delta_d, cfg.delta_max_d) != (DELTA_D, DELTA_MAX_D):
        raise SystemExit(f"config_default() gate is {cfg.delta_d}/{cfg.delta_max_d}, this report is for "
                         f"{DELTA_D}/{DELTA_MAX_D}")
    out_dir = "docs/results"
    data = collect(WEEKS, shed, 7, csv_dir=os.path.join("results", "delta_choice"))
    print(f"runs: {time.time() - t0:.1f} s")
    write_report(data, os.path.join(out_dir, "delta_choice.md"))
    fig_bars(data, os.path.join(out_dir, "fig_delta_choice.png"))
    fig_pulses(data, os.path.join(out_dir, "fig_delta_choice_pulses.png"))
    fig_sensitivity(data, os.path.join(out_dir, "fig_delta_choice_sensitivity.png"))
    print(f"done: {out_dir}/delta_choice.md and 3 figures, {time.time() - t0:.1f} s")


if __name__ == "__main__":
    main()
