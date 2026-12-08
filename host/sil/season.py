"""Ten-city 2022 hot-season study (pre-registered): weather fetch, per-day SIL runs, season totals,
water savings against each baseline, per-city verdict, Markdown report and figures.

CLI: `python -m host.sil.season fetch` downloads the season weather; `python -m host.sil.season run`
simulates every city and controller and writes docs/results/season.md and two figures.
"""
import math
import multiprocessing
import os
import statistics
import sys
import time
from dataclasses import dataclass

from host.sil import compare, plots
from host.sil.compare import week_start
from host.sil.metrics import RATINGS, summarise
from host.sil.run import SAMPLES_PER_DAY, iter_run
from host.twin.sheds import DEMO_SHED, with_fit
from host.twin.weather import (WeatherError, check_season_coverage, fetch, geocode,
                               grid_cell, load)

SEASON_START = "2022-03-01"
SEASON_DAYS = 122
FETCH_END = "2022-07-01"
SEASON_CONTROLLERS = ("timer", "thermostat", "thi_only", "coolherd")
HEAT_TOLERANCE = 0.02
BASELINES = ("timer", "thermostat", "thi_only")
RH_HOURS = (12, 13, 14, 15, 16)
RESULTS_DIR = "docs/results"
SPEC = "../superpowers/specs/2026-12-08-season-multicity-design.md"


@dataclass(frozen=True)
class City:
    key: str
    town: str
    state: str
    lat: float | None   # None = geocode
    lon: float | None


SEASON_CITIES = (
    City("bikaner", "Bikaner", "Rajasthan", None, None),
    City("ludhiana", "Ludhiana", "Punjab", None, None),
    City("karnal", "Karnal", "Haryana", None, None),
    City("anand", "Anand", "Gujarat", None, None),
    City("mathura", "Mathura", "Uttar Pradesh", None, None),
    City("bhopal", "Bhopal", "Madhya Pradesh", None, None),
    City("nagpur", "Nagpur", "Maharashtra", None, None),
    City("guntur", "Guntur", "Andhra Pradesh", None, None),
    City("raichur", "Raichur", "Karnataka", 16.2012, 77.3245),
    City("chennai", "Chennai", "Tamil Nadu", 13.08, 80.27),
)


def season_path(city: City) -> str:
    return f"data/weather/{city.key}_2022-03-01_season.csv"


def _fixed(city: City) -> bool:
    return city.lat is not None


def readme_rows(cities, geocoded: dict[str, tuple[float, float]] | None = None) -> list[str]:
    rows = []
    for c in cities:
        path = season_path(c)
        glat, glon = grid_cell(path)
        if _fixed(c):
            requested, origin = f"{c.lat} N, {c.lon} E", "existing"
        else:
            got = (geocoded or {}).get(c.key)
            requested = f"{got[0]} N, {got[1]} E" if got else "geocoded (not recorded)"
            origin = "geocoded (Open-Meteo)"
        rows.append(f"| {os.path.basename(path)} | {c.town} | {c.state} | {requested} | {origin} "
                    f"| {glat} N, {glon} E | {SEASON_START} to {FETCH_END} |")
    return rows


def _variant(name: str):
    """Config edit for a controller name: the pre-registered set, else the post-hoc Δ set."""
    if name in compare.VARIANTS:
        return compare.VARIANTS[name]
    from host.sil import delta_choice
    if name in delta_choice.VARIANTS:
        return delta_choice.VARIANTS[name]
    raise KeyError(f"unknown controller variant {name!r}")


def simulate_city(path: str, date: str | None, variant: str, shed, days: float,
                  seed: int = 1) -> list[dict[str, float]]:
    """One summary per simulated day; at most one day of rows is held at a time."""
    w = load(path)
    start = week_start(w, date)
    if days >= 1:
        check_season_coverage(w, start, days, path)
    cfg = compare.make_config(_variant(variant))
    daily: list[dict[str, float]] = []
    block: list = []
    for row in iter_run(w, shed, cfg, start, days, seed):
        block.append(row)
        if len(block) == SAMPLES_PER_DAY:
            daily.append(summarise(block, delta=compare.DELTA))
            block = []
    if block:
        daily.append(summarise(block, delta=compare.DELTA))
    return daily


