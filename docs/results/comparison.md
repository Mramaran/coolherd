SIL: same C source on PC, shed simulated

# Controller comparison on the shed twin (SIL)

The shed is a model (the twin in `host/twin/`), the weather is Open-Meteo reanalysis: gridded model output for outdoor air, not station records and not shed air. The controllers are the same C source that runs on the RA6E2, executed on the PC. Nothing in this report is a measurement. The shed calibration did not meet the spec section 3.2 acceptance criterion (only 1 of 7 Raichur days falls inside all three published ranges; the quantity that misses is the THI drop, THI_out − THI_in as the 12:00–16:00 IST mean in the calibration shed, which is above the published 0.3–1.5 on 6 of 7 days); see [calibration.md](calibration.md). Read every number below as a model result under a twin that is not accepted, not as evidence about a real shed.

## Setup

- Shed: `DEMO_SHED` with the calibrated `k_surf` and `k_mass` from `host/twin/calibration.json` (`with_fit`). Only those two values are taken from the calibration; the demo shed keeps its own spray rate and every other parameter from the spec table.
- Controller configuration: `config_default()` with Δ = 2 THI points (`delta_d = 20`), the project default, changed only by the variant named in each row.
- CoolHerd's gate depends on the zone: in zone 2 a pulse needs a predicted THI gain of at least `delta_d` / 10 = 2.0, but in zone 3 (THI ≥ 84) only `delta_max_d` / 10 = 1.0 (`delta_max_d = 10`, default). With learning on, a blocked controller also starts a probe pulse after 360 consecutive blocked samples (1 hour) if the air has a minimum wet-bulb depression. So "Δ = 2" does not mean every CoolHerd pulse was predicted to give 2 THI points; the pulse breakdown below shows which gate let each pulse through.
- Variants: `timer` (CTL_TIMER), `thermostat` (CTL_THERMO), `thi_only` (CTL_THI), `coolherd` (defaults), `coolherd_no_forecast` (`use_forecast = 0`), `coolherd_fixed_model` (`learn = 0`).
- Fairness: every variant of a week replays the same weather file from 00:00 IST of the first day for 7 simulated days, with sensor-noise seed 1 and the same shed parameters and initial state.
- Metrics are per day (Task 13, `host/sil/metrics.py`). Ratings assumed: fogger 110 L/h, pump 84 W, fans 0.9 kW in total. Percentage changes do not depend on these ratings; absolute litres and kWh do.
- Every summary, including the Δ-curve runs, is computed with a 2-THI-point threshold, so `ineffective_pulses` always means pulses whose THI drop at the sensor within the next 12 samples was under 2 THI points (the Table I row), whatever Δ the controller itself used. `pred_abs_err` is n/a when a run has no pulses.
- Thermostat pulses are not comparable with the other controllers' pulses. The thermostat's fog has its own hysteresis: shed air dropping below 31 °C ends the on-phase at once, and re-crossing 32 °C starts a new pulse, so its pulses are often shorter than 6 samples and one nominal pulse can be counted as several. Its `pulses` and `ineffective_pulses` counts are therefore not on the same footing as those of `timer`, `thi_only` and the CoolHerd variants. Average on-time per pulse in raichur_may (samples with fog = 1 per pulse start, from the traces): timer 6.0 samples, thermostat 3.6 samples, thi_only 6.0 samples, coolherd 5.6 samples.
- Traces: `results/<week>_<variant>.csv` (not committed); regenerate everything with `.venv/bin/python -m host.sil.compare`.

## Results per week

### raichur_may

