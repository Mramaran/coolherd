"""Post-hoc season study at the shipped fog gate Δ = 1.0 THI in zone 2 and zone 3 (delta_d = delta_max_d = 10).

SIL: same C source on PC, shed simulated; nothing produced here is a measurement. The gate was chosen on
2026-12-08 after seeing simulated results, so this study is post hoc. It replays the same pre-registered
weather, cities, season, shed and seed as host/sil/season.py (docs/results/season.md, Δ = 2), which stays
the pre-registered result; this module only adds the Δ = 1 / 1 CoolHerd and a city-by-city comparison.

CLI: `python -m host.sil.season_delta1` writes docs/results/season_delta1.md and two figures.
"""
import sys
import time

from host.sil import delta_choice, season
from host.sil.season import (BASELINES, RESULTS_DIR, SEASON_CITIES, SEASON_DAYS, SEASON_START,
                             afternoon_rh, fig_rh, fig_savings, run_season, season_path, season_totals,
                             verdict, write_season_report)
from host.twin.sheds import DEMO_SHED, with_fit
from host.twin.weather import WeatherError

NEW, OLD = delta_choice.NEW, delta_choice.OLD            # "coolherd_1_1", "coolherd_d2"
CONTROLLERS = BASELINES + (OLD, NEW)
REPORT = f"{RESULTS_DIR}/season_delta1.md"
FIGURES = ("fig_season_delta1_savings.png", "fig_season_delta1_rh.png")

CONTROLLERS_NOTE = (
    f"(the same C source as the firmware, `config_default()` with the gate set to `delta_d` = "
    f"{delta_choice.DELTA_D}, `delta_max_d` = {delta_choice.DELTA_MAX_D}: Δ = {delta_choice.DELTA_D / 10:.1f} "
    f"THI points in zone 2 and {delta_choice.DELTA_MAX_D / 10:.1f} in zone 3, the shipped default since "
    "2026-12-08; the baselines do not use the gate). **Post hoc:** this gate was chosen after seeing simulated "
    "results, so this report is not pre-registered; the pre-registered season result is "
    "[season.md](season.md) at Δ = 2.")


def as_coolherd(result, variant: str) -> dict:
    """The season result with `variant` playing "coolherd", so season.py's report functions apply."""
    out = {}
    for (c, v), daily in result.items():
        if v in BASELINES:
            out[(c, v)] = daily
        elif v == variant:
            out[(c, "coolherd")] = daily
    return out


def _pct(new: float, old: float) -> str:
    return "n/a" if old == 0 else f"{(new - old) / old * 100:+.0f} %"


def comparison_lines(result, cities: list[str]) -> list[str]:
    """City-by-city CoolHerd Δ = 1 / 1 against the pre-registered Δ = 2, same runs."""
    r1, r2 = as_coolherd(result, NEW), as_coolherd(result, OLD)
    L = ["## Δ = 1 / 1 against the pre-registered Δ = 2", "",
         "Both CoolHerd columns come from the same run set (same weather, seed, shed and baselines); only the "
         "gate differs.", "",
         "| city | water L, Δ=2 | water L, Δ=1 | change | heat_load_adj Δ=2 / Δ=1 "
         "| hours above THI 78 Δ=2 / Δ=1 | verdict Δ=2 / Δ=1 |",
         "|" + "---|" * 7]
    w1s = w2s = 0.0
    for c in cities:
        t1, t2 = season_totals(r1[(c, "coolherd")]), season_totals(r2[(c, "coolherd")])
        w1s, w2s = w1s + t1["water_l"], w2s + t2["water_l"]
        v1, v2 = verdict(r1, c)[0], verdict(r2, c)[0]
        L.append(f"| {c} | {t2['water_l']:.0f} | {t1['water_l']:.0f} | {_pct(t1['water_l'], t2['water_l'])} "
                 f"| {t2['heat_load_adj']:.1f} / {t1['heat_load_adj']:.1f} "
                 f"| {t2['hours_above_78']:.0f} / {t1['hours_above_78']:.0f} "
                 f"| {'saves' if v2 else 'does not save'} / {'saves' if v1 else 'does not save'} |")
    n1 = sum(verdict(r1, c)[0] for c in cities)
    n2 = sum(verdict(r2, c)[0] for c in cities)
    L += ["", f"Across all {len(cities)} cities CoolHerd sprays {w1s:.0f} L at Δ = 1 / 1 against {w2s:.0f} L at "
          f"Δ = 2 ({_pct(w1s, w2s)}); it passes the water rule in {n1} of {len(cities)} cities at Δ = 1 / 1 "
          f"and {n2} of {len(cities)} at Δ = 2."]
    return L


def write_report(result, rh: dict[str, float], path: str = REPORT) -> None:
    cities = [c.key for c in SEASON_CITIES if (c.key, NEW) in result] or season._cities_of(result)
    write_season_report(as_coolherd(result, NEW), rh, path,
                        title="Season-long water comparison across cities at Δ = 1 / 1 (SIL, post hoc)",
                        controllers_note=CONTROLLERS_NOTE, extra=comparison_lines(result, cities),
                        figures=FIGURES)


def run_all() -> None:
    t0 = time.time()
    cities = {c.key: (season_path(c), SEASON_START) for c in SEASON_CITIES}
    result = run_season(cities, CONTROLLERS, with_fit(DEMO_SHED), SEASON_DAYS)
    rh = {k: afternoon_rh(p, SEASON_START, SEASON_DAYS) for k, (p, _) in cities.items()}
    write_report(result, rh)
    r1 = as_coolherd(result, NEW)
    fig_savings(r1, f"{RESULTS_DIR}/{FIGURES[0]}", title="Water saved by CoolHerd per day, season, Δ = 1 / 1 (post hoc)")
    fig_rh(r1, rh, f"{RESULTS_DIR}/{FIGURES[1]}", title="Water saved vs thi_only against afternoon RH, Δ = 1 / 1 (post hoc)")
    print(f"done in {time.time() - t0:.0f} s")


def main(argv: list[str]) -> int:
    if argv:
        print("usage: python -m host.sil.season_delta1", file=sys.stderr)
        return 2
    try:
        run_all()
    except WeatherError as e:
        print(f"error: {e}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
