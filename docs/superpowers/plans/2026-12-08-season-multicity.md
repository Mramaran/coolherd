# Season-long, multi-city water comparison Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Run timer, thermostat, THI-only and CoolHerd on 10 Indian dairy towns for every day of 1 March–30 June 2022 and publish a per-city water-saving report that also shows cooling was not given up.

**Architecture:** Weather files are geocoded and fetched once and pre-registered in `data/weather/README.md` before any season run. The SIL loop gets a streaming form (`iter_run`) so a 122-day run never holds its 1.05 M-row trace; a new `host/sil/season.py` summarises each simulated day as it finishes, runs the 40 city × controller jobs in a process pool, and writes `docs/results/season.md` plus two figures.

**Tech Stack:** Python 3 (repo `.venv`), stdlib `urllib`/`json`/`multiprocessing`, matplotlib via `host/sil/plots.py`, pytest, the existing `coolherd_ffi` controller library (built by `make lib` in `conftest.py`).

**Spec:** `docs/superpowers/specs/2026-12-08-season-multicity-design.md`

## Global Constraints

- Season: 1 March 2022 00:00 IST, 122 days, one continuous run per city and controller. Weather fetched 2022-03-01 to 2022-07-01 inclusive.
- Controllers: `timer`, `thermostat`, `thi_only`, `coolherd` from `compare.VARIANTS`; no ablations.
- Fairness: shed `with_fit(DEMO_SHED)`, noise seed 1, same initial state, `config_default()` (Δ = 2) for every run.
- Cities (town, state for geocoding): Bikaner/Rajasthan, Ludhiana/Punjab, Karnal/Haryana, Anand/Gujarat, Mathura/Uttar Pradesh, Bhopal/Madhya Pradesh, Nagpur/Maharashtra, Guntur/Andhra Pradesh; Raichur/Karnataka at 16.2012 N 77.3245 E and Chennai/Tamil Nadu at 13.08 N 80.27 E (existing coordinates, not geocoded).
- Weather: Open-Meteo Historical API through the existing `host.twin.weather.fetch`; CC BY 4.0 attribution kept in the README. No coordinates typed by hand for geocoded towns.
- Pre-registration: the README season table and the season weather files are committed **before** the first season run (Task 1 commit precedes Task 4's run).
- "Saves water" in a city: CoolHerd season water < each of the three baselines **and** CoolHerd season-mean `heat_load_adj` ≤ 1.02 × the lowest baseline season-mean `heat_load_adj`.
- Every report and figure carries `LABEL` ("SIL: same C source on PC, shed simulated") and the "twin not accepted" statement; the word "measured" never appears in the report.
- No change to the twin, calibration, `docs/results/comparison.md` or `compare.WEEKS`.

## Review Focus

1. A town name that exists in two states (geocoder returns the wrong one) → the place must match the stated state, else fail loudly. Test: `test_pick_place_requires_state_match` (Task 1).
2. A weather file that stops early or has a gap → the season run must refuse before simulating, naming the file. Test: `test_check_season_coverage_rejects_short_file` (Task 1); gaps are already rejected by `load`.
3. A baseline that sprays no water in a city → percent saved is `None` and the report prints "n/a", no division by zero. Test: `test_savings_percent_is_none_when_baseline_sprays_nothing` (Task 3).
4. CoolHerd uses less water but cools worse than the 2 % tolerance → verdict "does not save" with the heat-load reason, and the city is named under "Where the claim fails". Tests: `test_verdict_passes_within_tolerance_and_fails_beyond_it`, `test_report_names_failing_cities_and_is_labelled` (Task 3).
5. Memory on a 122-day run (≈ 1.05 M rows per run, 16 workers, ≈ 6 GB free) → the season path never materialises the full trace. Tests: `test_iter_run_is_a_generator_and_matches_run`, `test_simulate_city_returns_one_summary_per_day` (Task 2).

---

### Task 1: Geocode, fetch and pre-register the season weather

**Files:**
- Modify: `host/twin/weather.py` (geocoding, coverage check, grid cell)
- Create: `host/sil/season.py` (city table, constants, `fetch` subcommand only in this task)
- Modify: `data/weather/README.md` (new "Season files" section)
- Create: `data/weather/<key>_2022-03-01_season.csv` × 10
- Test: `host/tests/test_season.py`

**Interfaces:**
- Produces in `host/twin/weather.py`:
  - `GEO_URL = "https://geocoding-api.open-meteo.com/v1/search"`
  - `pick_place(results: list[dict], state: str) -> tuple[float, float]` — first result with `country_code == "IN"` and `admin1 == state`; otherwise raises `WeatherError` whose message names the requested state and the candidates' `admin1` values.
  - `geocode(name: str, state: str) -> tuple[float, float]` — GET `GEO_URL?name=<name>&count=10&language=en&format=json` with the existing `USER_AGENT` and 60 s timeout, then `pick_place(body["results"], state)`; missing `results` → `WeatherError`.
  - `check_season_coverage(weather: Weather, start: int, days: int, path: str) -> None` — raises `WeatherError` naming `path` unless `weather.start <= start` and `weather.end >= start + days * 86400 - 10`.
  - `grid_cell(path: str) -> tuple[float, float]` — latitude and longitude from line 2 of an Open-Meteo CSV.
- Produces in `host/sil/season.py`:
  - `SEASON_START = "2022-03-01"`, `SEASON_DAYS = 122`, `FETCH_END = "2022-07-01"`, `SEASON_CONTROLLERS = ("timer", "thermostat", "thi_only", "coolherd")`, `HEAT_TOLERANCE = 0.02`
  - `@dataclass(frozen=True) class City: key: str; town: str; state: str; lat: float | None; lon: float | None` (`None` = geocode)
  - `SEASON_CITIES: tuple[City, ...]` — the ten cities of Global Constraints, keys = lower-case town names, in the order listed there.
  - `season_path(city: City) -> str` → `f"data/weather/{city.key}_2022-03-01_season.csv"`
  - `readme_rows(cities) -> list[str]` — one markdown row per city: file, town, state, requested coordinates, `geocoded (Open-Meteo)` or `existing`, grid cell from `grid_cell`, `2022-03-01 to 2022-07-01`.
  - CLI `python -m host.sil.season fetch` — for each city whose file is missing: coordinates (fixed or `geocode`), `fetch(lat, lon, SEASON_START, FETCH_END, season_path(c))`, then `load` + `check_season_coverage(w, week_start(w, SEASON_START), SEASON_DAYS, path)`; prints `readme_rows(SEASON_CITIES)`.

- [ ] **Step 1: Write the failing tests** in `host/tests/test_season.py`

```python
import pytest
from host.twin import weather as wx
from host.sil import season

def test_pick_place_requires_state_match():
    res = [{"latitude": 1.0, "longitude": 2.0, "country_code": "IN", "admin1": "Bihar"},
           {"latitude": 22.55, "longitude": 72.95, "country_code": "IN", "admin1": "Gujarat"}]
    assert wx.pick_place(res, "Gujarat") == (22.55, 72.95)
    with pytest.raises(wx.WeatherError, match="Kerala"):
        wx.pick_place(res, "Kerala")

def test_check_season_coverage_rejects_short_file():
    w = wx.load("host/tests/fixtures/wx_small.csv")          # 3 hourly rows
    wx.check_season_coverage(w, w.start, 0, "x.csv")
    with pytest.raises(wx.WeatherError, match="x.csv"):
        wx.check_season_coverage(w, w.start, 1, "x.csv")

def test_city_table_matches_spec():
    assert [c.key for c in season.SEASON_CITIES] == ["bikaner", "ludhiana", "karnal", "anand", "mathura",
                                                    "bhopal", "nagpur", "guntur", "raichur", "chennai"]
    fixed = {c.key: (c.lat, c.lon) for c in season.SEASON_CITIES if c.lat is not None}
    assert fixed == {"raichur": (16.2012, 77.3245), "chennai": (13.08, 80.27)}
    assert season.SEASON_DAYS == 122 and season.HEAT_TOLERANCE == 0.02
```

- [ ] **Step 2: Run them to verify they fail**

Run: `.venv/bin/python -m pytest host/tests/test_season.py -v`
Expected: FAIL (`ModuleNotFoundError: host.sil.season`).

- [ ] **Step 3: Implement the Interfaces above.** Geocoding reuses the request pattern of `fetch`; no new dependencies.

- [ ] **Step 4: Run the tests to verify they pass**

Run: `.venv/bin/python -m pytest host/tests/test_season.py host/tests/test_weather.py -v`
Expected: PASS.

- [ ] **Step 5: Fetch the season files (network)**

Run: `.venv/bin/python -m host.sil.season fetch`
Expected: ten files `data/weather/*_2022-03-01_season.csv` with 2952 data rows each, and ten printed README rows. Check that each geocoded grid cell is near the named town in the named state. If a lookup fails, stop and report the candidates; never type coordinates.

- [ ] **Step 6: Add the README section.** In `data/weather/README.md`, heading `## Season files (fixed 8 December 2026, before any season run)`, a short paragraph (city rule: one district town per major dairy state plus the two existing sites; season 1 March–30 June 2022; new towns' coordinates from the Open-Meteo geocoding API filtered by state), then the printed rows under `| File | Place | State | Requested coordinates | Coordinates from | Grid cell returned | Dates fetched |`.

- [ ] **Step 7: Commit (pre-registration)**

```bash
git add host/twin/weather.py host/sil/season.py host/tests/test_season.py data/weather/README.md data/weather/*_2022-03-01_season.csv
git commit -m "data(weather): pre-register ten-city 2022 hot season before any season run"
```

---

### Task 2: Streaming SIL run and per-day season simulation

**Files:**
- Modify: `host/sil/run.py:49-79` (`run` → `iter_run` + thin `run`)
- Modify: `host/sil/season.py`
- Test: `host/tests/test_season.py`; existing `host/tests/test_run.py` and `test_compare.py` must stay green

**Interfaces:**
- Consumes: `SEASON_CONTROLLERS`, `check_season_coverage` (Task 1); `compare.VARIANTS`, `compare.make_config`, `compare.week_start`; `metrics.summarise`.
- Produces:
  - `run.iter_run(weather, shed, cfg, start, days, seed, schedule=None) -> Iterator[Row]` — today's validation and rows, yielded one at a time; `run(...)` becomes `list(iter_run(...))`.
  - `season.simulate_city(path: str, date: str | None, variant: str, shed, days: float, seed: int = 1) -> list[dict[str, float]]` — loads weather, start = `compare.week_start(w, date)`, calls `check_season_coverage` when `days >= 1`, streams `iter_run`, calls `summarise` on each block of 8640 rows and on a final partial block, returns one summary per simulated day in order.
  - `season.run_season(cities: dict[str, tuple[str, str | None]], variants: tuple[str, ...], shed, days: float, seed: int = 1, processes: int | None = None) -> dict[tuple[str, str], list[dict]]` — `cities` maps key → (path, start date), like `compare.WEEKS`; runs every pair in a `multiprocessing.Pool` of size `min(jobs, processes or cpu_count)` (serial when 1).

- [ ] **Step 1: Write the failing tests**

```python
import inspect
from host.sil import run as sil_run, compare
from host.twin.sheds import DEMO_SHED

SMALL = {"fixture": ("host/tests/fixtures/wx_small.csv", None)}

def test_iter_run_is_a_generator_and_matches_run():
    w = wx.load("host/tests/fixtures/wx_small.csv")
    it = sil_run.iter_run(w, DEMO_SHED, compare.make_config(compare.VARIANTS["coolherd"]), w.start, 1 / 24, 1)
    assert inspect.isgenerator(it)
    assert list(it) == sil_run.run(w, DEMO_SHED, compare.make_config(compare.VARIANTS["coolherd"]),
                                   w.start, 1 / 24, 1)

def test_simulate_city_returns_one_summary_per_day():
    daily = season.simulate_city("host/tests/fixtures/wx_small.csv", None, "timer", DEMO_SHED, 2 / 24)
    assert len(daily) == 1 and daily[0]["days"] == pytest.approx(2 / 24)

def test_run_season_covers_every_controller():
    r = season.run_season(SMALL, season.SEASON_CONTROLLERS, DEMO_SHED, 2 / 24)
    assert set(r) == {("fixture", v) for v in season.SEASON_CONTROLLERS}
```

- [ ] **Step 2: Run to verify they fail**

Run: `.venv/bin/python -m pytest host/tests/test_season.py -v`
Expected: FAIL (`AttributeError: ... iter_run`).

- [ ] **Step 3: Implement `iter_run`, the thin `run`, `simulate_city` and `run_season`.** `simulate_city` holds at most one day of rows at a time.

- [ ] **Step 4: Run the full suite**

Run: `.venv/bin/python -m pytest host/tests -q`
Expected: all pass (existing run/compare tests prove `run` is unchanged).

- [ ] **Step 5: Commit**

```bash
git add host/sil/run.py host/sil/season.py host/tests/test_season.py
git commit -m "feat(sil): streaming run and per-day season simulation"
```

---

### Task 3: Season totals, savings, verdict, report and figures

**Files:**
- Modify: `host/sil/season.py`
- Test: `host/tests/test_season.py`

**Interfaces:**
- Consumes: `run_season` result `dict[(city, variant), list[daily summary]]` (Task 2); `plots.labelled`, `plots.save`, `plots.LABEL`; `SEASON_CITIES`, `season_path`, `SEASON_START`, `SEASON_DAYS` (Task 1).
- Produces:
  - `season_totals(daily: list[dict]) -> dict[str, float]` — `days` (Σ `days`), `water_l` (Σ `water_sprayed_l`·`days`), `wasted_l` (Σ `water_wasted_l`·`days`), `heat_load_adj` (day-weighted mean), `hours_above_78` (Σ `hours_above_78`·`days`).
  - `BASELINES = ("timer", "thermostat", "thi_only")`
  - `savings(result, city: str) -> dict[str, dict]` — per baseline: `litres` (baseline − CoolHerd season water), `percent` (`None` when baseline season water is 0, else litres / baseline · 100), `daily_min`, `daily_median`, `daily_max` of per-day litres saved.
  - `verdict(result, city: str) -> tuple[bool, str]` — Global Constraints rule; reason names each baseline CoolHerd did not beat on water, or the heat-load excess in percent containing the word "heat".
  - `afternoon_rh(path: str, date: str, days: int) -> float` — mean outdoor RH at 12:00, 13:00, 14:00, 15:00, 16:00 IST of every day, via `load(path).at(...)`.
  - `write_season_report(result, rh: dict[str, float], path: str) -> None` — first line `LABEL`; the "twin not accepted" sentence as in `comparison.md`; setup bullets (season, cities, controllers, shed, seed, the verdict rule with 2 %, water ratings note from `RATINGS`); table `| city | afternoon RH % | timer L | thermostat L | thi_only L | coolherd L | saved vs timer | saved vs thermostat | saved vs thi_only | daily saved vs thi_only, min / median / max L | heat_load_adj coolherd / best baseline | hours above THI 78 coolherd / best baseline | verdict |` with saved cells `"{litres:.0f} L ({percent:.0f} %)"` or `"{litres:.0f} L (n/a)"`; section `## Where the claim fails` listing each failing city and its reason, or exactly "CoolHerd saved water in all N cities under the rule above." when none fail; a link to the spec.
  - `fig_savings(result, path)` — one panel per baseline, bar per city of mean daily litres saved, whiskers to the daily min and max.
  - `fig_rh(result, rh, path)` — percent saved against `thi_only` (y) vs afternoon RH (x), one labelled point per city; cities with `percent is None` left out and named in the figure note.
  - `main()` for `python -m host.sil.season run` — `run_season` over `SEASON_CITIES` (`season_path`, `SEASON_START`), `with_fit(DEMO_SHED)`, `SEASON_DAYS`; `afternoon_rh` per city; report `docs/results/season.md`, figures `docs/results/fig_season_savings.png`, `docs/results/fig_season_rh.png`; prints elapsed time.

- [ ] **Step 1: Write the failing tests** (synthetic daily summaries, no simulation)

```python
def day(water, heat, h78=0.0, wasted=0.0):
    return {"days": 1.0, "water_sprayed_l": water, "water_wasted_l": wasted,
            "heat_load_adj": heat, "hours_above_78": h78}

def fake(cw, tw, thw, qw, ch_heat=100.0, base_heat=100.0, n=3):
    return {("x", "coolherd"): [day(cw, ch_heat)] * n, ("x", "timer"): [day(tw, base_heat)] * n,
            ("x", "thermostat"): [day(thw, base_heat)] * n, ("x", "thi_only"): [day(qw, base_heat)] * n}

def test_season_totals_sum_water_and_average_heat():
    t = season.season_totals([day(10, 100), day(20, 200)])
    assert t["water_l"] == 30 and t["heat_load_adj"] == 150 and t["days"] == 2

def test_savings_percent_is_none_when_baseline_sprays_nothing():
    s = season.savings(fake(5, 20, 0, 40), "x")
    assert s["thermostat"]["percent"] is None and s["thermostat"]["litres"] == -15
    assert s["thi_only"]["percent"] == pytest.approx(87.5) and s["thi_only"]["daily_median"] == 35

def test_verdict_passes_within_tolerance_and_fails_beyond_it():
    assert season.verdict(fake(5, 20, 30, 40, ch_heat=101.9), "x")[0] is True
    ok, why = season.verdict(fake(5, 20, 30, 40, ch_heat=103.0), "x")
    assert ok is False and "heat" in why

def test_verdict_fails_when_a_baseline_uses_less_water():
    ok, why = season.verdict(fake(25, 20, 30, 40), "x")
    assert ok is False and "timer" in why

def test_report_names_failing_cities_and_is_labelled(tmp_path):
    p = tmp_path / "s.md"
    season.write_season_report(fake(25, 20, 30, 40), {"x": 30.0}, str(p))
    text = p.read_text()
    assert text.splitlines()[0] == "SIL: same C source on PC, shed simulated"
    assert "not accepted" in text and "measured" not in text.lower()
    fails = text.split("## Where the claim fails")[1]
    assert "x" in fails and "timer" in fails

def test_figures_write_files(tmp_path):
    r = fake(5, 20, 30, 40)
    season.fig_savings(r, str(tmp_path / "a.png"))
    season.fig_rh(r, {"x": 30.0}, str(tmp_path / "b.png"))
    assert (tmp_path / "a.png").exists() and (tmp_path / "b.png").exists()
```

- [ ] **Step 2: Run to verify they fail**

Run: `.venv/bin/python -m pytest host/tests/test_season.py -v`
Expected: FAIL (`AttributeError: ... season_totals`).

- [ ] **Step 3: Implement the Interfaces above.**

- [ ] **Step 4: Run the tests**

Run: `.venv/bin/python -m pytest host/tests/test_season.py -v`
Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add host/sil/season.py host/tests/test_season.py
git commit -m "feat(sil): season totals, savings, verdict, report and figures"
```

---

### Task 4: Run the season study and publish the results

**Files:**
- Create: `docs/results/season.md`, `docs/results/fig_season_savings.png`, `docs/results/fig_season_rh.png`

**Interfaces:**
- Consumes: `python -m host.sil.season run` (Task 3) and the files pre-registered in Task 1.

- [ ] **Step 1: Confirm pre-registration is committed**

Run: `git log --oneline -1 -- data/weather/README.md && git status --short data/weather`
Expected: the Task 1 commit is shown and `data/weather` has no uncommitted changes.

- [ ] **Step 2: Run the study (background)**

Run: `.venv/bin/python -m host.sil.season run`
Expected: elapsed time of a few minutes (40 runs × ≈ 58 CPU-s on 16 cores); memory stays low because each worker holds one day of rows.

- [ ] **Step 3: Read the report against the spec.** All ten cities have a row; "Where the claim fails" matches the verdict column; no number is edited by hand. If a result looks wrong, stop and debug rather than reword.

- [ ] **Step 4: Run the full test suite**

Run: `.venv/bin/python -m pytest host/tests -q`
Expected: all pass.

- [ ] **Step 5: Commit**

```bash
git add docs/results/season.md docs/results/fig_season_savings.png docs/results/fig_season_rh.png
git commit -m "docs(results): ten-city 2022 hot-season water comparison"
```
