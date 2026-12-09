# Dashboard redesign — on-screen check, 2026-12-09

**What ran:**
- Commit 6c9e32a. A separate private broker on 127.0.0.1:1884, with WebSocket on 9002 and throwaway credentials (`build/check-broker`). The demo broker on 1883 and its logger were left running untouched.
- Emulator `emu-0.2` (`build/check/emu.flash`).
- Page served with `python -m http.server 8010`, viewed in the app's browser pane emulating 960×1080 (half of a 1920×1080 frame).
- Twin: `--weather data/weather/chennai_2022-05-01.csv --shed demo --ctl coolherd --days 2 --seed 1 --speed 360 --delta-d 20`, then `--ctl timer` (Δ default) for 25 s.

**Not covered:** the real RA6E2 board, a REAL-sensor run, and the S1 press. In all three the context line and the water figures must disappear at once; the Node tests cover that (`ctxVisible`).

| Check | Seen | Screenshot |
|---|---|---|
| Whole page visible without scrolling at 960×1080 | yes | all |
| Context line "Chennai · 1 May 2022 · hh:mm · accelerated ×360" (IST) | yes | chennai-zone2-night-960.jpg |
| Zone 2 limit is Δ = 2.0 | "needs ≥ 2.0 (Δ · Zone 2)" | chennai-zone2-night-960.jpg |
| Zone 3 limit is Δmax = 1.0 | "needs ≥ 1.0 (Δmax · Zone 3)" | chennai-zone3-fog-960.jpg |
| Water rises only with fog pulses | 0.0 L overnight with no fog strip; 5.5 L after the first blue pulses at 08:22 | chennai-zone2-night-960.jpg, chennai-zone3-fog-960.jpg |
| A reload mid-run keeps the water total | 14.7 L straight after the reload, page reconnected by itself; chart and alerts restart empty (not retained, as before) | chennai-after-reload-960.jpg |
| Tamil view, draft marks | all Tamil text shown with "(வரைவு மொழிபெயர்ப்பு)"; banner stays English by design | chennai-tamil-960.jpg |
| Timer controller: no gain check | "This controller does not check the gain" | chennai-timer-960.jpg |
| "Fog refused: the air cannot take enough water" in the alerts list (Scene 6 zoom) | yes, highlighted | chennai-zone3-fog-960.jpg |

**Known cosmetic gaps (from the task review, not fixed):**
- "RH", "wet bulb", "thresholds", the chart heading and legend stay English in Tamil and Hindi.
- The zone label shows "Zone n" without "moderate" or "severe".
- The page moves up one line when the context line hides.

## After the final-review fixes (05e70e3)

Same check stack. Twin run on Chennai at `--speed 360 --delta-d 20`, then stopped.

| Check | Seen | Screenshot |
|---|---|---|
| Speed caption is the measured speed-up | "accelerated ×233" with the emulator at a requested ×360 | fix-measured-speed-960.jpg |
| Footer stays live in a long run | not greyed after 36 s | fix-tamil-labels-960.jpg |
| Tamil view fully translated | RH, wet bulb, chart heading, legend, strip labels, thresholds and connection line in Tamil, with draft marks | fix-tamil-labels-960.jpg |
| Emulator back in REAL after the twin stops (SIM_TIMEOUT) | banner "EMULATOR · NO SENSOR"; mode tag hidden; context line "Real sensor · no simulation running" on the same line, no jump; water row shows the no-simulator note | fix-emulator-real-960.jpg |

**Sensor fault display (fixed after this check):** on a sensor fault the page used to show THI 0.0, a green "Zone 0" and the chart line at the bottom, as before the redesign. With `flt=1` it now shows:
- dashes for THI, °C, RH and wet bulb
- a red "Sensor fault" label where the zone label was
- "Sensor fault" in the decision panel
- a gap in the chart lines, not a drop to 0

The fail-safe fan state is still shown. Checked with the emulator in REAL (fix-sensor-fault-960.jpg), and the normal SIM readings and chart line are unchanged.

**Still not checked on screen:** the real RA6E2 board in the loop, and the S1 press on the board.
