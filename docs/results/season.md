SIL: same C source on PC, shed simulated

# Season-long water comparison across cities (SIL)

The shed is a model (the twin in `host/twin/`), the weather is Open-Meteo reanalysis: gridded model output for outdoor air, not station records and not shed air. The controllers are the same C source that runs on the RA6E2, executed on the PC. Nothing in this report is a measurement. The shed calibration did not meet the spec section 3.2 acceptance criterion (only 1 of 7 Raichur days falls inside all three published ranges; the quantity that misses is the THI drop, THI_out − THI_in as the 12:00–16:00 IST mean in the calibration shed, which is above the published 0.3–1.5 on 6 of 7 days); see [calibration.md](calibration.md). Read every number below as a model result under a twin that is not accepted, not as evidence about a real shed.

## Setup

- Season: 2022-03-01 00:00 IST, 122 days, one continuous run per city and controller; weather is the 2022 Open-Meteo file of each city.
- Cities: bikaner, ludhiana, karnal, anand, mathura, bhopal, nagpur, guntur, raichur, chennai.
- Controllers: timer, thermostat, thi_only, coolherd (the same C source as the firmware, `config_default()` with the pre-registered gate pinned by `host/sil/compare.py` for the CoolHerd variant (`delta_d` = 20, `delta_max_d` = 10: Δ = 2.0 THI points in zone 2, 1.0 in zone 3); the shipped firmware default moved to 1.0 / 1.0 post hoc on 2026-12-08 and this season study was not run at that setting); no ablation variants.
- Shed: `DEMO_SHED` with the calibrated `k_surf` and `k_mass` from `host/twin/calibration.json` (`with_fit`); same shed, same noise seed 1 and same initial state for every run.
- Pulse metrics are summarised per simulated day, so a fog pulse spanning midnight counts in both days and the 12-sample look-ahead is cut at midnight; water, heat load and hours are unaffected.
- Verdict rule: CoolHerd saves water in a city when its season water is lower than each of the three baselines and its season-mean `heat_load_adj` is at most 2 % above the lowest baseline value. The 2 % is a reporting threshold, not a tuned value.
- Water is the modelled sprayed volume at the rated fog output of 110 L/h (pump 0.084 kW, fans 0.9 kW); it is a model value, not a meter reading.
- Afternoon RH is the mean modelled outdoor RH at 12:00 to 16:00 IST over the season. Best baseline columns take, per city, the lowest value among timer, thermostat and thi_only.

## Results

| city | afternoon RH % | timer L | thermostat L | thi_only L | coolherd L | saved vs timer | saved vs thermostat | saved vs thi_only | daily saved vs thi_only, min / median / max L | heat_load_adj coolherd / best baseline | hours above THI 78 coolherd / best baseline | verdict |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| bikaner | 17 | 16104 | 44221 | 32884 | 3066 | 13038 L (81 %) | 41155 L (93 %) | 29818 L (91 %) | 0.0 / 249.2 / 487.7 | 132.3 / 129.0 | 1564 / 1522 | does not save |
| ludhiana | 26 | 16104 | 30904 | 24589 | 3956 | 12148 L (75 %) | 26948 L (87 %) | 20634 L (84 %) | -1.2 / 185.9 / 469.3 | 125.4 / 124.1 | 1186 / 1130 | saves water |
| karnal | 25 | 16104 | 32229 | 26216 | 4066 | 12038 L (75 %) | 28163 L (87 %) | 22150 L (84 %) | 0.0 / 189.1 / 473.0 | 127.5 / 126.2 | 1264 / 1226 | saves water |
| anand | 23 | 16104 | 35864 | 42162 | 7135 | 8969 L (56 %) | 28729 L (80 %) | 35027 L (83 %) | 0.0 / 249.8 / 500.5 | 180.4 / 178.4 | 1977 / 1947 | saves water |
| mathura | 22 | 16104 | 39338 | 32245 | 5430 | 10674 L (66 %) | 33909 L (86 %) | 26815 L (83 %) | -6.7 / 207.3 / 506.0 | 149.1 / 147.3 | 1542 / 1497 | saves water |
| bhopal | 21 | 16104 | 35002 | 25180 | 2247 | 13857 L (86 %) | 32755 L (94 %) | 22933 L (91 %) | 0.0 / 186.4 / 404.6 | 120.0 / 118.5 | 1232 / 1196 | saves water |
| nagpur | 23 | 16104 | 45865 | 37548 | 6703 | 9401 L (58 %) | 39162 L (85 %) | 30845 L (82 %) | -22.9 / 253.8 / 492.2 | 173.2 / 170.8 | 1809 / 1747 | saves water |
| guntur | 38 | 16104 | 33103 | 56521 | 10339 | 5765 L (36 %) | 22764 L (69 %) | 46181 L (82 %) | 143.9 / 405.2 / 526.2 | 230.7 / 228.7 | 2568 / 2559 | saves water |
| raichur | 31 | 16104 | 33727 | 29456 | 3255 | 12849 L (80 %) | 30471 L (90 %) | 26201 L (89 %) | 0.0 / 219.5 / 463.8 | 152.7 / 150.4 | 1484 / 1438 | saves water |
| chennai | 61 | 16104 | 20451 | 56748 | 4698 | 11406 L (71 %) | 15752 L (77 %) | 52050 L (92 %) | 35.4 / 480.3 / 509.7 | 211.1 / 209.6 | 2582 / 2571 | saves water |

CoolHerd cools slightly less than the best baseline: its season heat_load_adj is above the best baseline in 10 of 10 cities (0.7 % to 2.5 %), with 9 to 62 extra hours above THI 78 over the season in those cities. The verdict rule accepts up to 2 %.

On some days CoolHerd sprays more than the timer: the most negative daily saving against the timer is -139.3 L (mathura).

## Where the claim fails

- bikaner: heat load 2.5 % above the best baseline (limit 2 %).

## Figures

- `fig_season_savings.png`: mean daily litres saved against each baseline, whiskers at the daily minimum and maximum.
- `fig_season_rh.png`: percent of water saved against `thi_only` versus afternoon RH.

Across 10 cities the saving against thi_only is not monotone in afternoon RH (Spearman rank correlation -0.08); the driest city (bikaner, 17 % RH) saves 91 % and the most humid (chennai, 61 % RH) saves 92 %.

Design: [2026-12-08-season-multicity-design.md](../superpowers/specs/2026-12-08-season-multicity-design.md)