| variant | days | heat_load | hours_above_72 | hours_above_78 | hours_above_84 | heat_load_adj | water_sprayed_l | water_wasted_l | fan_kwh | pump_kwh | pulses | ineffective_pulses | hours_rh_above_90 | pred_abs_err |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| timer | 7.00 | 199.91 | 24.00 | 17.57 | 1.81 | 241.51 | 132.00 | 0.00 | 9.00 | 0.10 | 72.00 | 69.29 | 0.00 | 2.94 |
| thermostat | 7.00 | 193.29 | 24.00 | 16.20 | 1.73 | 194.02 | 395.35 | 1.43 | 21.35 | 0.30 | 360.43 | 353.86 | 0.00 | 2.52 |
| thi_only | 7.00 | 194.19 | 24.00 | 16.56 | 1.74 | 194.07 | 336.63 | 9.98 | 21.60 | 0.26 | 184.00 | 173.57 | 0.00 | 0.23 |
| coolherd | 7.00 | 197.89 | 24.00 | 16.86 | 2.14 | 197.66 | 42.08 | 0.69 | 21.60 | 0.03 | 24.71 | 23.57 | 0.00 | 0.47 |
| coolherd_no_forecast | 7.00 | 197.97 | 24.00 | 16.88 | 2.17 | 197.73 | 36.10 | 0.56 | 21.60 | 0.03 | 20.29 | 19.43 | 0.00 | 0.34 |
| coolherd_fixed_model | 7.00 | 194.13 | 24.00 | 16.49 | 1.73 | 194.01 | 339.12 | 8.79 | 21.60 | 0.26 | 187.14 | 176.29 | 0.00 | 2.32 |

### chennai_may

| variant | days | heat_load | hours_above_72 | hours_above_78 | hours_above_84 | heat_load_adj | water_sprayed_l | water_wasted_l | fan_kwh | pump_kwh | pulses | ineffective_pulses | hours_rh_above_90 | pred_abs_err |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| timer | 7.00 | 281.21 | 24.00 | 24.00 | 8.43 | 315.30 | 132.00 | 36.08 | 9.00 | 0.10 | 72.00 | 72.00 | 2.89 | 0.75 |
| thermostat | 7.00 | 277.28 | 24.00 | 24.00 | 7.77 | 269.60 | 208.61 | 52.87 | 21.60 | 0.16 | 139.57 | 139.29 | 3.88 | 0.71 |
| thi_only | 7.00 | 277.40 | 24.00 | 24.00 | 7.91 | 269.78 | 528.00 | 295.83 | 21.60 | 0.40 | 288.00 | 287.86 | 5.58 | 0.24 |
| coolherd | 7.00 | 278.40 | 24.00 | 24.00 | 8.17 | 270.68 | 34.57 | 9.79 | 21.60 | 0.03 | 18.86 | 18.86 | 3.88 | 0.25 |
| coolherd_no_forecast | 7.00 | 278.36 | 24.00 | 24.00 | 8.18 | 270.65 | 37.98 | 10.08 | 21.60 | 0.03 | 20.71 | 20.71 | 3.88 | 0.26 |
| coolherd_fixed_model | 7.00 | 277.51 | 24.00 | 24.00 | 7.92 | 269.82 | 184.12 | 47.41 | 21.60 | 0.14 | 100.43 | 100.00 | 3.88 | 0.74 |

### raichur_feb

| variant | days | heat_load | hours_above_72 | hours_above_78 | hours_above_84 | heat_load_adj | water_sprayed_l | water_wasted_l | fan_kwh | pump_kwh | pulses | ineffective_pulses | hours_rh_above_90 | pred_abs_err |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| timer | 7.00 | 35.60 | 10.30 | 0.73 | 0.00 | 52.15 | 132.00 | 1.08 | 9.00 | 0.10 | 72.00 | 36.43 | 0.00 | 1.95 |
| thermostat | 7.00 | 36.95 | 10.48 | 0.35 | 0.00 | 55.88 | 70.58 | 0.00 | 8.10 | 0.05 | 147.71 | 147.71 | 0.00 | 2.75 |
| thi_only | 7.00 | 37.59 | 10.27 | 1.06 | 0.00 | 51.66 | 0.00 | 0.00 | 9.55 | 0.00 | 0.00 | 0.00 | 0.00 | n/a |
| coolherd | 7.00 | 37.46 | 10.04 | 1.06 | 0.00 | 49.97 | 0.00 | 0.00 | 10.01 | 0.00 | 0.00 | 0.00 | 0.00 | n/a |
| coolherd_no_forecast | 7.00 | 37.59 | 10.27 | 1.06 | 0.00 | 51.66 | 0.00 | 0.00 | 9.55 | 0.00 | 0.00 | 0.00 | 0.00 | n/a |
| coolherd_fixed_model | 7.00 | 37.46 | 10.04 | 1.06 | 0.00 | 49.97 | 0.00 | 0.00 | 10.01 | 0.00 | 0.00 | 0.00 | 0.00 | n/a |

