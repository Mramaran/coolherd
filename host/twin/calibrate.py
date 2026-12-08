"""Calibration of the shed twin against the published ranges of proposal ref [4] (Raichur, April-May 2022).

Fits k_surf, k_mass, spray rate and duty on a fixed grid; then runs CoolHerd in the demo shed with the
fitted k_surf and k_mass. SIL: same C source on PC, shed simulated.

Unlike the plant modules (plant.py, psychro.py, weather.py, sheds.py), which never import the controller
binding, this module drives the C controller through host.sil.run for its step-3 runs.
"""
import dataclasses
import json
import multiprocessing
import os
import time
from typing import Callable

from host import coolherd_ffi as ch
from host.sil import plots
from host.sil.metrics import summarise
from host.sil.run import LABEL, run
from host.twin import psychro
from host.twin.sheds import CAL_SHED, DEMO_SHED
from host.twin.weather import load

TARGETS = {"cooling": (2.6, 9.2), "rh_rise": (13.0, 47.0), "thi_drop": (0.3, 1.5)}
QUANTITY = {"cooling": "cooling (t_out - t_in, °C)", "rh_rise": "RH rise (rh_in - rh_out, points)",
            "thi_drop": "THI drop (THI_out - THI_in)"}

TZ_OFFSET_S = 19800
AFTERNOON = (12 * 3600, 16 * 3600)
FOG_WINDOW = (10 * 3600, 17 * 3600)
FOG_PERIOD_S = 240
SAMPLE_S = 10
SAMPLES_PER_DAY = 8640

K_SURF = (0.0, 0.0005, 0.001, 0.002, 0.004)
K_MASS = (1.0, 2.0, 3.0, 5.0)
SPRAY_L_PER_H = (33.0, 66.0, 144.0)
DUTY = (0.2, 0.5, 1.0)

WEEKS = {"Raichur": "data/weather/raichur_2022-05-01.csv",
         "Chennai": "data/weather/chennai_2022-05-01.csv"}
DAYS = 7
SEED = 1

JSON_PATH = "host/twin/calibration.json"
MD_PATH = "docs/results/calibration.md"
PNG_PATH = "docs/results/fig_calibration.png"