def _season_job(job: tuple) -> list[dict[str, float]]:
    return simulate_city(*job)


def run_season(cities: dict[str, tuple[str, str | None]], variants: tuple[str, ...], shed,
               days: float, seed: int = 1,
               processes: int | None = None) -> dict[tuple[str, str], list[dict]]:
    keys = [(c, v) for c in cities for v in variants]
    jobs = [(cities[c][0], cities[c][1], v, shed, days, seed) for c, v in keys]
    n = min(len(jobs), processes or os.cpu_count() or 1)
    if n <= 1:
        results = [_season_job(j) for j in jobs]
    else:
        with multiprocessing.Pool(n) as pool:
            results = pool.map(_season_job, jobs, chunksize=1)
    return dict(zip(keys, results))


def season_totals(daily: list[dict]) -> dict[str, float]:
    days = sum(d["days"] for d in daily)
    return {
        "days": days,
        "water_l": sum(d["water_sprayed_l"] * d["days"] for d in daily),
        "wasted_l": sum(d["water_wasted_l"] * d["days"] for d in daily),
        "heat_load_adj": sum(d["heat_load_adj"] * d["days"] for d in daily) / days,
        "hours_above_78": sum(d["hours_above_78"] * d["days"] for d in daily),
    }


def savings(result, city: str) -> dict[str, dict]:
    ch = result[(city, "coolherd")]
    ch_water = season_totals(ch)["water_l"]
    out = {}
    for b in BASELINES:
        base = result[(city, b)]
        base_water = season_totals(base)["water_l"]
        litres = base_water - ch_water
        per_day = [(x["water_sprayed_l"] - c["water_sprayed_l"]) * c["days"]
                   for x, c in zip(base, ch, strict=True)]
        out[b] = {"litres": litres,
                  "percent": None if base_water == 0 else litres / base_water * 100.0,
                  "daily_min": min(per_day), "daily_median": statistics.median(per_day),
                  "daily_max": max(per_day)}
    return out


def _best_baseline(result, city: str) -> tuple[float, float]:
    """Lowest season-mean heat_load_adj and lowest hours above THI 78 among the baselines."""
    t = [season_totals(result[(city, b)]) for b in BASELINES]
    return min(x["heat_load_adj"] for x in t), min(x["hours_above_78"] for x in t)


def verdict(result, city: str) -> tuple[bool, str]:
    ch = season_totals(result[(city, "coolherd")])
    reasons = []
    for b in BASELINES:
        bw = season_totals(result[(city, b)])["water_l"]
        if not ch["water_l"] < bw:
            reasons.append(f"did not use less water than {b} ({ch['water_l']:.0f} L vs {bw:.0f} L)")
    best_heat, _ = _best_baseline(result, city)
    if ch["heat_load_adj"] > (1 + HEAT_TOLERANCE) * best_heat:
        excess = (ch["heat_load_adj"] / best_heat - 1) * 100.0
        reasons.append(f"heat load {excess:.1f} % above the best baseline "
                       f"(limit {HEAT_TOLERANCE * 100:.0f} %)")
    if reasons:
        return False, "; ".join(reasons)
    return True, "less water than all three baselines, heat load within tolerance"


def afternoon_rh(path: str, date: str, days: int) -> float:
    w = load(path)
    start = week_start(w, date)
    vals = [w.at(start + d * 86400 + h * 3600).rh_out for d in range(days) for h in RH_HOURS]
    return sum(vals) / len(vals)


def _ranks(vals: list[float]) -> list[float]:
    order = sorted(range(len(vals)), key=lambda i: vals[i])
    ranks = [0.0] * len(vals)
    i = 0
    while i < len(order):
        j = i
        while j + 1 < len(order) and vals[order[j + 1]] == vals[order[i]]:
            j += 1
        for k in range(i, j + 1):
            ranks[order[k]] = (i + j) / 2 + 1
        i = j + 1
    return ranks


