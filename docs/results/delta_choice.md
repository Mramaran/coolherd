SIL: same C source on PC, shed simulated

# Post-hoc: shipping the fog gate at Δ = 1.0 THI in both zones

This is a post-hoc report. The firmware default gate was changed from Δ = 2 to Δ = 1.0 THI in zone 2 and in zone 3 (`delta_d = 10`, `delta_max_d = 10`, learning and probes on) on 8 December 2026, AFTER seeing the simulated results on these same four weeks. The pre-registered result is Δ = 2 (`delta_d = 20`, `delta_max_d = 10`) and stays reported as such in [comparison.md](comparison.md). The shed twin did not meet the spec section 3.2 calibration criterion (its THI drop is above the published 0.3–1.5 on 6 of 7 Raichur days; see [calibration.md](calibration.md)), so the twin is if anything optimistic about what a fog pulse does. Nothing here is a measurement: the controller is the repository's C source run on the PC, the shed is the twin, the weather is reanalysis. No held-out week was used; every week below is one the choice was made on.

## Setup

- Shed `with_fit(DEMO_SHED)`, sensor-noise seed 1, 7 simulated days from 00:00 IST of the same start dates as comparison.md (`compare.WEEKS`). No shed parameter, model or calibration was changed.
- Variants: `timer`, `thermostat`, `thi_only` and `coolherd_d2` use exactly the configurations of comparison.md (`compare.VARIANTS`; `coolherd_d2` is its `coolherd` row with the pre-registered `delta_d = 20`, `delta_max_d = 10`), so their numbers are the same runs as comparison.md. `coolherd_1_1` is `config_default()` with `delta_d = 10`, `delta_max_d = 10`, which is the shipped default; it is also the Δ = 1 point of comparison.md's Δ curve (`delta_max_d = min(delta_d, 10)`).
- Metrics per day as in Task 13 (`host/sil/metrics.py`); `ineffective_pulses` keeps the Table I threshold of 2 THI points within 12 samples, whatever gate the controller used.
- Regenerate with `.venv/bin/python -m host.sil.delta_choice`; traces go to `results/delta_choice/` (not committed).

## Why Δ = 1

The design document named this fallback before any run (section 7, risk 2): if fog in the calibrated twin is worth under 2 THI points even in dry air, CoolHerd would almost never fog, and the document says to consider Δ = 1 as the default and say why. Δ = 1 was not picked from a grid: it is that named value, and the zone-3 gate was already 1.0. comparison.md's Δ curve shows where the two settings differ; the runs below repeat its Δ = 1 and Δ = 2 points.

- raichur_may, pre-registered Δ = 2 run: of the 15.15 h/day in zone 2, the controller's predicted gain was between 1.0 and 2.0 THI on 92 % and at least 2.0 on 1 %. Zone-2 gate passes: 22 in the week, of which 0 dropped THI by at least 2.0.
- chennai_may, pre-registered Δ = 2 run: of the 14.96 h/day in zone 2, the controller's predicted gain was between 1.0 and 2.0 THI on 4 % and at least 2.0 on 0 %. Zone-2 gate passes: 0 in the week, of which 0 dropped THI by at least 2.0.

Raichur-versus-Chennai water contrast (L/day sprayed; ratio = Raichur : Chennai). The project's claim is that the chip fogs dry air and refuses humid air:

| variant | raichur_may | chennai_may | ratio |
|---|---|---|---|
| timer | 132.00 | 132.00 | 1.0 : 1 |
| thermostat | 395.35 | 208.61 | 1.9 : 1 |
| thi_only | 336.63 | 528.00 | 0.6 : 1 |
| coolherd_d2 | 42.08 | 34.57 | 1.2 : 1 |
| coolherd_1_1 | 271.12 | 37.71 | 7.2 : 1 |

## Results per week

### raichur_may

