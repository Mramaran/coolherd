# Fan and fogger icons — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A spinning fan and a misting fogger icon beside the Fans/Fog words in the decision panel, driven by the board's fan and fog bits.

**Architecture:**
- Inline SVG lives in `index.html` and CSS keyframes in `style.css`.
- `app.js` toggles `spin` and `mist` classes from `holdOn(...)`, a pure helper in `proto.js` that keeps short pulses visible for 1.5 s.
- The ON/OFF words keep showing the true state.

**Tech Stack:** plain HTML/CSS/ES modules, `node --test`, pytest file guards (existing).

**Spec:** `docs/superpowers/specs/2026-12-09-fan-fogger-icons-design.md` (approved, 508cda3).

## Global Constraints
- **Inline SVG only:** no `<img>`, no URLs, no fonts or libraries. `test_dashboard_files.py` keeps passing.
- **Received text:** only through `textContent`.
- **Animations:** the new ones stop under `prefers-reduced-motion: reduce`.
- **Hold:** 1500 ms, for the animation only. The ON/OFF words follow `v.fan` / `v.fog` exactly.
- **Git:** stage by path; commit with a pathspec; never stash or switch branches (shared checkout).

## Review Focus
1. **`put()` on `#dec-fan` / `#dec-fog` would wipe the SVG child.** The words must move into child spans (`#dec-fan-t`, `#dec-fog-t`). Pinned by Task 2's guard test (the SVG is inside the span parent, and app.js writes the `-t` ids).
2. **Hold expiry with no traffic:** the existing 1 s `setInterval(requestDraw)` must re-evaluate `holdOn`, so the mist stops after a twin stops. Checked on screen in Task 2.
3. **Language switch:** the icons must not be duplicated or removed by `drawAll`. Checked on screen in Task 2.

---

### Task 1: `holdOn`

**Files:** Modify `dashboard/proto.js`. Test: `dashboard/test/proto.test.mjs`.

**Interfaces:** Produces `holdOn(onNow: boolean, lastOnMs: number, nowMs: number, holdMs: number) -> boolean`.

- [ ] **Step 1: Failing test**

```js
test('holdOn keeps a short pulse visible for holdMs', () => {
  assert.equal(p.holdOn(true, 0, 5000, 1500), true);
  assert.equal(p.holdOn(false, 1000, 2499, 1500), true);
  assert.equal(p.holdOn(false, 1000, 2500, 1500), false);
  assert.equal(p.holdOn(false, 0, 100, 1500), false);
});
```

- [ ] **Step 2:** Run `node --test dashboard/test/*.test.mjs`. Expected: FAIL, `p.holdOn is not a function`.
- [ ] **Step 3:** Implement it as the spec states: `onNow || (lastOnMs > 0 && nowMs - lastOnMs < holdMs)`.
- [ ] **Step 4:** Run it again. Expected: all pass.

### Task 2: Icons, CSS and wiring

**Files:**
- Modify: `dashboard/index.html:81`, `dashboard/style.css:105-108`, `dashboard/app.js:236-239`
- Test: `host/tests/test_dashboard_files.py` (append)

**Interfaces:** Consumes `holdOn` from Task 1.

- [ ] **Step 1: Failing guard test**

```python
def test_the_fan_and_fogger_icons_are_inline_and_respect_reduced_motion():
    html = (D / "index.html").read_text(encoding="utf-8")
    for act in ("dec-fan", "dec-fog"):
        i = html.index(f'id="{act}"')
        assert "<svg" in html[i:i + 1500] and f'id="{act}-t"' in html[i:i + 1500], act
    assert "<img" not in html
    css = (D / "style.css").read_text(encoding="utf-8")
    rm = css[css.index("prefers-reduced-motion"):]
    assert "@keyframes" in css and ".spin" in rm and ".mist" in rm
    js = (D / "app.js").read_text(encoding="utf-8")
    assert "'dec-fan-t'" in js and "'dec-fog-t'" in js and "holdOn" in js
```

- [ ] **Step 2:** Run `.venv/bin/pytest -q host/tests/test_dashboard_files.py`. Expected: FAIL.
- [ ] **Step 3: Markup.** Each `.act` span holds the icon SVG (`aria-hidden="true"`, 44 px) and a text span:
  - `#dec-fan` contains the fan SVG (ring, four blades in `<g class="blades">`, hub) and `<span id="dec-fan-t">`.
  - `#dec-fog` contains the fogger SVG (pipe, stem, nozzle, five mist circles in `<g class="drops">`) and `<span id="dec-fog-t">`.
  - Paths are as in the approved mockup (`.superpowers/brainstorm/349897-1796804655/content/actuators.html`).
- [ ] **Step 4: CSS.**
  - `.act` becomes `inline-flex` with the icon centred beside the text.
  - The border-bottom moves to the text span.
  - `.act.spin .blades` rotates (0.9 s linear infinite, `transform-box: fill-box; transform-origin: center`).
  - `.act.mist .drops circle` uses the drift keyframes (1.6 s, staggered 0.3 s).
  - Drops are hidden unless `.mist`.
  - Under `prefers-reduced-motion: reduce`: no animation on `.spin` / `.mist`, and drops shown at opacity 0.8 while `.mist`.
- [ ] **Step 5: JS.**
  - Write the words to `dec-fan-t` / `dec-fog-t`.
  - Keep the `on` toggles on the parents.
  - Keep `state.fanOnMs` / `state.fogOnMs` = `Date.now()` whenever a tel has the bit set, set in the `tel` branch of `onMessage`.
  - In `drawDecision`, toggle `spin` from `holdOn(v.fan, state.fanOnMs, Date.now(), 1500)` and `mist` likewise for fog.
  - Reset both to 0 in `connect()` with the other state.
- [ ] **Step 6:** Run `make test`. Expected: all pass.
- [ ] **Step 7: On screen.** Use the check broker (1884/9002), the emulator and the twin at `--speed 360 --delta-d 20` on Chennai May 2022. Confirm all of these:
  - the fan spins while Fans ON
  - mist is visible on fog pulses
  - the mist stops about 1.5 s after the twin is stopped
  - a language switch keeps the icons
  - Then the board during the S1 check.
- [ ] **Step 8: Commit** `dashboard/index.html dashboard/style.css dashboard/app.js dashboard/proto.js dashboard/test/proto.test.mjs host/tests/test_dashboard_files.py` with the message `feat(dashboard): spinning fan and misting fogger icons driven by the board's commands`.
