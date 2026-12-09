# Fan and fogger icons on the dashboard — short design

Date: 2026-12-09. Status: approved by the user ("Yes, build it"). Extends `2026-12-09-dashboard-redesign-design.md`.

**Intent.** In the submission video the page should feel alive: a fan that spins while the board commands fans ON, and a fogger that mists while it commands fog ON. The user picked option A of two mockups: small icons in the decision panel.

**Goals.**
- A line-drawn fan left of the "Fans ON/OFF" word in `#dec-fan`, and a pipe-and-nozzle fogger left of the "Fog ON/OFF" word in `#dec-fog`.
- Both follow the board's `fan` and `fog` telemetry bits.

**Non-goals.** The shed outline strip (option B). Any layout change. Animation of anything else.

**Anti-goals.**
- Motion that suggests real equipment exists. The kit has none; the panel already says these are the board's commands.
- The AI-slop look: no glows, gradients or emoji.
- A state readable only from the motion.

**Constraints.**
- Inline SVG only; no images, fonts or libraries (offline rule, `test_dashboard_files.py`).
- Received text still goes through `textContent`.
- The animation stops under `prefers-reduced-motion: reduce`.
- The ON/OFF words always show the true current state.

**Approaches considered.**

| | Approach | Decision |
|---|---|---|
| 1 | Inline SVG + CSS keyframes, with `app.js` toggling a class | **Chosen** |
| 2 | Canvas animation | Rejected: a redraw loop for no gain |
| 3 | JavaScript-driven rotation | Rejected: reduced motion is harder to honour |

**Design.**
- **Fan icon (48 px):** a ring, four curved blades and a hub, stroke `currentColor` at 1.6 px.
  - ON: ink colour; the blades rotate 360° every 0.9 s, linear and infinite.
  - OFF: `--muted`, still.
- **Fogger icon (48 px):** a pipe, a stem and a nozzle, plus five mist dots in `--fog`.
  - ON: each dot fades in, drifts about 14 px down and sideways, and fades out over 1.6 s, staggered 0.3 s apart.
  - OFF: `--muted`, no dots.
- **Hold** (Review focus: ×233 runs make a fog pulse last a fraction of a second on screen):
  - A pure `holdOn(onNow, lastOnMs, nowMs, holdMs)` in `proto.js` returns true when `onNow`, or when `lastOnMs > 0 && nowMs - lastOnMs < holdMs`.
  - `app.js` uses it with `holdMs = 1500`, recording the last time each bit was 1. It is used only for the animation classes (`spin`, `mist`).
  - The words stay on `v.fan` and `v.fog`.
  - Re-checked in the existing 1 s interval, so the animation stops within about 1 s of the hold ending.
- **Reduced motion:** no animation. ON keeps the icon in its ON colour and shows the mist dots at fixed opacity; OFF stays muted.
- **Sensor fault:** the icons follow the fan and fog bits as the words do. Fail-safe forces fans ON, so the fan spins.

**Tests.**
- Node `holdOn`:
  - on now → true
  - 1499 ms after the last ON → true
  - 1500 ms after → false
  - never on (`lastOnMs` 0) → false
- `test_dashboard_files.py`:
  - `index.html` contains inline `<svg` inside `#dec-fan` and `#dec-fog`, with no `<img`
  - `style.css` has `@keyframes` and puts the new animated selectors under `prefers-reduced-motion`
- On screen: the emulator and twin at ×360, then the board during the S1 check.

**Left to the builder:** exact SVG paths, sizes within 40–52 px, and the gap to the word.