def cooling_cost_sentence(result, cities: list[str]) -> str:
    """Cities where CoolHerd's season heat_load_adj is above the best baseline, from the data."""
    over = []
    for c in cities:
        bh, bhr = _best_baseline(result, c)
        ch = season_totals(result[(c, "coolherd")])
        if ch["heat_load_adj"] > bh:
            over.append(((ch["heat_load_adj"] / bh - 1) * 100.0, ch["hours_above_78"] - bhr))
    limit = f"The verdict rule accepts up to {HEAT_TOLERANCE * 100:.0f} %."
    if not over:
        return (f"In none of {len(cities)} cities is CoolHerd's season heat_load_adj above the best baseline. "
                + limit)
    pct = [p for p, _ in over]
    hrs = [h for _, h in over]
    return (f"CoolHerd cools slightly less than the best baseline: its season heat_load_adj is above the best "
            f"baseline in {len(over)} of {len(cities)} cities ({min(pct):.1f} % to {max(pct):.1f} %), with "
            f"{min(hrs):.0f} to {max(hrs):.0f} extra hours above THI 78 over the season in those cities. "
            + limit)


def timer_overspray_sentence(result, cities: list[str]) -> str:
    worst = min(((savings(result, c)["timer"]["daily_min"], c) for c in cities))
    if worst[0] < 0:
        return (f"On some days CoolHerd sprays more than the timer: the most negative daily saving against the "
                f"timer is {worst[0]:.1f} L ({worst[1]}).")
    return ("There is no day in any city on which CoolHerd sprays more than the timer "
            f"(smallest daily saving against the timer {worst[0]:.1f} L, {worst[1]}).")


def rh_relation_sentence(result, rh: dict[str, float], cities: list[str]) -> str:
    pts = [(rh[c], savings(result, c)["thi_only"]["percent"], c) for c in cities if c in rh]
    pts = [p for p in pts if p[1] is not None]
    if len(pts) < 3:
        return "Too few cities with a defined saving against thi_only to compare with afternoon RH."
    dry, wet = min(pts), max(pts)
    rr, rp = _ranks([p[0] for p in pts]), _ranks([p[1] for p in pts])
    mr, mp = statistics.fmean(rr), statistics.fmean(rp)
    den = (sum((a - mr) ** 2 for a in rr) * sum((b - mp) ** 2 for b in rp)) ** 0.5
    rho = sum((a - mr) * (b - mp) for a, b in zip(rr, rp)) / den if den else float("nan")
    shape = "monotone" if math.isclose(abs(rho), 1.0, abs_tol=1e-9) else "not monotone"
    return (f"Across {len(pts)} cities the saving against thi_only is {shape} in afternoon RH "
            f"(Spearman rank correlation {rho:.2f}); the driest city ({dry[2]}, {dry[0]:.0f} % RH) saves "
            f"{dry[1]:.0f} % and the most humid ({wet[2]}, {wet[0]:.0f} % RH) saves {wet[1]:.0f} %.")


def _saved_cell(s: dict) -> str:
    pct = "n/a" if s["percent"] is None else f"{s['percent']:.0f} %"
    return f"{s['litres']:.0f} L ({pct})"


PREREG_CONTROLLERS_NOTE = (
    "(the same C source as the firmware, "
    "`config_default()` with the pre-registered gate pinned by `host/sil/compare.py` for the CoolHerd "
    f"variant (`delta_d` = {compare.PREREG_DELTA_D}, `delta_max_d` = {compare.PREREG_DELTA_MAX_D}: "
    f"Δ = {compare.PREREG_DELTA_D / 10:.1f} THI points in zone 2, {compare.PREREG_DELTA_MAX_D / 10:.1f} in zone 3); "
    "the shipped firmware default moved to 1.0 / 1.0 post hoc on 2026-12-08 and this season study was "
    "not run at that setting); no ablation variants.")