| variant | days | heat_load | hours_above_72 | hours_above_78 | hours_above_84 | heat_load_adj | water_sprayed_l | water_wasted_l | fan_kwh | pump_kwh | pulses | ineffective_pulses | hours_rh_above_90 | pred_abs_err |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| timer | 7.00 | 199.91 | 24.00 | 17.57 | 1.81 | 241.51 | 132.00 | 0.00 | 9.00 | 0.10 | 72.00 | 69.29 | 0.00 | 2.94 |
| thermostat | 7.00 | 193.29 | 24.00 | 16.20 | 1.73 | 194.02 | 395.35 | 1.43 | 21.35 | 0.30 | 360.43 | 353.86 | 0.00 | 2.52 |
| thi_only | 7.00 | 194.19 | 24.00 | 16.56 | 1.74 | 194.07 | 336.63 | 9.98 | 21.60 | 0.26 | 184.00 | 173.57 | 0.00 | 0.23 |
| coolherd_d2 | 7.00 | 197.89 | 24.00 | 16.86 | 2.14 | 197.66 | 42.08 | 0.69 | 21.60 | 0.03 | 24.71 | 23.57 | 0.00 | 0.47 |
| coolherd_1_1 | 7.00 | 194.87 | 24.00 | 16.56 | 1.79 | 194.73 | 271.12 | 5.10 | 21.60 | 0.21 | 150.00 | 139.14 | 0.00 | 0.25 |

### chennai_may

| variant | days | heat_load | hours_above_72 | hours_above_78 | hours_above_84 | heat_load_adj | water_sprayed_l | water_wasted_l | fan_kwh | pump_kwh | pulses | ineffective_pulses | hours_rh_above_90 | pred_abs_err |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| timer | 7.00 | 281.21 | 24.00 | 24.00 | 8.43 | 315.30 | 132.00 | 36.08 | 9.00 | 0.10 | 72.00 | 72.00 | 2.89 | 0.75 |
| thermostat | 7.00 | 277.28 | 24.00 | 24.00 | 7.77 | 269.60 | 208.61 | 52.87 | 21.60 | 0.16 | 139.57 | 139.29 | 3.88 | 0.71 |
| thi_only | 7.00 | 277.40 | 24.00 | 24.00 | 7.91 | 269.78 | 528.00 | 295.83 | 21.60 | 0.40 | 288.00 | 287.86 | 5.58 | 0.24 |
| coolherd_d2 | 7.00 | 278.40 | 24.00 | 24.00 | 8.17 | 270.68 | 34.57 | 9.79 | 21.60 | 0.03 | 18.86 | 18.86 | 3.88 | 0.25 |
| coolherd_1_1 | 7.00 | 278.37 | 24.00 | 24.00 | 8.18 | 270.65 | 37.71 | 10.32 | 21.60 | 0.03 | 20.57 | 20.43 | 3.88 | 0.26 |

### raichur_feb

| variant | days | heat_load | hours_above_72 | hours_above_78 | hours_above_84 | heat_load_adj | water_sprayed_l | water_wasted_l | fan_kwh | pump_kwh | pulses | ineffective_pulses | hours_rh_above_90 | pred_abs_err |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| timer | 7.00 | 35.60 | 10.30 | 0.73 | 0.00 | 52.15 | 132.00 | 1.08 | 9.00 | 0.10 | 72.00 | 36.43 | 0.00 | 1.95 |
| thermostat | 7.00 | 36.95 | 10.48 | 0.35 | 0.00 | 55.88 | 70.58 | 0.00 | 8.10 | 0.05 | 147.71 | 147.71 | 0.00 | 2.75 |
| thi_only | 7.00 | 37.59 | 10.27 | 1.06 | 0.00 | 51.66 | 0.00 | 0.00 | 9.55 | 0.00 | 0.00 | 0.00 | 0.00 | n/a |
| coolherd_d2 | 7.00 | 37.46 | 10.04 | 1.06 | 0.00 | 49.97 | 0.00 | 0.00 | 10.01 | 0.00 | 0.00 | 0.00 | 0.00 | n/a |
| coolherd_1_1 | 7.00 | 37.46 | 10.04 | 1.06 | 0.00 | 49.97 | 0.00 | 0.00 | 10.01 | 0.00 | 0.00 | 0.00 | 0.00 | n/a |

### chennai_jan