### chennai_jan

| variant | days | heat_load | hours_above_72 | hours_above_78 | hours_above_84 | heat_load_adj | water_sprayed_l | water_wasted_l | fan_kwh | pump_kwh | pulses | ineffective_pulses | hours_rh_above_90 | pred_abs_err |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| timer | 7.00 | 77.52 | 22.43 | 0.87 | 0.00 | 110.29 | 132.00 | 50.59 | 9.00 | 0.10 | 72.00 | 72.00 | 0.32 | 0.87 |
| thermostat | 7.00 | 78.68 | 22.43 | 1.00 | 0.00 | 116.61 | 0.00 | 0.00 | 7.43 | 0.00 | 0.00 | 0.00 | 0.32 | n/a |
| thi_only | 7.00 | 75.28 | 22.12 | 0.95 | 0.00 | 70.75 | 7.60 | 2.92 | 20.21 | 0.01 | 4.14 | 4.14 | 0.60 | 0.24 |
| coolherd | 7.00 | 75.29 | 22.07 | 0.99 | 0.00 | 70.45 | 0.70 | 0.27 | 20.30 | 0.00 | 0.43 | 0.43 | 0.61 | 0.47 |
| coolherd_no_forecast | 7.00 | 75.32 | 22.12 | 0.99 | 0.00 | 70.78 | 0.61 | 0.24 | 20.21 | 0.00 | 0.43 | 0.43 | 0.60 | 0.70 |
| coolherd_fixed_model | 7.00 | 75.29 | 22.07 | 1.00 | 0.00 | 70.46 | 0.00 | 0.00 | 20.30 | 0.00 | 0.00 | 0.00 | 0.61 | n/a |

Two things to read with these tables. `fan_kwh` for the THI-based controllers follows the zone rule (fans on whenever the zone is 1 or higher, i.e. THI ≥ 72), which in the May weeks is all 24 hours, against the timer's fixed 10 hours (09:00–19:00); that is where CoolHerd's +140 % fan energy against the timer comes from. And `hours_above_72` saturates at 24 hours per day for every controller in the May weeks, so it cannot separate them there.

## CoolHerd against the timer and against THI-only

Percentage change = (coolherd − base) / base × 100; negative is lower than the base. The proposal's targets are stated as hypotheses: heat load and hours above THI 72 at least 25 % lower than the timer, water sprayed and fan energy at least 20 % lower than the timer. Each is marked met or not met on that week's run.

### Against `timer`

