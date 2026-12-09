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
