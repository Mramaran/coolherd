SIL: same C source on PC, shed simulated

# Season-long water comparison across cities at Δ = 1 / 1 (SIL, post hoc)

The shed is a model (the twin in `host/twin/`), the weather is Open-Meteo reanalysis: gridded model output for outdoor air, not station records and not shed air. The controllers are the same C source that runs on the RA6E2, executed on the PC. Nothing in this report is a measurement. The shed calibration did not meet the spec section 3.2 acceptance criterion (only 1 of 7 Raichur days falls inside all three published ranges; the quantity that misses is the THI drop, THI_out − THI_in as the 12:00–16:00 IST mean in the calibration shed, which is above the published 0.3–1.5 on 6 of 7 days); see [calibration.md](calibration.md). Read every number below as a model result under a twin that is not accepted, not as evidence about a real shed.

## Setup

- Season: 2022-03-01 00:00 IST, 122 days, one continuous run per city and controller; weather is the 2022 Open-Meteo file of each city.
- Cities: bikaner, ludhiana, karnal, anand, mathura, bhopal, nagpur, guntur, raichur, chennai.
- Controllers: timer, thermostat, thi_only, coolherd (the same C source as the firmware, `config_default()` with the gate set to `delta_d` = 10, `delta_max_d` = 10: Δ = 1.0 THI points in zone 2 and 1.0 in zone 3, the shipped default since 2026-12-08; the baselines do not use the gate). **Post hoc:** this gate was chosen after seeing simulated results, so this report is not pre-registered; the pre-registered season result is [season.md](season.md) at Δ = 2.
- Shed: `DEMO_SHED` with the calibrated `k_surf` and `k_mass` from `host/twin/calibration.json` (`with_fit`); same shed, same noise seed 1 and same initial state for every run.
- Pulse metrics are summarised per simulated day, so a fog pulse spanning midnight counts in both days and the 12-sample look-ahead is cut at midnight; water, heat load and hours are unaffected.
- Verdict rule: CoolHerd saves water in a city when its season water is lower than each of the three baselines and its season-mean `heat_load_adj` is at most 2 % above the lowest baseline value. The 2 % is a reporting threshold, not a tuned value.
- Water is the modelled sprayed volume at the rated fog output of 110 L/h (pump 0.084 kW, fans 0.9 kW); it is a model value, not a meter reading.
- Afternoon RH is the mean modelled outdoor RH at 12:00 to 16:00 IST over the season. Best baseline columns take, per city, the lowest value among timer, thermostat and thi_only.

## Results

| city | afternoon RH % | timer L | thermostat L | thi_only L | coolherd L | saved vs timer | saved vs thermostat | saved vs thi_only | daily saved vs thi_only, min / median / max L | heat_load_adj coolherd / best baseline | hours above THI 78 coolherd / best baseline | verdict |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| bikaner | 17 | 16104 | 44221 | 32884 | 10386 | 5718 L (36 %) | 33835 L (77 %) | 22498 L (68 %) | -15.3 / 150.0 / 487.7 | 131.5 / 129.0 | 1553 / 1522 | saves water |
| ludhiana | 26 | 16104 | 30904 | 24589 | 16127 | -23 L (-0 %) | 14777 L (48 %) | 8462 L (34 %) | -22.9 / 46.1 / 478.5 | 124.0 / 124.1 | 1162 / 1130 | does not save |
| karnal | 25 | 16104 | 32229 | 26216 | 15578 | 526 L (3 %) | 16652 L (52 %) | 10638 L (41 %) | -27.5 / 63.7 / 401.5 | 126.3 / 126.2 | 1246 / 1226 | saves water |
| anand | 23 | 16104 | 35864 | 42162 | 18625 | -2521 L (-16 %) | 17239 L (48 %) | 23536 L (56 %) | -23.5 / 127.3 / 500.5 | 179.2 / 178.4 | 1955 / 1947 | does not save |
| mathura | 22 | 16104 | 39338 | 32245 | 19112 | -3008 L (-19 %) | 20226 L (51 %) | 13132 L (41 %) | -28.7 / 97.3 / 473.0 | 147.7 / 147.3 | 1519 / 1497 | does not save |
| bhopal | 21 | 16104 | 35002 | 25180 | 13604 | 2500 L (16 %) | 21398 L (61 %) | 11576 L (46 %) | -23.8 / 83.1 / 370.3 | 118.8 / 118.5 | 1213 / 1196 | saves water |
| nagpur | 23 | 16104 | 45865 | 37548 | 25515 | -9411 L (-58 %) | 20350 L (44 %) | 12032 L (32 %) | -22.9 / 55.0 / 462.9 | 171.2 / 170.8 | 1773 / 1747 | does not save |
| guntur | 38 | 16104 | 33103 | 56521 | 18668 | -2564 L (-16 %) | 14436 L (44 %) | 37853 L (67 %) | 3.4 / 341.8 / 526.2 | 229.9 / 228.7 | 2564 / 2559 | does not save |
| raichur | 31 | 16104 | 33727 | 29456 | 21807 | -5703 L (-35 %) | 11920 L (35 %) | 7650 L (26 %) | -21.7 / 42.3 / 399.7 | 150.7 / 150.4 | 1458 / 1438 | does not save |
| chennai | 61 | 16104 | 20451 | 56748 | 7022 | 9082 L (56 %) | 13429 L (66 %) | 49727 L (88 %) | -38.2 / 458.2 / 509.7 | 210.9 / 209.6 | 2579 / 2571 | saves water |