| variant | days | heat_load | hours_above_72 | hours_above_78 | hours_above_84 | heat_load_adj | water_sprayed_l | water_wasted_l | fan_kwh | pump_kwh | pulses | ineffective_pulses | hours_rh_above_90 | pred_abs_err |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| timer | 7.00 | 77.52 | 22.43 | 0.87 | 0.00 | 110.29 | 132.00 | 50.59 | 9.00 | 0.10 | 72.00 | 72.00 | 0.32 | 0.87 |
| thermostat | 7.00 | 78.68 | 22.43 | 1.00 | 0.00 | 116.61 | 0.00 | 0.00 | 7.43 | 0.00 | 0.00 | 0.00 | 0.32 | n/a |
| thi_only | 7.00 | 75.28 | 22.12 | 0.95 | 0.00 | 70.75 | 7.60 | 2.92 | 20.21 | 0.01 | 4.14 | 4.14 | 0.60 | 0.24 |
| coolherd_d2 | 7.00 | 75.29 | 22.07 | 0.99 | 0.00 | 70.45 | 0.70 | 0.27 | 20.30 | 0.00 | 0.43 | 0.43 | 0.61 | 0.47 |
| coolherd_1_1 | 7.00 | 75.28 | 22.07 | 0.97 | 0.00 | 70.44 | 2.97 | 1.16 | 20.30 | 0.00 | 1.71 | 1.71 | 0.61 | 0.23 |

## Hypotheses against `timer`

The proposal's Table I targets, stated as hypotheses: heat load and hours above THI 72 at least 25 % lower than the timer, water sprayed and fan energy at least 20 % lower. Change = (coolherd − timer) / timer × 100. The Δ = 2 outcome column is the pre-registered result from the same runs.

| week | metric | timer | CoolHerd 1/1 | change 1/1 | outcome 1/1 | change Δ=2 | outcome Δ=2 (pre-registered) |
|---|---|---|---|---|---|---|---|
| raichur_may | heat_load | 199.91 | 194.87 | -2.5 % | not met | -1.0 % | not met |
| raichur_may | hours_above_72 | 24.00 | 24.00 | +0.0 % | not met | +0.0 % | not met |
| raichur_may | water_sprayed_l | 132.00 | 271.12 | +105.4 % | not met | -68.1 % | met |
| raichur_may | fan_kwh | 9.00 | 21.60 | +140.0 % | not met | +140.0 % | not met |
| chennai_may | heat_load | 281.21 | 278.37 | -1.0 % | not met | -1.0 % | not met |
| chennai_may | hours_above_72 | 24.00 | 24.00 | +0.0 % | not met | +0.0 % | not met |
| chennai_may | water_sprayed_l | 132.00 | 37.71 | -71.4 % | met | -73.8 % | met |
| chennai_may | fan_kwh | 9.00 | 21.60 | +140.0 % | not met | +140.0 % | not met |
| raichur_feb | heat_load | 35.60 | 37.46 | +5.2 % | not met | +5.2 % | not met |
| raichur_feb | hours_above_72 | 10.30 | 10.04 | -2.5 % | not met | -2.5 % | not met |
| raichur_feb | water_sprayed_l | 132.00 | 0.00 | -100.0 % | met | -100.0 % | met |
| raichur_feb | fan_kwh | 9.00 | 10.01 | +11.2 % | not met | +11.2 % | not met |
| chennai_jan | heat_load | 77.52 | 75.28 | -2.9 % | not met | -2.9 % | not met |
| chennai_jan | hours_above_72 | 22.43 | 22.07 | -1.6 % | not met | -1.6 % | not met |
| chennai_jan | water_sprayed_l | 132.00 | 2.97 | -97.8 % | met | -99.5 % | met |
| chennai_jan | fan_kwh | 9.00 | 20.30 | +125.5 % | not met | +125.5 % | not met |

## Against `thi_only`

Change = (coolherd − thi_only) / thi_only × 100. Hypothesis: fewer pulses with under 2 THI points of benefit than THI-only (count per day). The ineffective fraction is ineffective pulses / pulses.