| week | metric | timer | coolherd | change | hypothesis | outcome |
|---|---|---|---|---|---|---|
| raichur_may | heat_load | 199.91 | 197.89 | -1.0 % | ≥ 25 % lower than timer (hypothesis) | not met |
| raichur_may | hours_above_72 | 24.00 | 24.00 | +0.0 % | ≥ 25 % lower than timer (hypothesis) | not met |
| raichur_may | water_sprayed_l | 132.00 | 42.08 | -68.1 % | ≥ 20 % lower than timer (hypothesis) | met |
| raichur_may | fan_kwh | 9.00 | 21.60 | +140.0 % | ≥ 20 % lower than timer (hypothesis) | not met |
| chennai_may | heat_load | 281.21 | 278.40 | -1.0 % | ≥ 25 % lower than timer (hypothesis) | not met |
| chennai_may | hours_above_72 | 24.00 | 24.00 | +0.0 % | ≥ 25 % lower than timer (hypothesis) | not met |
| chennai_may | water_sprayed_l | 132.00 | 34.57 | -73.8 % | ≥ 20 % lower than timer (hypothesis) | met |
| chennai_may | fan_kwh | 9.00 | 21.60 | +140.0 % | ≥ 20 % lower than timer (hypothesis) | not met |
| raichur_feb | heat_load | 35.60 | 37.46 | +5.2 % | ≥ 25 % lower than timer (hypothesis) | not met |
| raichur_feb | hours_above_72 | 10.30 | 10.04 | -2.5 % | ≥ 25 % lower than timer (hypothesis) | not met |
| raichur_feb | water_sprayed_l | 132.00 | 0.00 | -100.0 % | ≥ 20 % lower than timer (hypothesis) | met |
| raichur_feb | fan_kwh | 9.00 | 10.01 | +11.2 % | ≥ 20 % lower than timer (hypothesis) | not met |
| chennai_jan | heat_load | 77.52 | 75.29 | -2.9 % | ≥ 25 % lower than timer (hypothesis) | not met |
| chennai_jan | hours_above_72 | 22.43 | 22.07 | -1.6 % | ≥ 25 % lower than timer (hypothesis) | not met |
| chennai_jan | water_sprayed_l | 132.00 | 0.70 | -99.5 % | ≥ 20 % lower than timer (hypothesis) | met |
| chennai_jan | fan_kwh | 9.00 | 20.30 | +125.5 % | ≥ 20 % lower than timer (hypothesis) | not met |

In the shoulder weeks the water hypothesis is "met" only because the THI-based controllers barely fog at all while the timer sprays by the clock (raichur_feb: coolherd 0.00 L/day, thi_only 0.00 L/day, timer 132.00 L/day; chennai_jan: coolherd 0.70 L/day, thi_only 7.60 L/day, timer 132.00 L/day). It says nothing about CoolHerd's gate there.

### Against `thi_only`

| week | heat_load | hours_above_72 | water_sprayed_l | fan_kwh | ineffective pulses/day thi_only → coolherd | ineffective fraction thi_only → coolherd | coolherd pulses/day | hypothesis: fewer pulses with under 2 THI points of benefit than THI-only |
|---|---|---|---|---|---|---|---|---|
| raichur_may | +1.9 % | +0.0 % | -87.5 % | +0.0 % | 173.57 → 23.57 | 94 % → 95 % | 24.71 | met |
| chennai_may | +0.4 % | +0.0 % | -93.5 % | +0.0 % | 287.86 → 18.86 | 100 % → 100 % | 18.86 | met |
| raichur_feb | -0.3 % | -2.2 % | n/a | +4.8 % | 0.00 → 0.00 | n/a → n/a | 0.00 | n/a (neither controller fogged) |
| chennai_jan | +0.0 % | -0.2 % | -90.8 % | +0.4 % | 4.14 → 0.43 | 100 % → 100 % | 0.43 | met |

The count-based "met" comes from CoolHerd fogging less, not from a better hit rate: the share of pulses with under 2 THI points of drop is raichur_may: 94 % for thi_only, 95 % for coolherd; chennai_may: 100 % for thi_only, 100 % for coolherd; chennai_jan: 100 % for thi_only, 100 % for coolherd. A CoolHerd run that fogs rarely meets this hypothesis almost by construction.

## CoolHerd pulse breakdown (May weeks)

Pulse starts counted from the traces by the controller's reason code and zone at the pulse start: probe (`why` = probe), zone-2 pass (gate passed in zone 2, needs predicted gain ≥ 2.0), zone-3 pass (gate passed in zone 3, needs ≥ 1.0). Effective = THI drop at the sensor of at least 2 points within the next 12 samples (same rule as `ineffective_pulses`); counts are for the whole 7-day week.