CoolHerd cools slightly less than the best baseline: its season heat_load_adj is above the best baseline in 9 of 10 cities (0.1 % to 1.9 %), with 5 to 31 extra hours above THI 78 over the season in those cities. The verdict rule accepts up to 2 %.

On some days CoolHerd sprays more than the timer: the most negative daily saving against the timer is -396.0 L (nagpur).

## Where the claim fails

- ludhiana: did not use less water than timer (16127 L vs 16104 L).
- anand: did not use less water than timer (18625 L vs 16104 L).
- mathura: did not use less water than timer (19112 L vs 16104 L).
- nagpur: did not use less water than timer (25515 L vs 16104 L).
- guntur: did not use less water than timer (18668 L vs 16104 L).
- raichur: did not use less water than timer (21807 L vs 16104 L).

## Δ = 1 / 1 against the pre-registered Δ = 2

Both CoolHerd columns come from the same run set (same weather, seed, shed and baselines); only the gate differs.

| city | water L, Δ=2 | water L, Δ=1 | change | heat_load_adj Δ=2 / Δ=1 | hours above THI 78 Δ=2 / Δ=1 | verdict Δ=2 / Δ=1 |
|---|---|---|---|---|---|---|
| bikaner | 3066 | 10386 | +239 % | 132.3 / 131.5 | 1564 / 1553 | does not save / saves |
| ludhiana | 3956 | 16127 | +308 % | 125.4 / 124.0 | 1186 / 1162 | saves / does not save |
| karnal | 4066 | 15578 | +283 % | 127.5 / 126.3 | 1264 / 1246 | saves / saves |
| anand | 7135 | 18625 | +161 % | 180.4 / 179.2 | 1977 / 1955 | saves / does not save |
| mathura | 5430 | 19112 | +252 % | 149.1 / 147.7 | 1542 / 1519 | saves / does not save |
| bhopal | 2247 | 13604 | +506 % | 120.0 / 118.8 | 1232 / 1213 | saves / saves |
| nagpur | 6703 | 25515 | +281 % | 173.2 / 171.2 | 1809 / 1773 | saves / does not save |
| guntur | 10339 | 18668 | +81 % | 230.7 / 229.9 | 2568 / 2564 | saves / does not save |
| raichur | 3255 | 21807 | +570 % | 152.7 / 150.7 | 1484 / 1458 | saves / does not save |
| chennai | 4698 | 7022 | +49 % | 211.1 / 210.9 | 2582 / 2579 | saves / saves |

Across all 10 cities CoolHerd sprays 166444 L at Δ = 1 / 1 against 50895 L at Δ = 2 (+227 %); it passes the water rule in 4 of 10 cities at Δ = 1 / 1 and 9 of 10 at Δ = 2.

## Figures

- `fig_season_delta1_savings.png`: mean daily litres saved against each baseline, whiskers at the daily minimum and maximum.
- `fig_season_delta1_rh.png`: percent of water saved against `thi_only` versus afternoon RH.

Across 10 cities the saving against thi_only is not monotone in afternoon RH (Spearman rank correlation -0.04); the driest city (bikaner, 17 % RH) saves 68 % and the most humid (chennai, 61 % RH) saves 88 %.

Design: [2026-12-08-season-multicity-design.md](../superpowers/specs/2026-12-08-season-multicity-design.md)