def afternoon(rows) -> list[dict]:
    acc: dict[int, list[float]] = {}
    for r in rows:
        local = r.t + TZ_OFFSET_S
        if not (AFTERNOON[0] <= local % 86400 < AFTERNOON[1]):
            continue
        a = acc.setdefault(local // 86400, [0.0, 0.0, 0.0, 0])
        a[0] += r.t_out - r.t_in
        a[1] += r.rh_in - r.rh_out
        a[2] += psychro.thi(r.t_out, r.rh_out) - psychro.thi(r.t_in, r.rh_in)
        a[3] += 1
    return [{"day": d, "cooling": a[0] / a[3], "rh_rise": a[1] / a[3], "thi_drop": a[2] / a[3]}
            for d, a in sorted(acc.items())]


def _distance(q: str, v: float) -> float:
    lo, hi = TARGETS[q]
    if v < lo:
        return (lo - v) / (hi - lo)
    if v > hi:
        return (v - hi) / (hi - lo)
    return 0.0


def score(days: list[dict]) -> tuple[int, float]:
    inside = 0
    dist = 0.0
    for d in days:
        ds = [_distance(q, d[q]) for q in TARGETS]
        dist += sum(ds)
        if all(x == 0.0 for x in ds):
            inside += 1
    return inside, dist


def fog_schedule(duty: float) -> Callable[[int], tuple[bool, bool]]:
    on_s = duty * FOG_PERIOD_S

    def schedule(t: int) -> tuple[bool, bool]:
        local_s = (t + TZ_OFFSET_S) % 86400
        fog = FOG_WINDOW[0] <= local_s < FOG_WINDOW[1] and ((local_s - FOG_WINDOW[0]) % FOG_PERIOD_S) < on_s
        return False, bool(fog)
    return schedule


def effective_duty(duty: float) -> float:
    on = sum(1 for s in range(0, FOG_PERIOD_S, SAMPLE_S) if s < duty * FOG_PERIOD_S)
    return on * SAMPLE_S / FOG_PERIOD_S


_WEATHER: dict = {}


def _weather(path: str):
    if path not in _WEATHER:
        _WEATHER[path] = load(path)
    return _WEATHER[path]


def _grid():
    return [(ks, km, sp, du) for ks in K_SURF for km in K_MASS for sp in SPRAY_L_PER_H for du in DUTY]


def _grid_run(args) -> dict:
    idx, (k_surf, k_mass, spray, duty) = args
    wx = _weather(WEEKS["Raichur"])
    shed = dataclasses.replace(CAL_SHED, k_surf=k_surf, k_mass=k_mass, m_fog=spray / 3600.0)
    rows = run(wx, shed, ch.config_default(), wx.start, DAYS, SEED, schedule=fog_schedule(duty))
    days = afternoon(rows)
    inside, dist = score(days)
    return {"idx": idx, "k_surf": k_surf, "k_mass": k_mass, "m_fog_l_per_h": spray, "duty": duty,
            "days_inside": inside, "distance": dist, "days": days}


def _ctl_run(args) -> dict:
    site, delta_d, k_surf, k_mass = args
    wx = _weather(WEEKS[site])
    cfg = ch.config_default()
    cfg.delta_d = delta_d
    shed = dataclasses.replace(DEMO_SHED, k_surf=k_surf, k_mass=k_mass)
    rows = run(wx, shed, cfg, wx.start, DAYS, SEED)
    m = summarise(rows)
    per_h = SAMPLE_S / 3600 / m["days"]
    return {"site": site, "delta_d": delta_d,
            "zone23_h": sum(1 for r in rows if r.zone in (2, 3)) * per_h,
            "gain2_h": sum(1 for r in rows if r.zone >= 2 and r.gain_d >= 20) * per_h,
            "fog_h": sum(1 for r in rows if r.fog == 1) * per_h,
            "fog_gate2_h": sum(1 for r in rows if r.fog == 1 and r.why == ch.WHY_FOGGING and r.zone == 2) * per_h,
            "fog_gate3_h": sum(1 for r in rows if r.fog == 1 and r.why == ch.WHY_FOGGING and r.zone == 3) * per_h,
            "fog_probe_h": sum(1 for r in rows if r.fog == 1 and r.why == ch.WHY_PROBE) * per_h,
            "fog_other_h": sum(1 for r in rows if r.fog == 1 and r.why not in (ch.WHY_FOGGING, ch.WHY_PROBE)) * per_h,
            "pulses": m["pulses"], "heat_load": m["heat_load"], "water_sprayed_l": m["water_sprayed_l"]}


def _sort_key(r: dict):
    return (-r["days_inside"], r["distance"], r["idx"])


def _per_quantity(days: list[dict]) -> dict:
    out = {}
    for q, (lo, hi) in TARGETS.items():
        vals = [d[q] for d in days]
        out[q] = {"inside": sum(1 for v in vals if lo <= v <= hi),
                  "below": sum(1 for v in vals if v < lo),
                  "above": sum(1 for v in vals if v > hi),
                  "min": min(vals), "max": max(vals), "mean": sum(vals) / len(vals)}
    return out


def _fmt_ranges(pq: dict, q: str) -> str:
    return f"{pq[q]['min']:.2f}–{pq[q]['max']:.2f}"


def _days(n: int) -> str:
    return f"{n} day" if n == 1 else f"{n} days"


def _edges(best: dict, results: list[dict], rank: dict) -> str:
    def row(**kv):
        key = {k: best[k] for k in ("k_surf", "k_mass", "m_fog_l_per_h", "duty")} | kv
        return next(r for r in results if all(r[k] == v for k, v in key.items()))

    def desc(r):
        return (f"rank {rank[r['idx']]}, {_days(r['days_inside'])} inside, distance {r['distance']:.3f}")

    axes = (("k_surf", K_SURF, "max"), ("k_mass", K_MASS, "min"), ("m_fog_l_per_h", SPRAY_L_PER_H, "max"))
    on_edge = []
    detail = []
    for name, values, side in axes:
        edge = max(values) if side == "max" else min(values)
        if best[name] != edge:
            continue
        label = "spray" if name == "m_fog_l_per_h" else name
        unit = " L/h" if name == "m_fog_l_per_h" else ""
        on_edge.append(f"{label} ({side} {edge:g}{unit})")
        inward = sorted(values, reverse=(side == "max"))[1:]
        steps = [row(**{name: v}) for v in inward]
        detail.append(f"moving {label} inward from {edge:g} to "
                      + ", ".join(f"{v:g} gives {desc(r)}" for v, r in zip(inward, steps)))
    if not on_edge:
        return "The chosen row is not on the edge of the fixed grid. "
    return ("The chosen row is on the edge of the fixed grid for " + ", ".join(on_edge)
            + f" (chosen row: {desc(best)}; " + "; ".join(detail)
            + "), so the score may still improve beyond those edges; the grid was fixed before the run "
              "and was not extended. ")


def _first_paragraph(best: dict, results: list[dict], pq: dict) -> str:
    ranked = sorted(results, key=_sort_key)
    rank = {r["idx"]: i for i, r in enumerate(ranked, 1)}
    duty_eff = effective_duty(best["duty"])
    n_in = best["days_inside"]
    s = (f"Chosen calibration: k_surf = {best['k_surf']:g}, k_mass = {best['k_mass']:g}, spray "
         f"{best['m_fog_l_per_h']:g} L/h, duty {best['duty']:g} (effective {duty_eff:.3f} after 10 s "
         f"sampling). With these values {n_in} of the 7 Raichur days (1–7 May 2022, "
         f"12:00–16:00 IST means) {'falls' if n_in == 1 else 'fall'} inside all three published ranges of "
         f"ref [4]; summed distance outside the ranges {best['distance']:.3f} range-widths. ")
    misses = []
    for q in TARGETS:
        p = pq[q]
        if p["inside"] < 7:
            lo, hi = TARGETS[q]
            parts = []
            if p["above"]:
                parts.append(f"above the range on {p['above']} of 7 days")
            if p["below"]:
                parts.append(f"below the range on {p['below']} of 7 days")
            misses.append(f"{QUANTITY[q]}, {' and '.join(parts)} (daily values "
                          f"{_fmt_ranges(pq, q)} against {lo:g}–{hi:g})")
    if n_in == 7:
        s += ("By the acceptance criterion of spec section 3.2 (inside all three ranges) the twin is "
              "accepted: all three quantities are inside their ranges on all 7 days. ")
    else:
        s += (f"By the acceptance criterion of spec section 3.2 (inside all three ranges) the twin is not "
              f"accepted: only {n_in} of 7 days {'is' if n_in == 1 else 'are'} inside all three"
              f"{', and that day is marginal' if n_in == 1 else ''}. The quantity that misses is "
              + "; ".join(misses) + ". ")
    top = max(r["days_inside"] for r in results)
    if top == 0:
        s += "No row of the 180-row grid puts all three quantities inside their ranges on any day. "
    else:
        n_top = sum(1 for r in results if r["days_inside"] == top)
        s += (f"The best any of the 180 grid rows achieves is {top} of 7 days inside all three ranges "
              f"({n_top} {'row reaches' if n_top == 1 else 'rows reach'} it). ")
    s += _edges(best, results, rank)
    alt = min(results, key=lambda r: (r["distance"], r["idx"]))
    if alt["idx"] != best["idx"]:
        pa = _per_quantity(alt["days"])
        s += (f"The lowest-distance alternative is rank {rank[alt['idx']]}: k_surf {alt['k_surf']:g}, "
              f"k_mass {alt['k_mass']:g}, {alt['m_fog_l_per_h']:g} L/h, duty {alt['duty']:g}, distance "
              f"{alt['distance']:.3f}, with THI drop inside on {pa['thi_drop']['inside']} of 7 days but "
              f"cooling inside on {pa['cooling']['inside']} and RH rise on {pa['rh_rise']['inside']}. ")
    thi_ok = [r for r in results if _per_quantity(r["days"])["thi_drop"]["inside"] == 7]
    if thi_ok:
        s += (f"Of the {len(thi_ok)} grid rows that keep the THI drop inside its range on all 7 days, the "
              f"most days with cooling inside is "
              f"{max(_per_quantity(r['days'])['cooling']['inside'] for r in thi_ok)} and the most days with "
              f"RH rise inside is {max(_per_quantity(r['days'])['rh_rise']['inside'] for r in thi_ok)}. ")
    best_case = psychro.thi(39.8, 19.0) - psychro.thi(30.6, 66.0)
    s += (f"Under this project's THI formula the trial's own best-case endpoints (39.8 °C / 19 % outside, "
          f"30.6 °C / 66 % inside) give a THI drop of {best_case:.2f}, above the published "
          f"{TARGETS['thi_drop'][1]:g}, so the three published ranges may not be mutually consistent under "
          f"this THI definition.")
    return s


def _md_table(header: list[str], rows: list[list[str]]) -> str:
    out = ["| " + " | ".join(header) + " |", "|" + "|".join("---" for _ in header) + "|"]
    out += ["| " + " | ".join(r) + " |" for r in rows]
    return "\n".join(out)


def _report(results: list[dict], best: dict, step3: list[dict]) -> str:
    pq = _per_quantity(best["days"])
    ranked = sorted(results, key=_sort_key)
    lines = [LABEL, "", "# Calibration of the shed twin against the published trial ranges", "",
             _first_paragraph(best, results, pq), ""]
    lines += ["## Targets", "",
              "Published ranges of proposal ref [4] (Raichur, April–May 2022), compared with the mean "
              "of each simulated afternoon (12:00–16:00 IST) in the calibration shed replaying Raichur "
              "1–7 May 2022 (Open-Meteo hourly weather), seed 1, no fans:", ""]
    lines.append(_md_table(["quantity", "low", "high"],
                           [[QUANTITY[q], f"{lo:g}", f"{hi:g}"] for q, (lo, hi) in TARGETS.items()]))
    lines += ["",
              "Spray rate and duty are part of the fit because the trial's fogging on and off times "
              "and its delivered spray rate are not published. The fog schedule is fixed: fog from "
              "10:00 to 17:00 IST for the first duty × 240 s of every 240 s period. Samples are 10 s "
              "apart, so the effective duty is quantised: "
              + ", ".join(f"{d:g} → {effective_duty(d):.3f}" for d in DUTY) + ". "
              "Score: days inside all three ranges (higher is better), then the sum over days and "
              "quantities of the distance outside the range in range-widths (lower is better); ties "
              "keep grid order. The grid is the one fixed before the run and was not extended.", ""]
    lines += ["## Full grid (180 rows, sorted by score)", ""]
    trows = []
    for rank, r in enumerate(ranked, 1):
        p = _per_quantity(r["days"])
        trows.append([str(rank), f"{r['k_surf']:g}", f"{r['k_mass']:g}", f"{r['m_fog_l_per_h']:g}",
                      f"{r['duty']:g}", str(r["days_inside"]), f"{r['distance']:.3f}",
                      f"{p['cooling']['mean']:.2f} ({p['cooling']['inside']})",
                      f"{p['rh_rise']['mean']:.1f} ({p['rh_rise']['inside']})",
                      f"{p['thi_drop']['mean']:.2f} ({p['thi_drop']['inside']})"])
    lines.append(_md_table(["rank", "k_surf", "k_mass", "spray L/h", "duty", "days inside all three",
                            "distance", "cooling mean (days in)", "RH rise mean (days in)",
                            "THI drop mean (days in)"], trows))
    lines += ["", "## Chosen row", "",
              f"k_surf = {best['k_surf']:g}, k_mass = {best['k_mass']:g}, spray {best['m_fog_l_per_h']:g} L/h, "
              f"duty {best['duty']:g}; days inside all three = {best['days_inside']}; distance = "
              f"{best['distance']:.3f}. Written to `host/twin/calibration.json`.", ""]
    lines.append(_md_table(["local day", "cooling °C", "RH rise points", "THI drop"],
                           [[str(i + 1), f"{d['cooling']:.2f}", f"{d['rh_rise']:.1f}", f"{d['thi_drop']:.2f}"]
                            for i, d in enumerate(best["days"])]))
    lines.append("")
    for q, (lo, hi) in TARGETS.items():
        p = pq[q]
        lines.append(f"- {QUANTITY[q]}: inside {lo:g}–{hi:g} on {p['inside']} of 7 days "
                     f"({p['below']} below, {p['above']} above; daily values {_fmt_ranges(pq, q)}).")
    lines += ["", "## CoolHerd in the demo shed with the fitted k_surf and k_mass", "",
              "Demo shed with only k_surf and k_mass replaced by the fit (it keeps its own 110 L/h "
              "spray; duty does not apply because the controller drives the shed). Default "
              "configuration except delta_d (delta_max_d stays 10), seed 1, 7 days from 00:00 IST "
              "1 May 2022. \"Hours with predicted gain ≥ 2\" counts samples with zone ≥ 2 and "
              "gain_d ≥ 20 (spec section 7, risk 2). Fog on-time counts samples with fog = 1 "
              "(pulses 6 samples on, 24 off; a started pulse runs its full cycle even if the gate closes, and only "
              "a drop to zone < 2 or a sensor fault cancels it), split by the controller's reason code: fogging "
              "through the zone 2 gate (delta_d), fogging through the zone 3 gate (delta_max_d = 10), "
              "and probe pulses. All values per day.", ""]
    lines.append(_md_table(
        ["week", "delta_d", "zone 2 or 3 h/day", "hours with predicted gain ≥ 2 h/day", "fog on-time h/day",
         "of which zone 2 gate", "of which zone 3 gate", "of which probe", "of which other",
         "pulses/day", "heat_load (THI·h above 72 per day)", "water_sprayed_l"],
        [[s["site"], str(s["delta_d"]), f"{s['zone23_h']:.2f}", f"{s['gain2_h']:.2f}", f"{s['fog_h']:.2f}",
          f"{s['fog_gate2_h']:.2f}", f"{s['fog_gate3_h']:.2f}", f"{s['fog_probe_h']:.2f}", f"{s['fog_other_h']:.2f}",
          f"{s['pulses']:.1f}", f"{s['heat_load']:.2f}", f"{s['water_sprayed_l']:.1f}"] for s in step3]))
    r20 = next(s for s in step3 if s["site"] == "Raichur" and s["delta_d"] == 20)
    passed = r20["gain2_h"] >= 1.0 and r20["fog_h"] > 0.0
    lines += ["", ("In the Raichur week with delta_d = 20 (Δ = 2 THI), fog "
                   + ("did" if passed else "did not")
                   + f" pass the Δ = 2 gate for at least one hour a day on average: predicted gain ≥ 2 "
                   f"in zone 2 or 3 for {r20['gain2_h']:.2f} h/day, fog on-time {r20['fog_h']:.2f} h/day "
                   f"(of which {r20['fog_gate2_h']:.2f} h/day through the zone 2 gate, "
                   f"{r20['fog_gate3_h']:.2f} h/day through the zone 3 gate and "
                   f"{r20['fog_probe_h']:.2f} h/day probe pulses)."),
              ""]
    return "\n".join(lines)


def _figure(best: dict) -> None:
    fig, axes = plots.labelled(
        f"Chosen row: k_surf={best['k_surf']:g}, k_mass={best['k_mass']:g}, "
        f"spray {best['m_fog_l_per_h']:g} L/h, duty {best['duty']:g} (Raichur 1–7 May 2022)", 1, 3)
    days = list(range(1, len(best["days"]) + 1))
    for ax, (q, (lo, hi)) in zip(axes, TARGETS.items()):
        vals = [d[q] for d in best["days"]]
        ax.axhspan(lo, hi, color="tab:green", alpha=0.2, label="published range")
        ax.plot(days, vals, "o-", color="tab:blue", label="twin, 12:00–16:00 mean")
        ax.set_title(QUANTITY[q], fontsize=9)
        ax.set_xlabel("day of May 2022")
        ax.set_xticks(days)
        top = max(hi, max(vals))
        bottom = min(lo, min(vals))
        pad = 0.1 * (top - bottom) or 1.0
        ax.set_ylim(bottom - pad, top + pad)
    axes[0].legend(fontsize=7, loc="best")
    plots.save(fig, PNG_PATH)


def main() -> None:
    t0 = time.monotonic()
    grid = list(enumerate(_grid()))
    with multiprocessing.Pool(min(16, os.cpu_count() or 1)) as pool:
        results = pool.map(_grid_run, grid, chunksize=1)
        best = sorted(results, key=_sort_key)[0]
        jobs = [(site, dd, best["k_surf"], best["k_mass"]) for site in WEEKS for dd in (20, 10)]
        step3 = pool.map(_ctl_run, jobs, chunksize=1)
    wall = time.monotonic() - t0
    with open(JSON_PATH, "w", encoding="utf-8") as f:
        json.dump({"label": LABEL, "k_surf": best["k_surf"], "k_mass": best["k_mass"],
                   "m_fog_l_per_h": best["m_fog_l_per_h"], "duty": best["duty"],
                   "days_inside": best["days_inside"], "distance": best["distance"]}, f, indent=2)
        f.write("\n")
    os.makedirs(os.path.dirname(MD_PATH), exist_ok=True)
    with open(MD_PATH, "w", encoding="utf-8") as f:
        f.write(_report(results, best, step3))
    _figure(best)
    print(f"{len(results)} grid runs + {len(step3)} controller runs in {wall:.1f} s")
    print(json.dumps({k: best[k] for k in ("k_surf", "k_mass", "m_fog_l_per_h", "duty", "days_inside", "distance")}))
    print(f"-> {JSON_PATH}, {MD_PATH}, {PNG_PATH}")


if __name__ == "__main__":
    main()