| week | variant | heat_load | hours_above_72 | water_sprayed_l | fan_kwh | ineffective pulses/day thi_only → coolherd | ineffective fraction thi_only → coolherd | hypothesis |
|---|---|---|---|---|---|---|---|---|
| raichur_may | coolherd_1_1 | +0.4 % | +0.0 % | -19.5 % | +0.0 % | 173.57 → 139.14 | 94 % → 93 % | met |
| raichur_may | coolherd_d2 | +1.9 % | +0.0 % | -87.5 % | +0.0 % | 173.57 → 23.57 | 94 % → 95 % | met |
| chennai_may | coolherd_1_1 | +0.4 % | +0.0 % | -92.9 % | +0.0 % | 287.86 → 20.43 | 100 % → 99 % | met |
| chennai_may | coolherd_d2 | +0.4 % | +0.0 % | -93.5 % | +0.0 % | 287.86 → 18.86 | 100 % → 100 % | met |
| raichur_feb | coolherd_1_1 | -0.3 % | -2.2 % | n/a | +4.8 % | 0.00 → 0.00 | n/a → n/a | n/a (neither fogged) |
| raichur_feb | coolherd_d2 | -0.3 % | -2.2 % | n/a | +4.8 % | 0.00 → 0.00 | n/a → n/a | n/a (neither fogged) |
| chennai_jan | coolherd_1_1 | -0.0 % | -0.2 % | -60.9 % | +0.4 % | 4.14 → 1.71 | 100 % → 100 % | met |
| chennai_jan | coolherd_d2 | +0.0 % | -0.2 % | -90.8 % | +0.4 % | 4.14 → 0.43 | 100 % → 100 % | met |

## Pulse breakdown (May weeks)

Pulse starts over the whole 7-day week by the controller's reason and zone at the start: probe, zone-2 pass, zone-3 pass. Each cell is pulses / effective at ≥ 2 THI / effective at ≥ 1 THI (THI drop at the sensor within the next 12 samples). Water is the litres per day sprayed by that category at 110 L/h.

| week | variant | probe | zone-2 pass | zone-3 pass | other | probe water L/day | gate-passed water L/day |
|---|---|---|---|---|---|---|---|
| raichur_may | coolherd_d2 | 96 / 4 / 89 | 22 / 0 / 21 | 55 / 4 / 54 | 0 / 0 / 0 | 24.01 | 18.07 |
| raichur_may | coolherd_1_1 | 13 / 1 / 12 | 981 / 75 / 965 | 56 / 0 / 53 | 0 / 0 / 0 | 3.40 | 267.71 |
| chennai_may | coolherd_d2 | 68 / 0 / 24 | 0 / 0 / 0 | 64 / 0 / 54 | 0 / 0 / 0 | 17.81 | 16.76 |
| chennai_may | coolherd_1_1 | 68 / 0 / 28 | 13 / 0 / 9 | 63 / 1 / 57 | 0 / 0 / 0 | 17.81 | 19.90 |

- raichur_may, CoolHerd 1/1: 1037 gate-passed pulses, of which 1018 (98 %) dropped THI by at least 1.0, the gate's own threshold, and 75 by at least 2.0.
- chennai_may, CoolHerd 1/1: 76 gate-passed pulses, of which 66 (87 %) dropped THI by at least 1.0, the gate's own threshold, and 1 by at least 2.0.

## Robustness: shed sensitivity (raichur_may)

The same ten single-parameter shed changes as comparison.md. Change = (coolherd − thi_only) / thi_only × 100. "Gate passes" and "probes" are CoolHerd 1/1 pulse counts for the week; "probe water" is the share of CoolHerd 1/1's water sprayed by probe pulses.

