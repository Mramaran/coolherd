# Season-long, multi-city water comparison (SIL) — design

Date: 8 December 2026. Status: draft for approval.

## Intent

Give the judges evidence for one claim: **CoolHerd saves water everywhere** (across India's dairy climates), without giving up cooling. Today the comparison has two cities and four hand-fixed weeks, which is too narrow to support "everywhere" and open to the charge of picked weeks.

## Goals

- Run the four controllers (`timer`, `thermostat`, `thi_only`, `coolherd`) on 10 cities for every day of the 2022 hot season, 1 March to 30 June (122 days), one continuous run per city and controller.
- Report, per city, the season water use of each controller, CoolHerd's saving against each of the other three (litres and percent), and the spread across days (minimum, median, maximum of the daily saving).
- Show next to every saving that cooling was not given up: season heat load (`heat_load_adj`) and hours above THI 78 for the same runs.
- Show why the saving differs between cities: saving against the city's mean afternoon outdoor RH (dry to humid).

## Non-goals

- No change to the twin, the calibration or its "not accepted" status. Calibration stays on Raichur 1–7 May 2022.
- No change to the existing four-week comparison, Δ curve and sensitivity in `docs/results/comparison.md`.
- No ablation variants in the season study (they answer "why", not "everywhere").
- No other years.

## Anti-goals (failure even if it runs)

- Hiding a city where CoolHerd does not save water, or saves it only by cooling less. Every city is reported, and the report text states plainly where the claim fails.
- Choosing cities or dates after seeing any result.
- Wording that reads as measured data. Every table carries the existing SIL and "twin not accepted" labels.

## Constraints

- Pre-registration rule (kit-only design, section 7): cities, coordinates and dates are written into `data/weather/README.md` and committed **before** the first season run.
- Weather: Open-Meteo Historical API, the same four hourly variables, timezone Asia/Kolkata, CC BY 4.0 attribution, via the existing `host.twin.weather.fetch`.
- Same fairness as today: same weather, noise seed 1, shed `with_fit(DEMO_SHED)`, initial state and Δ = 2 for every controller.
- Compute: measured 3.3 s per 7-day run on one core; 40 season runs ≈ 40 × 58 s ≈ 40 CPU-minutes, about 3–5 minutes on the 16 cores.

## Approaches considered

| | Approach | Trade-off | Outcome |
|---|---|---|---|
| A | 10 cities, one hot week each, chosen by a written rule | Cheapest; one week can still look picked and says nothing about the season | Not chosen |
| **B** | **10 cities, every day of March–June 2022** | **No week-picking at all; season totals per city; bigger report and code change** | **Chosen by the user** |
| C | 2 cities, March–June of 2020–2024 | Shows the result is not a 2022 accident; does not answer "everywhere" | Not chosen |

## Decided

- Approach B, whole season (user).
- City rule (proposed by Claude, accepted with B): one district town per major dairy state, plus the two existing sites — Bikaner (Rajasthan), Ludhiana (Punjab), Karnal (Haryana), Anand (Gujarat), Mathura (Uttar Pradesh), Bhopal (Madhya Pradesh), Nagpur (Maharashtra), Guntur (Andhra Pradesh), Raichur (Karnataka), Chennai (Tamil Nadu).

## Builder's calls (marked as Claude's, open to correction)

- **Coordinates** come from the Open-Meteo geocoding API (first result with country code IN for the town name), and the returned latitude, longitude and grid cell are recorded in the README. Raichur and Chennai keep their existing coordinates. No coordinates are typed in by hand.
- **Weather file per city**: `data/weather/<city>_2022-03-01_season.csv`, 1 March to 1 July 2022 so the last simulated day is complete.
- **Code**: a new module `host/sil/season.py` reusing `run_matrix`, `summarise` and the plotting helpers, with its own `SEASON_CITIES` table; `compare.py` is left alone apart from any helper that has to be shared.
- **Outputs**: `docs/results/season.md` (per-city table, saving against each baseline, daily spread, heat-load check, one "where the claim fails" paragraph written from the numbers) and two figures: savings bars per city with day-range whiskers, and saving against mean afternoon RH.
- **"Saves water" in a city** means CoolHerd's season water is lower than that of all three baselines while its `heat_load_adj` is no more than 2 % above the best baseline. The 2 % matches the gap seen in the May weeks; it is a reporting threshold, not a tuned value.
- **Tests**: README/table consistency (every city in code has a README row and a file), weather files cover the full season, and a short 2-day smoke run of the season pipeline.

## Left to the builder

File-level structure inside `season.py`, figure styling, and the exact report wording around the numbers.