| week | variant | pulses | probe: effective / ineffective | zone-2 pass: effective / ineffective | zone-3 pass: effective / ineffective | other | effective in total |
|---|---|---|---|---|---|---|---|
| raichur_may | coolherd | 173 | 4 / 92 | 0 / 22 | 4 / 51 | 0 | 8 |
| raichur_may | coolherd_no_forecast | 142 | 5 / 91 | 0 / 8 | 1 / 37 | 0 | 6 |
| raichur_may | coolherd_fixed_model | 1310 | 0 / 0 | 74 / 1151 | 2 / 83 | 0 | 76 |
| chennai_may | coolherd | 132 | 0 / 68 | 0 / 0 | 0 / 64 | 0 | 0 |
| chennai_may | coolherd_no_forecast | 145 | 0 / 72 | 0 / 0 | 0 / 73 | 0 | 0 |
| chennai_may | coolherd_fixed_model | 703 | 0 / 0 | 0 / 1 | 3 / 699 | 0 | 3 |

## Δ curve (CoolHerd only)

Δ is the controller's gate in THI points (`delta_d = round(Δ × 10)`, `delta_max_d = min(delta_d, 10)`). Saved water and extra heat load are relative to Δ = 0 on the same week. `ineffective_pulses` uses the fixed 2-point threshold.

### raichur_may

| Δ | delta_d | delta_max_d | heat_load | hours_above_72 | water_sprayed_l | pulses | ineffective_pulses | water saved vs Δ=0 (L/day) | extra heat load vs Δ=0 (THI-h/day) |
|---|---|---|---|---|---|---|---|---|---|
| 0 | 0 | 0 | 194.09 | 24.00 | 345.58 | 190.71 | 180.14 | 0.00 | +0.00 |
| 0.5 | 5 | 5 | 194.09 | 24.00 | 345.58 | 190.71 | 180.14 | 0.00 | +0.00 |
| 1 | 10 | 10 | 194.87 | 24.00 | 271.12 | 150.00 | 139.14 | 74.47 | +0.78 |
| 1.5 | 15 | 10 | 197.54 | 24.00 | 69.75 | 39.86 | 38.57 | 275.83 | +3.45 |
| 2 | 20 | 10 | 197.89 | 24.00 | 42.08 | 24.71 | 23.57 | 303.50 | +3.81 |
| 2.5 | 25 | 10 | 197.90 | 24.00 | 41.60 | 24.43 | 23.29 | 303.98 | +3.81 |
| 3 | 30 | 10 | 197.91 | 24.00 | 41.12 | 24.14 | 23.00 | 304.46 | +3.82 |
| 3.5 | 35 | 10 | 197.92 | 24.00 | 39.72 | 22.86 | 21.71 | 305.86 | +3.84 |
| 4 | 40 | 10 | 197.94 | 24.00 | 38.94 | 21.86 | 20.71 | 306.65 | +3.85 |

### chennai_may

| Δ | delta_d | delta_max_d | heat_load | hours_above_72 | water_sprayed_l | pulses | ineffective_pulses | water saved vs Δ=0 (L/day) | extra heat load vs Δ=0 (THI-h/day) |
|---|---|---|---|---|---|---|---|---|---|
| 0 | 0 | 0 | 277.40 | 24.00 | 528.00 | 288.00 | 287.86 | 0.00 | +0.00 |
| 0.5 | 5 | 5 | 277.50 | 24.00 | 196.43 | 107.14 | 106.86 | 331.57 | +0.10 |
| 1 | 10 | 10 | 278.37 | 24.00 | 37.71 | 20.57 | 20.43 | 490.29 | +0.97 |
| 1.5 | 15 | 10 | 278.40 | 24.00 | 34.57 | 18.86 | 18.86 | 493.43 | +1.00 |
| 2 | 20 | 10 | 278.40 | 24.00 | 34.57 | 18.86 | 18.86 | 493.43 | +1.00 |
| 2.5 | 25 | 10 | 278.40 | 24.00 | 34.57 | 18.86 | 18.86 | 493.43 | +1.00 |
| 3 | 30 | 10 | 278.40 | 24.00 | 34.57 | 18.86 | 18.86 | 493.43 | +1.00 |
| 3.5 | 35 | 10 | 278.40 | 24.00 | 34.57 | 18.86 | 18.86 | 493.43 | +1.00 |
| 4 | 40 | 10 | 278.40 | 24.00 | 34.57 | 18.86 | 18.86 | 493.43 | +1.00 |