def write_season_report(result, rh: dict[str, float], path: str,
                        title: str = "Season-long water comparison across cities (SIL)",
                        controllers_note: str = PREREG_CONTROLLERS_NOTE,
                        extra: list[str] | None = None,
                        figures: tuple[str, str] = ("fig_season_savings.png", "fig_season_rh.png")) -> None:
    """`extra` lines are inserted after "Where the claim fails", before the figures."""
    cities = sorted({c for c, _ in result}, key=lambda c: [x.key for x in SEASON_CITIES].index(c)
                    if c in [x.key for x in SEASON_CITIES] else 1000)
    L = [plots.LABEL, "", f"# {title}", "",
         "The shed is a model (the twin in `host/twin/`), the weather is Open-Meteo reanalysis: gridded model "
         "output for outdoor air, not station records and not shed air. The controllers are the same C source "
         "that runs on the RA6E2, executed on the PC. Nothing in this report is a measurement. "
         "The shed calibration did not meet the spec section 3.2 acceptance criterion (only 1 of 7 Raichur days "
         "falls inside all three published ranges; the quantity that misses is the THI drop, THI_out − THI_in as "
         "the 12:00–16:00 IST mean in the calibration shed, which is above the published 0.3–1.5 on 6 of 7 days); "
         "see [calibration.md](calibration.md). Read every number below as a model result under a twin that is "
         "not accepted, not as evidence about a real shed.", "", "## Setup", "",
         f"- Season: {SEASON_START} 00:00 IST, {SEASON_DAYS} days, one continuous run per city and controller; "
         "weather is the 2022 Open-Meteo file of each city.",
         "- Cities: " + ", ".join(cities) + ".",
         "- Controllers: " + ", ".join(SEASON_CONTROLLERS) + " " + controllers_note,
         "- Shed: `DEMO_SHED` with the calibrated `k_surf` and `k_mass` from `host/twin/calibration.json` "
         "(`with_fit`); same shed, same noise seed 1 and same initial state for every run.",
         "- Pulse metrics are summarised per simulated day, so a fog pulse spanning midnight counts in both "
         "days and the 12-sample look-ahead is cut at midnight; water, heat load and hours are unaffected.",
         f"- Verdict rule: CoolHerd saves water in a city when its season water is lower than each of the three "
         f"baselines and its season-mean `heat_load_adj` is at most {HEAT_TOLERANCE * 100:.0f} % above the lowest "
         f"baseline value. The {HEAT_TOLERANCE * 100:.0f} % is a reporting threshold, not a tuned value.",
         f"- Water is the modelled sprayed volume at the rated fog output of {RATINGS['fog_l_per_h']:g} L/h "
         f"(pump {RATINGS['pump_kw']:g} kW, fans {RATINGS['fan_kw']:g} kW); it is a model value, not a meter reading.",
         "- Afternoon RH is the mean modelled outdoor RH at 12:00 to 16:00 IST over the season. "
         "Best baseline columns take, per city, the lowest value among timer, thermostat and thi_only.",
         "", "## Results", "",
         "| city | afternoon RH % | timer L | thermostat L | thi_only L | coolherd L | saved vs timer "
         "| saved vs thermostat | saved vs thi_only | daily saved vs thi_only, min / median / max L "
         "| heat_load_adj coolherd / best baseline | hours above THI 78 coolherd / best baseline | verdict |",
         "|" + "---|" * 13]
    fails = []
    for c in cities:
        tot = {v: season_totals(result[(c, v)]) for v in SEASON_CONTROLLERS}
        sv = savings(result, c)
        bh, bhr = _best_baseline(result, c)
        ok, why = verdict(result, c)
        if not ok:
            fails.append((c, why))
        q = sv["thi_only"]
        rh_c = f"{rh[c]:.0f}" if c in rh else "n/a"
        L.append(f"| {c} | {rh_c} | " + " | ".join(f"{tot[v]['water_l']:.0f}" for v in SEASON_CONTROLLERS)
                 + " | " + " | ".join(_saved_cell(sv[b]) for b in BASELINES)
                 + f" | {q['daily_min']:.1f} / {q['daily_median']:.1f} / {q['daily_max']:.1f}"
                 + f" | {tot['coolherd']['heat_load_adj']:.1f} / {bh:.1f}"
                 + f" | {tot['coolherd']['hours_above_78']:.0f} / {bhr:.0f}"
                 + f" | {'saves water' if ok else 'does not save'} |")
    L += ["", cooling_cost_sentence(result, cities), "", timer_overspray_sentence(result, cities)]
    L += ["", "## Where the claim fails", ""]
    if fails:
        L += [f"- {c}: {why}." for c, why in fails]
    else:
        L.append(f"CoolHerd saved water in all {len(cities)} cities under the rule above.")
    if extra:
        L += [""] + extra
    L += ["", "## Figures", "",
          f"- `{figures[0]}`: mean daily litres saved against each baseline, whiskers at the daily minimum and maximum.",
          f"- `{figures[1]}`: percent of water saved against `thi_only` versus afternoon RH.",
          "", rh_relation_sentence(result, rh, cities),
          "", f"Design: [{os.path.basename(SPEC)}]({SPEC})", ""]
    d = os.path.dirname(path)
    if d:
        os.makedirs(d, exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        f.write("\n".join(L))


def _cities_of(result) -> list[str]:
    seen: list[str] = []
    for c, _ in result:
        if c not in seen:
            seen.append(c)
    return seen


def _note(fig) -> None:
    fig.text(0.01, 0.04, "twin not accepted; model result", ha="left", va="bottom",
             fontsize=8, color="0.25")


def fig_savings(result, path: str, title: str = "Water saved by CoolHerd per day, season") -> None:
    cities = _cities_of(result)
    fig, axes = plots.labelled(title, nrows=1, ncols=len(BASELINES))
    for ax, b in zip(axes, BASELINES):
        sv = [savings(result, c)[b] for c in cities]
        mean = [s["litres"] / season_totals(result[(c, "coolherd")])["days"] for s, c in zip(sv, cities)]
        lo = [m - s["daily_min"] for m, s in zip(mean, sv)]
        hi = [s["daily_max"] - m for m, s in zip(mean, sv)]
        ax.bar(range(len(cities)), mean, yerr=[lo, hi], capsize=2, color="tab:blue")
        ax.axhline(0, color="k", lw=0.8)
        ax.set_xticks(range(len(cities)))
        ax.set_xticklabels(cities, rotation=60, ha="right", fontsize=7)
        ax.set_title(f"vs {b}")
        ax.set_ylabel("L per day (mean, min to max)")
    _note(fig)
    plots.save(fig, path)


def fig_rh(result, rh: dict[str, float], path: str,
           title: str = "Water saved vs thi_only against afternoon RH") -> None:
    cities = _cities_of(result)
    fig, ax = plots.labelled(title)
    skipped = []
    for c in cities:
        pct = savings(result, c)["thi_only"]["percent"]
        if pct is None or c not in rh:
            skipped.append(c)
            continue
        ax.scatter(rh[c], pct, color="tab:blue")
        ax.annotate(c, (rh[c], pct), textcoords="offset points", xytext=(4, 4), fontsize=8)
    ax.set_xlabel("mean afternoon outdoor RH, 12:00 to 16:00 IST (%)")
    ax.set_ylabel("water saved vs thi_only (%)")
    if skipped:
        fig.text(0.01, 0.07, "left out (thi_only sprayed no water): " + ", ".join(skipped), fontsize=8)
    _note(fig)
    plots.save(fig, path)


def fetch_all() -> None:
    geocoded: dict[str, tuple[float, float]] = {}
    for c in SEASON_CITIES:
        path = season_path(c)
        if os.path.exists(path):
            continue
        lat, lon = (c.lat, c.lon) if _fixed(c) else geocode(c.town, c.state)
        if not _fixed(c):
            geocoded[c.key] = (lat, lon)
        print(f"{c.key}: {lat}, {lon}", flush=True)
        fetch(lat, lon, SEASON_START, FETCH_END, path)
        w = load(path)
        check_season_coverage(w, week_start(w, SEASON_START), SEASON_DAYS, path)
    print("\n".join(readme_rows(SEASON_CITIES, geocoded)))


def run_all() -> None:
    t0 = time.time()
    cities = {c.key: (season_path(c), SEASON_START) for c in SEASON_CITIES}
    result = run_season(cities, SEASON_CONTROLLERS, with_fit(DEMO_SHED), SEASON_DAYS)
    rh = {k: afternoon_rh(p, SEASON_START, SEASON_DAYS) for k, (p, _) in cities.items()}
    write_season_report(result, rh, f"{RESULTS_DIR}/season.md")
    fig_savings(result, f"{RESULTS_DIR}/fig_season_savings.png")
    fig_rh(result, rh, f"{RESULTS_DIR}/fig_season_rh.png")
    print(f"done in {time.time() - t0:.0f} s")


def main(argv: list[str]) -> int:
    if argv not in (["fetch"], ["run"]):
        print("usage: python -m host.sil.season fetch|run", file=sys.stderr)
        return 2
    try:
        fetch_all() if argv == ["fetch"] else run_all()
    except WeatherError as e:
        print(f"error: {e}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