| shed change | thi_only water | 1/1 water | 1/1 water change | Δ=2 water change | thi_only heat_load | 1/1 heat_load | 1/1 heat_load change | Δ=2 heat_load change | 1/1 gate passes | 1/1 probes | 1/1 probe water |
|---|---|---|---|---|---|---|---|---|---|---|---|
| calibrated shed, unchanged | 336.63 | 271.12 | -19.5 % | -87.5 % | 194.19 | 194.87 | +0.4 % | +1.9 % | 1037 | 13 | 1 % |
| q_inf × 0.5 | 335.94 | 278.93 | -17.0 % | -87.4 % | 194.30 | 194.90 | +0.3 % | +1.9 % | 1066 | 16 | 1 % |
| q_inf × 2 | 337.25 | 249.64 | -26.0 % | -86.6 % | 193.98 | 194.89 | +0.5 % | +1.8 % | 937 | 28 | 3 % |
| m_fog × 0.5 | 359.20 | 30.69 | -91.5 % | -91.6 % | 196.12 | 198.22 | +1.1 % | +1.1 % | 12 | 108 | 90 % |
| m_fog × 2 | 390.11 | 401.46 | +2.9 % | -6.0 % | 188.62 | 188.37 | -0.1 % | +0.2 % | 2113 | 0 | 0 % |
| d0 = 30e-6 | 337.25 | 290.50 | -13.9 % | -87.5 % | 193.94 | 194.44 | +0.3 % | +2.0 % | 1128 | 10 | 1 % |
| d0 = 130e-6 | 363.39 | 31.78 | -91.3 % | -91.8 % | 197.13 | 198.30 | +0.6 % | +0.6 % | 14 | 109 | 89 % |
| n_cows = 10 | 329.48 | 270.90 | -17.8 % | -87.7 % | 191.68 | 192.28 | +0.3 % | +1.9 % | 1034 | 14 | 1 % |
| n_cows = 30 | 346.28 | 269.94 | -22.0 % | -85.2 % | 196.64 | 197.43 | +0.4 % | +1.9 % | 1026 | 20 | 2 % |
| k_mass × 0.5 | 335.28 | 302.19 | -9.9 % | -85.6 % | 194.21 | 194.52 | +0.2 % | +1.9 % | 1193 | 9 | 1 % |
| k_mass × 2 | 344.93 | 133.96 | -61.2 % | -88.1 % | 194.06 | 196.62 | +1.3 % | +2.0 % | 452 | 62 | 12 % |

Probe-only fallback: in no week and no sensitivity case here does CoolHerd 1/1 fog only through probes; every run that fogged had at least one gate-passed pulse.
Mostly probe fogging (gate-passed pulses exist, but probes spray at least half of CoolHerd 1/1's water): `m_fog × 0.5` (90 % probe water), `d0 = 130e-6` (89 % probe water). There the 1/1 gate refuses nearly every pulse; compare the Δ = 2 column of the same row.
CoolHerd 1/1 did not fog at all in: raichur_feb.

## Costs of Δ = 1

Against the pre-registered Δ = 2 on the same runs:

- raichur_may: water 42.08 → 271.12 L/day (+229.04), heat load 197.89 → 194.87 THI-h/day (-3.02), water wasted 0.69 → 5.10 L/day, ineffective fraction at 2 THI 95 % → 93 %.
- chennai_may: water 34.57 → 37.71 L/day (+3.14), heat load 278.40 → 278.37 THI-h/day (-0.03), water wasted 9.79 → 10.32 L/day, ineffective fraction at 2 THI 100 % → 99 %.
- raichur_feb: water 0.00 → 0.00 L/day (+0.00), heat load 37.46 → 37.46 THI-h/day (+0.00), water wasted 0.00 → 0.00 L/day, ineffective fraction at 2 THI n/a → n/a.
- chennai_jan: water 0.70 → 2.97 L/day (+2.27), heat load 75.29 → 75.28 THI-h/day (-0.01), water wasted 0.27 → 1.16 L/day, ineffective fraction at 2 THI 100 % → 100 %.

Hypotheses whose outcome changes relative to the pre-registered Δ = 2:

- raichur_may water_sprayed_l: met at Δ = 2 → not met at 1/1.

Other costs stated plainly: the gate value was chosen after seeing these weeks and no held-out week was used, so the 1/1 numbers are in-sample; the twin is not accepted by the calibration criterion and gives THI drops above the published field range, which favours any setting that fogs more; the setting with probes switched off was not run here (`learn = 0` switches off learning and probes together), so nothing here shows how 1/1 behaves without probes; and the heat-load difference between the settings should be read next to the water difference in the tables above.

## Figures

- `fig_delta_choice.png`: May weeks, water sprayed and heat load per variant (7-day mean).
- `fig_delta_choice_pulses.png`: May weeks, CoolHerd pulses by category for Δ = 2 and 1/1, with the part that dropped THI by at least 1.0.
- `fig_delta_choice_sensitivity.png`: the robustness table, CoolHerd against THI-only per shed change.