Above Δ = 1 only the zone-2 gate changes: the zone-3 gate stays at 1.0 THI (`delta_max_d = min(delta_d, 10)`). That is why the Chennai curve is flat from Δ = 1, where CoolHerd's fogging is zone-3 passes and probes, and why the Raichur curve changes little above Δ = 2.

## Sensitivity to shed parameters (raichur_may)

Each row changes one parameter of the calibrated demo shed and reruns `thi_only` and `coolherd` on the Raichur May week. Change = (coolherd − thi_only) / thi_only × 100.

Water sprayed is fog on-time × the fixed 110 L/h rating (Task 13 metric), so the `m_fog` rows change the twin's spray and hence the controllers' decisions, but not the litres per hour of on-time used to count water.

| shed change | thi_only water (L/day) | coolherd water (L/day) | water change | thi_only heat_load | coolherd heat_load | heat_load change | coolherd pulses/day |
|---|---|---|---|---|---|---|---|
| calibrated shed, unchanged | 336.63 | 42.08 | -87.5 % | 194.19 | 197.89 | +1.9 % | 24.71 |
| q_inf × 0.5 | 335.94 | 42.43 | -87.4 % | 194.30 | 198.08 | +1.9 % | 24.86 |
| q_inf × 2 | 337.25 | 45.13 | -86.6 % | 193.98 | 197.52 | +1.8 % | 26.00 |
| m_fog × 0.5 | 359.20 | 30.12 | -91.6 % | 196.12 | 198.22 | +1.1 % | 16.71 |
| m_fog × 2 | 390.11 | 366.80 | -6.0 % | 188.62 | 188.94 | +0.2 % | 278.00 |
| d0 = 30e-6 | 337.25 | 41.99 | -87.5 % | 193.94 | 197.88 | +2.0 % | 24.71 |
| d0 = 130e-6 | 363.39 | 29.90 | -91.8 % | 197.13 | 198.31 | +0.6 % | 16.57 |
| n_cows = 10 | 329.48 | 40.46 | -87.7 % | 191.68 | 195.36 | +1.9 % | 23.43 |
| n_cows = 30 | 346.28 | 51.42 | -85.2 % | 196.64 | 200.32 | +1.9 % | 29.86 |
| k_mass × 0.5 | 335.28 | 48.19 | -85.6 % | 194.21 | 197.83 | +1.9 % | 29.43 |
| k_mass × 2 | 344.93 | 40.90 | -88.1 % | 194.06 | 197.90 | +2.0 % | 22.86 |

## Stull at altitude

Stull at altitude: the largest |Stull wet bulb − iterative wet bulb at 96.6 kPa| over the 168 hourly outdoor rows of the Raichur May week is 0.84 °C (at 2022-05-04T12:00 IST, 38.8 °C, 29 % RH). 96.6 kPa is the standard-atmosphere pressure at 400 m; Stull's fit is for sea level.

## Figures

- `fig_day_raichur.png`, `fig_day_chennai.png`: 3 May 2022 (IST), outdoor THI and shed THI at the sensor for the four controllers, with each controller's fan and fog commands underneath.
- `fig_bars.png`: heat load, water sprayed and fan energy per variant and week; bar = mean of the 7 days, whisker = lowest to highest single day.
- `fig_psychro.png`: May weeks, one arrow per CoolHerd and THI-only pulse from the shed air the sensor read at the pulse start to the shed air at the sample of lowest THI in the next 12 samples (the twin's air one step before each sample, i.e. what that sample read without sensor noise), coloured by the THI change at the sensor, with the saturation curve (humidity ratio at 101.325 kPa).
- `fig_learning.png`: CoolHerd, May weeks: the predicted THI after the pulse (THI′, computed at the pulse start) against the lowest THI reached in the next 12 samples, the predicted gain against the achieved drop, and ε and μ over the week.
- `fig_delta.png`: the Δ curve above. `fig_sensitivity.png`: the sensitivity table above.
