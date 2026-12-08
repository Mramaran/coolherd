# CoolHerd on the QuickConnect kit alone: design

Date: 4 December 2026. Status: approved by the team on 4 December 2026, with the learned moisture factor μ included. Nothing here has been built or run on the board. The contest deadline is still unconfirmed; the plan assumes 21 December 2026.

How to read the labels in this document:

- **[M]** stated in the kit manual, QC-BEKITPOC2Z Manual R15UZ0015EU0101 Rev.1.01 (24 Jul 2026).
- **[F]** stated in the Renesas FSP online documentation (v6.7.0 pages for `rm_mqtt_onchip_da16xxx`, `rm_wifi_da16xxx`, `r_flash_hp`, `r_iwdt`).
- **[R]** stated in the QuickConnect Studio V1.6.1 release note (R15UZ0016EU0100).
- **[H]** stated in the RA6E2 Group datasheet (R01DS0410EJ0150) or hardware manual (R01UH0988EJ0150).
- **[A]** stated in the DA16200/DA16600 AT command manual, UM-WI-003 Rev.3.8.
- **[P]** stated in our accepted proposal.
- **[call]** a design decision made in this document; change it if you disagree.
- **TO CONFIRM** not verified; the fastest check is given next to it or in section 7.

---

## 0. One question, then assumptions

**Question (it changes the plan, not the architecture).** The official contest page (vlsid.org/call-for-design-contest) lists "Demo video submission: 30th Nov 2026 – 03rd Dec 2026", "Final project submission: 04th Dec 2026" (today) and "Final project acceptance: 18th Dec 2026", with the conference on 2–6 January 2027. Our own proposal planned 9 Nov–3 Dec. The kit has only just arrived. **What submission and demo dates does your acceptance email give?** Another team's public notes (github.com/mohamedzayn472/VLSID, unverified, third-party) say their acceptance email sets 21 December 2026, 11:59 PM, for both the proof-of-concept video and the implementation report, with teams then selected to demo at the conference. The plan in section 9 assumes that date, with a freeze on Friday 18 December; it is ordered so that a smaller but honest demo exists after 3 days and after 10 days if the real deadline is earlier.

**Assumptions used below**

1. One laptop is available for the simulator, broker and dashboard. The machine this was written on runs Linux; the manual's prerequisites say Windows [M]. SEGGER documents RTT Viewer for Linux; J-Flash Lite on desktop Linux is TO CONFIRM (section 7, risk 12).
2. A phone hotspot (2.4 GHz, WPA2) is the demo network. WPA2 is the template default [M]; the SSID and passphrase must not contain commas [F].
3. "No extra hardware" is strict: nothing is wired to the board. Household heat sources used for the real-sensor test (breath, a cup of hot water, the laptop's exhaust vent) do not count as project hardware.
4. The team can register a free AWS account if the fallback broker is needed.
5. There is one kit, so board time is a shared resource. Long board runs are scheduled overnight and the bulk of the comparison runs on the PC (section 5).

**Conflicts between the brief and the PDFs (PDFs win)**

| # | Brief / proposal says | Documents say | Consequence |
|---|---|---|---|
| 1 | Kit manual is attached | Only the proposal PDF is in the project folder | I used Renesas's published Rev.1.01. It matches every item in the brief's hardware and toolchain facts. |
| 2 | "Unconfirmed: BLE on the DA16600 in QuickConnect Studio" | Manual uses the DA16600 "for Wi-Fi communication" [M]; release note lists BLE = DA14531, DA14535 and Wi-Fi = DA16200, DA16600 [R]; FSP driver supports "DA16600 (currently Wi-Fi features only)" [F]; the module's AT set has only BLE name, advertising start/stop and provisioning status, no data commands [A] | Treat DA16600 BLE as not available. BLE means the DA14531 Pmod and a second firmware build. |
| 3 | Proposal: the DA16600 gives Wi-Fi and BLE together [P] | Same as row 2, and both radio Pmods use Pmod 1 | Wi-Fi and BLE cannot run at the same time. Proposal section E must change (section 8). |
| 4 | "Only one radio Pmod at a time" | True for the board as shipped. Pmod 2 can be re-configured to Type 3A by closing and opening solder-bridge jumpers [M] | Not used: it needs soldering and leaves the I2C sensor without a connector. |
| 5 | Proposal: relays, traffic-light LED, buzzer, heat chamber, ADC current sensing, ₹800 [P] | Not in the kit; brief says buy nothing | Replaced by the simulated shed, the two LEDs and on-time × assumed rating (sections 5 and 8). |
| 6 | Sample every 10 s | The template's sensor-manager acquisition interval has a "tested maximum supported value" of 8 seconds [M, BLE exercise] | Sensor is read at ≤ 8 s; the controller consumes the latest reading on its own 10 s tick. |
| 7 | Offline-first | The stock AWS template calls `utils_halt_func()` when a publish fails [M, code block 10] | The comms code must be rewritten as a reconnecting state machine. This is the largest firmware change. |
| 8 | Target "time above THI 72 at least 25 % lower than timer" [P] | Physics, not a document: in peak summer both Indian climates sit above THI 72 nearly all day whatever the controller does (40 °C / 20 % gives THI 83.8; 33 °C / 80 % gives 87.7) | Keep the metric but add heat load (THI-hours above 72) as the headline, and include a shoulder-season week. Details in section 5. |
| 9 | Fogging in dry air gives a large THI reduction (implied by the constant-wet-bulb model [P]) | Proposal ref [4] itself (Gowtham et al. 2024, full text read): outside air 36.4–41.0 °C at 17–33 % RH, cooling of 2.6–9.2 °C, RH up 13–47 points, and **THI down by only 0.3–1.5 units**. The shed gained about 2.4 times the moisture that ideal evaporative cooling would add | The constant-wet-bulb prediction is optimistic by about 3 THI points against that trial. The controller learns a second number, a moisture factor μ, next to ε (section 3.2). This strengthens the proposal's thesis, but it also means Δ = 2 may refuse most fogging even in dry air. See risk 2. |
| 10 | "The fogger is pulsed (e.g., 1 min ON / 4 min OFF, after [4])" and a fan-plus-fogger system [P] | Ref [4] used foggers only, no fans, and gives a timer "operational time interval" of 2, 4 or 6 minutes without separate on and off durations | Keep 1 min on / 4 min off as our own default and drop the "after [4]" attribution (section 8). |
| 11 | Zones at 72 / 78 / 84 [P] | Two different published scales are mixed: Armstrong 1994 uses below 72, 72–79, 80–89, 90 and above; the Livestock Weather Safety Index uses 74, 78 and 84 | No change to the defaults, which are configurable. Cite each threshold to its own scale in the report. |

---

## 1. Intent, goals, non-goals

**Intent.** Show judges that the CoolHerd controller is real firmware on the RA6E2 that makes a physically sound decision no timer or thermostat makes: it fogs only when the air can take the water. The shed, the weather and the actuators are simulated and are labelled as simulated everywhere.

**Goals**

- All sensing maths, the fog decision, the forecast, the welfare counters, the log and the fail-safes run on the chip.
- A closed loop: the chip's fan and fog commands change the simulated shed air that the chip then reads.
- The real HS4001 is used live, and the fog decision can be shown reacting to real humid and real dry air.
- A fair comparison of timer, thermostat and CoolHerd on identical replayed weather, plus a THI-only controller and ablations that isolate the novelty.
- Works with no internet.

**Non-goals.** Driving real loads; any claim about real cows, real water or real energy; battery-life figures (the kit cannot measure current).

**Anti-goals.** A result that looks measured but is simulated. A demo a judge could mistake for a canned animation. A controller tested only against its own equations.

---

## 2. Phase 1: five designs compared

Scores are 1–5 and **5 is always the good end**: for effort, 5 means least work; for risk, 5 means least likely to fail; for offline, 5 means no network of any kind is needed.

### A. Wi-Fi hardware-in-the-loop over MQTT

A Python shed model on the laptop exchanges one message per simulated 10 s with the board through an MQTT broker (a local Mosquitto, or AWS IoT as the manual shows). The DA16600 carries everything. The judge sees a live dashboard where the chip's decisions bend the shed's THI curve.

| Criterion | Score | Reason |
|---|---|---|
| Demo impact | 5 | Closed loop is visible: fog command on the board, THI falling on the screen a moment later. |
| Technical credibility | 5 | Plant and controller are separate programs on separate machines; the plant can be made deliberately different from the controller's model. |
| RA6E2 capability shown | 4 | FPU maths, FreeRTOS tasks, UART to the radio, I2C sensor, data flash, IWDT; the simulation itself runs on the PC. |
| Effort | 3 | Reuses the manual's AWS template, but the comms path must be rewritten and a PC twin written. |
| Risk | 3 | Depends on a non-AWS broker working through QuickConnect Studio (TO CONFIRM) and on loop latency. |
| Offline | 4 | Local broker on a hotspot needs no internet; it still needs Wi-Fi. With AWS this drops to 1. |

### B. Phone simulator over BLE

The DA14531 Pmod links the board to a phone. A phone-side program (a Web Bluetooth page or a custom app) runs the shed model and writes T and RH to the board.

| Criterion | Score | Reason |
|---|---|---|
| Demo impact | 4 | A pocket demo with no laptop is striking. |
| Technical credibility | 3 | The physics would live in a hastily written phone page, hard to test or reproduce. |
| RA6E2 capability shown | 3 | Same control code, but no Wi-Fi, no cloud path, no log sync. |
| Effort | 1 | The generated BLE firmware speaks the QuickConnect Sandbox app's protocol [M]; a phone simulator means reverse-engineering that GATT service or replacing it. |
| Risk | 1 | Undocumented protocol, phone OS Bluetooth quirks, no fallback. |
| Offline | 5 | Needs nothing but the phone. |

### C. Shed model inside the firmware

The plant model is compiled into the chip next to the controller, with a small weather table in flash. The radio only streams telemetry to a dashboard.

| Criterion | Score | Reason |
|---|---|---|
| Demo impact | 3 | Runs anywhere from a USB power bank, but the dashboard is one-way. |
| Technical credibility | 2 | Controller and plant written by the same people in the same binary look like a canned animation; nothing external can disturb it. |
| RA6E2 capability shown | 5 | The FPU integrates the shed model and runs the controller. |
| Effort | 4 | No protocol, no lock-step; the model is about a hundred lines of C. |
| Risk | 5 | No network dependency in the loop. |
| Offline | 5 | Fully self-contained. |

### D. Node-RED as simulator and dashboard

Node-RED flows on the laptop hold the shed model in function nodes and draw the dashboard; the board runs a lightly modified stock template.

| Criterion | Score | Reason |
|---|---|---|
| Demo impact | 4 | A dashboard appears quickly, and the manual itself names Node-RED as a dashboard option [M]. |
| Technical credibility | 3 | Physics in function nodes cannot be unit-tested or batch-run for validation; a second implementation would be needed for the plots. |
| RA6E2 capability shown | 3 | Same as A in principle, but the low-code framing invites doing less on the chip. |
| Effort | 4 | Fast to a first picture. |
| Risk | 3 | Same broker dependency as A, plus flows that are awkward to version and review. |
| Offline | 4 | Local, on the hotspot. |

### E. USB twin over the J-Link debug channel (no radio in the loop)

The same PC twin as A, but samples and commands travel through SEGGER RTT over the on-board debugger's USB cable.

| Criterion | Score | Reason |
|---|---|---|
| Demo impact | 2 | A cable demo does not show the kit's wireless parts. |
| Technical credibility | 4 | Still true hardware-in-the-loop, deterministic, no packet loss. |
| RA6E2 capability shown | 3 | Control code only; radios idle. |
| Effort | 3 | RTT is already in the generated project [M]; host-side scripting is new. |
| Risk | 4 | The host library calls exist (pylink-square `rtt_read`, `rtt_write`); not yet tried on this board. |
| Offline | 5 | No network at all. |

### Choice

**A is the spine, with a local broker.** It is the only design that scores top on both impact and credibility, and it reuses the one Wi-Fi example the manual documents step by step.

Three ideas from the others are folded in where they are cheap:

- From **C**: a small on-chip scenario ("DEMO" source) as the stand-alone fallback for a booth with no laptop or no Wi-Fi. It is never used for results.
- From **B**: a second build with the DA14531 and the stock Sandbox app, re-skinned through `gui_cfg.json` [M], to keep the proposal's "phone status without internet" claim honest.
- From **E**: an optional USB transport for faster board runs and as the fallback if venue Wi-Fi fails.

**D is dropped.** The dashboard is a single static web page on the same broker, and the physics stays in testable Python.

One more element is added that none of the five has on its own: the control code is written as portable C with no FSP includes, so **the identical source files compile on the PC**. That gives fast software-in-the-loop (SIL) sweeps and a check that the chip and the PC produce the same decisions for the same samples.

---

## 3. Phase 2: the chosen design

### 3.1 Architecture and data flow

```
                    LAPTOP                                              PHONE
 ┌──────────────────────────────────────────────────┐        ┌────────────────────────┐
 │  weather CSV ──► SHED TWIN (Python)              │        │ dashboard page         │
 │  (Open-Meteo)    plant model, 10 s steps         │        │ alerts in ta / hi / en │
 │                    │ sample n      ▲ actuators n │        └───────────▲────────────┘
 │                    ▼               │             │                    │ MQTT over WebSocket
 │              ┌─────────────────────────────┐     │                    │
 │              │ Mosquitto broker (1883, WS) │◄────┼────────────────────┘
 │              └──────┬───────────────▲──────┘     │
 │   logger + plots ◄──┤               │            │
 │   dashboard (browser)◄──────────────┘            │
 └─────────────────────┼────────────────────────────┘
                       │ Wi-Fi, phone hotspot, 2.4 GHz WPA2
               ┌───────▼────────┐  UART, AT   ┌─────────────────────────────────────────────┐
               │ DA16600 Pmod   ├─────────────┤ RA6E2 on BGK-RA6E2                          │
               │ MQTT runs here │   Pmod 1    │                                             │
               └────────────────┘             │  comms task ◄── queues ──► control task     │
               ┌────────────────┐  I2C        │                                             │
               │ HS4001 Pmod    ├─────────────┤  source select:  SIM | REAL | DEMO          │
               └────────────────┘   Pmod 2    │  psychrometrics → forecast → zone →         │
                                              │  fog gate → pulse timer → welfare → log     │
                                              │                                             │
                                              │  LED1 = fan   LED2 = fog   S1 = switch      │
                                              │  data flash (log + state)      IWDT         │
                                              └───────────────────┬─────────────────────────┘
                                                                  │ USB: flashing, RTT log,
                                                                  ▼ optional fast SIM transport
                                                               laptop
```

TLS, TCP and MQTT run inside the DA16600; the MCU drives it with AT commands through the FSP driver [F]. The MCU therefore carries no TLS stack.

**One 10 s cycle in SIM mode (lock-step)**

1. The twin publishes sample *n*: sequence number, simulated time, and the T and RH its sensor model produces.
2. The comms task receives it and passes it to the control task through a queue.
3. The control task validates the sample, computes THI and wet-bulb, updates the forecast, picks the zone, evaluates the fog gate, advances the pulse timer, updates welfare counters, sets the LEDs, writes a log record if a 15-minute slot has closed, and refreshes the watchdog.
4. The control task hands telemetry *n*, including the fan and fog commands, to the comms task, which publishes it.
5. The twin receives the commands for *n*, integrates the shed for 10 simulated seconds with them, and produces sample *n+1*.

The twin never sends sample *n+1* before it has the commands for *n*. A decision made on sample *n* therefore acts on the interval *n → n+1*, exactly as in a real 10 s loop, whatever the network delay.

**In REAL mode** step 1 is a read of the HS4001 on a 10 s tick, steps 3–4 are unchanged, and the twin is not in the loop. **In DEMO mode** step 1 comes from the on-chip scenario.

### 3.2 Shed and weather model

**Principle: the plant must not be the controller's own equation.** The controller assumes a static relation, T′ = T − ε(T − Tw). The twin instead integrates mass and energy balances with ventilation, animal heat, roof gain and droplet evaporation. The effective ε then varies with wind and fan state, which is what gives the on-chip ε learning something real to learn.

**Shared psychrometrics (twin and chip)**

```
THI    = (1.8*T + 32) - (0.55 - 0.0055*RH) * (1.8*T - 26)              NRC form [P ref 2]
Tw     = T*atan(0.151977*sqrt(RH + 8.313659)) + atan(T + RH) - atan(RH - 1.676331)
         + 0.00391838*RH^1.5*atan(0.023101*RH) - 4.686035              Stull 2011 [P ref 3]
es(T)  = 0.61094 * exp(17.625*T / (T + 243.04))      kPa               Magnus form (TO CONFIRM citation)
e      = RH/100 * es(T)
w      = 0.622 * e / (P - e)                         kg/kg,  P = 101.325 kPa
gamma  = 0.000662 * P                                kPa/K, psychrometer constant
```

T in °C, RH in %. Stull's fit is stated for 5–99 % RH and −20 to 50 °C at standard sea-level pressure, with an error of −1 to +0.65 °C (confirmed from the paper's abstract and Stull's textbook). Raichur is roughly 400 m up, so its Tw carries a small extra error (TO CONFIRM: quantify with a pressure-corrected iteration in the twin and report it).

**Controller's fog prediction (on chip) [P, with two changes]**

```
D     = T - Tw                          wet-bulb depression
dT    = eps_hat * D
T'    = T - dT
e'    = e + mu_hat * gamma * dT         moisture gained; mu_hat = 1 is the ideal constant-wet-bulb line
RH'   = min(100, 100 * e' / es(T'))
THI'  = THI(T', RH')
gain  = THI - THI'
fog allowed  if  gain >= delta
```

Change 1 [call]. The proposal says RH′ comes "from the psychrometric equation". Writing it as a *difference* between two states on the same wet-bulb line makes the saturation term cancel, so ε = 0 returns exactly the measured RH. That avoids a 1–2 % RH mismatch between Stull's fit and the psychrometric equation.

Change 2 [approved by the team]. A learned moisture factor μ. With μ fixed at 1 the model is exactly the proposal's. But the inside-versus-outside figures in proposal ref [4] imply μ of about 2.4 (those figures also include moisture from the animals), and at 39.8 °C / 19 % with ε = 0.5 the predicted gain is 4.7 THI points with μ = 1 against 1.7 with μ = 2.4. The paper measured 0.3–1.5. Without μ the chip would approve fogging that the field data say is barely worth it. μ is learned from each pulse the same way ε is (section 4). To stay strictly with the proposal, hold μ at 1 and report the prediction error instead.

**Plant model in the twin** (three states: T_in, w_in and W, the water lying on wet surfaces; integrated in 1 s sub-steps, ten per sample)

```
Q        = Q_inf + Cv*A_open*v_wind + fan*Q_fan                     m3/s  air exchange
m_air    = rho * Q

n_hpu    = N * (5.6*m^0.75 + 22*Y) / 1000                                 heat-producing units, CIGR 2002 eq. 4
Phi_tot  = n_hpu * (1000 + 4*(20 - T_in))                           W     CIGR 2002 eq. 24 (cattle)
Phi_s    = max(0, n_hpu * (0.8*(1000 + 4*(20 - T_in)) - 0.38*T_in^2))   W  CIGR 2002 eq. 29, sensible part
Phi_l    = Phi_tot - Phi_s                                          W     latent part

T_sa     = T_out + alpha*G/h_o                                      °C    sol-air temperature
Q_roof   = U_r * A_r * (T_sa - T_in)                                W

D_in     = max(0, T_in - Tw(T_in, RH_in))
t_life   = d0^2 / (K0 * D_in),   K0 = 8*k_air / (rho_w*h_fg)        s     droplet lifetime, d²-law
f_evap   = 1 - (1 - min(1, t_res/t_life))^1.5                             fraction of spray that evaporates in the air
m_evap   = fog * m_fog * f_evap                                     kg/s  cools the air
m_waste  = fog * m_fog - m_evap                                     kg/s  lands on floor and animals
m_surf   = k_surf * W * (1 - RH_in/100)                             kg/s  evaporates later from wet surfaces;
                                                                          its heat comes from the floor, not the air

dT_in/dt = ( m_air*cp*(T_out - T_in) + Phi_s + Q_roof - m_evap*h_fg ) / (rho*V*cp*k_mass)
dw_in/dt = ( m_air*(w_out - w_in) + Phi_l/h_fg + m_evap + m_surf ) / (rho*V)
dW/dt    = m_waste - m_surf
w_in     = min(w_in, w_sat(T_in))
```

The wet-surface term is what lets the twin reproduce the field result that humidity rises more than ideal evaporative cooling explains. It adds moisture without cooling the air, so over-spraying can raise THI.

**Sensor model in the twin.** First-order lag on T_in and RH_in, plus seeded Gaussian noise, then rounding to hundredths (the template carries sensor values as integers ×100 [M]). The seed is fixed per run so all controllers see identical weather noise.

**Cow-level air speed (secondary metric only).** THI ignores air movement, so a T/RH sensor cannot see most of what a fan does for a cow. The twin therefore also reports the wind- and sun-adjusted index of Mader, Davis & Brown-Brandl (2006, J. Anim. Sci. 84:712–719; coefficients confirmed from the abstract):

```
THI_M   = 0.8*T + (RH/100)*(T - 14.3) + 46.4             the THI form that paper is built on, not the NRC form
THI_adj = 4.51 + THI_M - 1.992*v_cow + 0.0068*G_cow      v in m/s, G in W/m2
```

Inputs [call]: `v_cow = 0.5·v_shed + 1.5·fan` in m/s, where `v_shed` is the 10 m wind already scaled to shed height and 1.5 m/s is the middle of the 1–2 m/s at-cow air speed that current dairy ventilation guidance asks of fans; `G_cow = 0`, because the cows are under the roof.

Caveats to print with it: it was fitted to outdoor feedlot beef steers on summer afternoons, and the wind-sensor height could not be established from the sources reached. The controller never sees THI_adj. It is reported next to plain THI so the fans' benefit is neither hidden nor overstated.

**Parameters**

Two parameter sets are kept. The **calibration shed** copies the trial in proposal ref [4] so the twin can be checked against published numbers. The **demo shed** is a slightly larger shed with fans, used for the comparison.

| Symbol | Meaning | Calibration shed | Demo shed | Source and status |
|---|---|---|---|---|
| N, m, Y | cows, body mass, milk yield | 8, 375 kg, 8 kg/day | 20, 400 kg, 10 kg/day | Ref [4]: eight HF × Deoni cows of 350–400 kg; milk yield is [call]. Demo shed is [call] |
| floor, V, A_r | floor area, air volume, roof area | 48 m², 144 m³, 55 m² | 70 m² + alley, 350 m³, 110 m² | Ref [4]: 9.2 × 5.22 m. Demo: 3.5 m² covered floor per cow, IS 12237:1987 Table 1 (confirmed). Heights are [call] |
| Phi equations | heat and moisture production | as written | as written | CIGR 2002 (Pedersen & Sällvik), eqs. 4, 24, 29, confirmed. Fitted to European housing; the report notes sensible heat is lower for high-yielding cows |
| U_r, alpha, h_o | roof U-value, absorptance, outside film | 6 W/m²K, 0.65, 20 W/m²K | same | Sol-air method, ASHRAE Fundamentals. Values TO CONFIRM |
| Q_inf, Cv, A_open | still-air exchange, opening coefficient, open side area | 0.5 m³/s, 0.3, 14 m² | 1 m³/s, 0.3, 30 m² | Wind-driven flow Q = Cv·A·v, ASHRAE Fundamentals. TO CONFIRM; swept |
| Q_fan | extra exchange with fans on | none (the trial had no fans) | 10 m³/s | Two 36-inch fans at 10,000–11,500 cfm each, Kansas State EP76 (confirmed). Guidance of 1,500 cfm per cow gives a similar figure |
| m_fog | total spray rate | 12 foggers × 5.5 L/h = 66 L/h | 20 × 5.5 L/h = 110 L/h | Ref [4] used Netafim CoolNet Pro four-way foggers at 4–5 bar; Netafim lists 5.5, 7.5 or 14 L/h per nozzle. The paper states 12 L/h each, which exceeds its own measured pump flow of 3.2 L/min with 18 foggers, so the rate is swept |
| d0, t_res | droplet diameter, residence time | 65 µm, 6 s | same | 65 µm from ref [4] and Netafim (confirmed). Residence time is [call]. d²-law citation TO CONFIRM |
| k_surf | wet-surface evaporation rate | fitted | same value | No source; fitted in calibration |
| k_mass | lumped thermal mass multiplier | fitted, start at 3 | same value | No source; fitted in calibration |
| sensor lag, noise | HS4001 behaviour | 4 s; 0.1 °C; 0.5 % RH | same | HS400x datasheet R36DS0022EU0104: RH response 4 s typical, accuracy ±1.5 % RH and ±0.2 °C typical (confirmed). Noise figures are [call] |

**Calibration target, and what a first check showed.** Ref [4] ran at Raichur in April–May 2022 with outside air of 36.4–41.0 °C at 17–33 % RH and reports three things: cooling of 2.6–9.2 °C, RH up 13–47 points, and THI down 0.3–1.5 units. The twin is accepted only if the calibration shed, replaying Raichur weather for those weeks, lands inside **all three** ranges.

A throwaway steady-state calculation with the draft numbers gave this. It is a plausibility check on a PC, not a result:

- With evaporation in the air only (k_surf = 0), the model reproduces the cooling and the humidity rise but gives THI gains of 2–9 points. That is far above what the trial measured.
- With wet-surface evaporation switched on, the gain falls to the trial's order, and heavy spraying in still air makes THI worse than no fog at all.
- At 33 °C / 80 % RH, fog gains at most about 2 THI points and usually under 1, and only 4–40 % of the sprayed water evaporates in the air.

So the twin cannot be calibrated on temperature and humidity alone, and the two fitted parameters matter. This is the main modelling risk (section 7).

**Weather.** Hourly data from the Open-Meteo Historical Weather API: endpoint and variable names confirmed; ERA5 at 0.25° or ERA5-Land at 0.1°; licence CC BY 4.0 with a link to open-meteo.com. NASA POWER's hourly API is the alternative (parameters T2M, RH2M, WS2M, ALLSKY_SFC_SW_DWN; a live call for Raichur worked).

```
https://archive-api.open-meteo.com/v1/archive?latitude=16.2012&longitude=77.3245
  &start_date=2022-05-01&end_date=2022-05-07
  &hourly=temperature_2m,relative_humidity_2m,shortwave_radiation,wind_speed_10m
  &wind_speed_unit=ms&timezone=Asia%2FKolkata&format=csv
```

Wind defaults to km/h; `wind_speed_unit=ms` is TO CONFIRM by looking at the returned header.

| Region | Place | Why | Weeks (fixed before any run) |
|---|---|---|---|
| Hot-dry | Raichur, Karnataka (16.2012 °N, 77.3245 °E) | The site and season of proposal ref [4]'s trial (confirmed from the paper), so the same weather is the calibration case | 1–7 May 2022; shoulder week 1–7 February 2022 |
| Hot-humid | Chennai, Tamil Nadu (13.08 °N, 80.27 °E) | Coastal, humid heat with warm nights | 1–7 May 2022; shoulder week 1–7 January 2022 |

Reanalysis is gridded model output, not a station record, and it is outdoor air, not shed air. The report must say so. Hourly values are interpolated to 10 s (temperature and humidity ratio linearly, not RH), and 10 m wind is scaled to shed height with a fixed factor [call: 0.5].

**Accelerated clock.** Simulated time is `t0 + 10 s × n`. There is no free-running fast clock anywhere. The twin paces itself with `--speed k`: it waits until `10/k` wall-clock seconds have passed since the last sample, or until the board's reply arrives, whichever is later. At `--speed 1` the run is real-time.

**Why the firmware stays consistent with it.** Every controller duration is counted in samples, never in milliseconds:

| Quantity | In samples |
|---|---|
| Fog pulse | 6 on, 24 off |
| Forecast window and horizon | 180 and 180 (kept as 30 one-minute means) |
| Log slot | 90 |
| Probe-pulse wait | 360 |

Time of day, for the learned daily profile and for night/day, is read from the timestamp inside each sample in SIM mode and from the device clock in REAL mode. Wall-clock time is used only for things a human or the hardware must see: LED blink patterns, comms timeouts, switch debounce and the watchdog. A fog pulse of "1 minute" is 6 samples in every mode; at ×20 it lights LED2 for 3 seconds.

The achievable speed is set by the round trip, mainly the pause the template requires after each publish (the manual's code comment says later publishes "will silently fail" without it [M]). With one publish per step the expectation is roughly ×20 to ×40, a simulated day in 35–70 minutes. That figure is an estimate until the echo test in section 7 is run.

### 3.3 Firmware

**Starting point.** The QuickConnect Studio project "Smart Home → Sensor Data to AWS Cloud (MQTT onchip)" with BGK-RA6E2, DA16600 and the HS4001 [M]. It is a FreeRTOS project with a sensor thread and a main thread; sensor readings arrive on `g_sensor_queue`, MQTT goes through `RM_MQTT_DA16XXX_Publish()` on `g_rm_mqtt_onchip_da16xxx_instance`, settings are in `src/user.h` and certificates in `certificate.h` [M]. The manual's screenshot of `user.h` shows `WIFI_SSID`, `WIFI_PWD`, `IO_USERNAME`, `EXAMPLE_MQTT_HOST` and `USER_LED_TOPIC`; there is no port or TLS macro. Port, user name, password and certificate names are properties of the MQTT stack in `configuration.xml` [F]. QuickConnect Studio has no documented graphical FSP configurator, so stacks and properties are changed by editing `configuration.xml`, as the manual does for the button and PWM exercises [M].

**Source layout**

```
core/      portable C, no FSP headers; compiled for the RA6E2 and for the PC
  psychro.c    THI, Stull Tw, es, fog prediction
  forecast.c   one-minute means, least-squares slope, daily profile, blend
  zone.c       thresholds, hysteresis, pre-cooling
  fogctl.c     gate, pulse timer, epsilon learning, probe pulse
  welfare.c    THI-hours, night recovery, yield advisory
  baseline.c   timer and thermostat controllers for the comparison
  logrec.c     pack and unpack log records
  proto.c      parse downlink lines, format telemetry
  ctl.c        ctl_step(state, sample) -> outputs; the only entry point
port/      FSP-dependent
  src_real.c   HS4001 via the generated sensor manager
  src_sim.c    samples from the downlink queue
  src_demo.c   on-chip scenario (stretch)
  comms.c      Wi-Fi + MQTT state machine
  store.c      data flash log and state
  ui.c         LEDs and switch
  wdt.c        IWDT
host/      PC only
  twin/        Python shed model, weather loader, logger, plots
  sil/         the core/ files built natively, driven by the same sample files
  tests/       unit tests for core/
```

Values cross module boundaries as integers (°C × 100, % × 100, THI × 10). Floats live only inside `core/`, in single precision for the FPU [P].

**Tasks and timing**

| Task | Period or trigger | Does | Must never |
|---|---|---|---|
| Sensor (stock) | sensor manager, interval 2 s [call; the manual tested up to 8 s] | reads HS4001, posts latest value, so a reading is never more than 2 s old | — |
| Control | Waits on the sample queue for at most 10 s of wall-clock time. REAL: runs on the 10 s timeout. SIM: runs on each sample. DEMO: scenario tick | runs `ctl_step` if a sample is due, sets outputs, writes log, then refreshes the watchdog at the end of every pass, with or without a sample | block on the network |
| Comms | 100 ms poll (the template's receive interval [M]) | Wi-Fi/MQTT state machine, publish queue, downlink parsing, log sync | halt; it retries with back-off |
| UI | 50 ms | LED patterns, switch debounce and press length | — |
| Idle | — | CPU sleep until next interrupt | — |

The control task talks to the comms task only through two queues. If Wi-Fi or the broker is down, telemetry is dropped at the queue and the 15-minute log records carry the history.

**SIM / REAL / DEMO switch.** One variable, `source`, selects which module supplies samples. It can be changed by a long press of S1, by a downlink command, or at boot. Rules [call]:

- Boot default is REAL. A product that boots into a simulation is a hazard.
- In SIM, if no sample arrives for 30 s of wall-clock time, the board reports `SIM_TIMEOUT` and falls back to REAL.
- Every telemetry message, log block and dashboard panel carries the source, so simulated data cannot be mistaken for measurements.
- Flash writes from SIM runs are off unless a command enables them (`persist=1`), to keep bulk runs from wearing the data flash.
- **Learning runs only where something responds to a pulse.** ε and μ are updated in SIM and DEMO. In REAL mode on this kit there is no fogger, so a "pulse" changes nothing and learning would drive ε to its floor within a few pulses; it is therefore frozen (`learn=0`) and the stored or default values are used. With a real fogger attached it would be switched on.
- Controller state (ε, μ, forecast buffer, daily profile, welfare counters, pulse timer) is kept per source and is reset to defaults by `C;reset=1`, and automatically on every `C;src=` or `C;ctl=` change. The twin sends `C;reset=1` at the start of every run, which is what makes "same initial state" true in the comparison.

**MQTT topics.** `<u>` is `IO_USERNAME` from `user.h` [M]. The stock topic and payload buffers are 64 bytes [M], so the new code uses its own. Defaults in the driver are 512-byte TX and RX buffers and a 2063-byte publish limit [F].

Module limits [A]: 1 to 4 subscribed topics, topics up to 64 bytes, messages up to 2048 bytes. The design needs one inbound topic.

**Payload rule [call]: no commas and no quotes in any payload, in either direction.** The module reports a received message as `+NWMQMSG:<msg>,<topic>,<length>` and takes a publish as `AT+NWMQMSG=<msg>[,<topic>,<retain>]` [A], so a comma inside a payload is a parsing risk on both paths, and JSON is full of them. Fields are `key=value` separated by semicolons. That is also cheaper to build and parse on the MCU than JSON. If a test shows commas and quotes pass cleanly, the format can stay as it is; nothing is gained by changing it.

```
INBOUND (broker -> board), one topic
  <u>/ch/in
     S;<n>;<t>;<T_c>;<H_c>             simulated sample: sequence, epoch seconds, T x100, RH x100
                                       S;4320;1651386600;3300;8000
     C;<key>=<val>[;<key>=<val>...]    command
                                       C;src=sim       C;src=real      C;ctl=coolherd   (or timer, thermo, thi)
                                       C;time=1651386600               C;thr=72:78:84   C;delta=20
                                       C;reset=1       C;learn=1       C;persist=1      C;sync=1
                                       C;fault=sensor  C;hang=1
     A;<seq>                           log blocks received, without a gap, up to this block sequence number

OUTBOUND (board -> broker), integers only
  <u>/ch/tel    one per processed sample
     n=4320;t=1651386600;src=S;ctl=C;T=3300;H=8000;thi=877;tw=3001;thp=869;fc=881;z=3;fan=1;fog=0;why=2;eps=61;mu=140;flt=0
       T,H,tw  hundredths      thi,thp,fc  tenths (thp = predicted THI after fog, fc = 30-min forecast)
       z       zone 0..3       eps, mu  hundredths      src  S|R|D      ctl  C|T|H|I
       why     0 none needed, 1 fogging, 2 blocked: gain < delta, 3 pulse off-phase,
               4 probe pulse, 5 fail-safe, 6 pre-cooling on forecast
     (example: 33.00 C and 80.00 % is THI 87.7, zone 3; predicted gain 0.8 is under the zone-3 limit of 1.0, so fog is refused)

  <u>/ch/evt    on change
     t=1651386600;src=S;code=FOG_BLOCKED;thi=877;gain=8
       codes: ZONE, FOG_BLOCKED, HEAT_SEVERE, SENSOR_FAULT, FAILSAFE_ON, SIM_TIMEOUT,
              NIGHT_NO_RECOVERY, YIELD_ADVISORY, BOOT, WDT_RESET, SYNC_DONE

  <u>/ch/log    one per stored block during sync
     seq=1042;hdr=CC1BFF7A;rec=<112 hex characters>

  <u>/ch/stat   at connect: firmware version, source, controller, thresholds, eps, mu, counters
  <u>/ch/lwt    last-will "offline" (the driver supports a last-will topic and message [F])
```

> **Amendment, 8 December 2026 (Plan 2).** The telemetry line ends with two more fields, `;g=<predicted gain, tenths>;ev=<event bit mask>`, so one message per step carries everything the twin needs. The `YIELD_ADVISORY` event line ends with `;day=<local day index>`. The `stat` line is defined in `docs/2026-12-08-coolherd-plan2-mqtt-design.md`, section 4.3. Worst-case outbound line: 200 characters (`stat`); telemetry 171.

Alert wording is not in the firmware. The board sends a code; the dashboard holds the Tamil, Hindi and English strings. That keeps three languages out of 256 KB and lets a translator fix text without reflashing [call].

**Time.** The board has no clock of its own worth trusting (the on-chip 32.768 kHz oscillator is ±10 % [H]). In SIM, time comes inside each sample. In REAL, the PC logger sends `C;time=<epoch>` whenever it sees the board's `stat` message at connect. Until then the board counts from boot and marks its log blocks "unsynced". The driver also offers SNTP [F], which needs internet and is not relied on.

**Broker choice:** a local Mosquitto with a username and password on port 1883. The driver supports "unsecured MQTT with username/password" and a configurable host name or IP and port [F], and its source turns TLS off when a user name and password are set and on when all three certificates are set; there is no separate TLS switch. So the route is: set user name, password and port 1883 in `configuration.xml`, leave the certificate names empty. A later QuickConnect Studio release (V1.7.0) also lists an Adafruit IO application for the DA16600, which authenticates the same way. This is still TO CONFIRM by trying it; the fallback is AWS IoT exactly as the manual describes [M], with the same topics.

**BLE role.** None in the Wi-Fi build. A second build, "CoolHerd-BLE", starts from "Wearables & Personal Healthcare → Sensor Data over BLE" with the DA14531 [M], links the same `core/`, runs in REAL mode, and edits `gui_cfg.json` so the QuickConnect Sandbox app shows T, RH, THI, wet-bulb, predicted THI after fog, zone, fan and fog as read-only values with a THI gauge. The manual shows float parameters, gauges with minimum and maximum, a toggle and a button being defined this way [M]. The toggle that the stock code routes to `handle_write_led()` [M] becomes "acknowledge alert". Whether the app accepts more than two parameters in a list is TO CONFIRM. No example of a phone-writable numeric parameter was found (every published example is read-only or constant), so the phone shows status and cannot feed the board test values.

**Watchdog and fail-safe**

| Fault | Detection | Response | Within |
|---|---|---|---|
| Control loop hangs | IWDT not refreshed. It is refreshed only at the end of each pass of the control task, never from a timer or the idle task. A pass happens at least every 10 s even when no sample arrives, so a stalled simulator is not a hang | MCU reset; the boot event reports the cause from the reset-status flag RSTSR1.IWDTRF [H] | about 35 s nominal: 2048 counts at 15 kHz ÷ 256 [F]. The oscillator is 13.5–16.5 kHz [H], so 32–39 s. The exact period options for the RA6E2 are TO CONFIRM |
| Sensor read fails, or value implausible (T outside −10…60 °C, RH outside 0…100 %, or frozen for 30 samples) | return code and range check in `src_real.c` | fans ON, fog OFF, both LEDs fast-blink, `SENSOR_FAULT` and `FAILSAFE_ON` events | the same sample |
| No simulated sample | 30 s wall-clock timeout | fall back to REAL; if REAL is also bad, fail-safe as above | 30 s |
| Wi-Fi or broker lost | driver errors, missing publish acknowledgements | control continues; comms retries with back-off; log keeps filling | no effect on control |
| After any reset | — | outputs start in the fail-safe state (fans ON) until the first valid sample | first sample |

The IWDT on RA parts is normally started by the option-setting memory (OFS0), configured on the BSP tab, and the counter does not run under the debugger unless a debug-stop bit is cleared [F]. So the watchdog test must be done with the board free-running. OFS0 appears in `configuration.xml` as `config.bsp.option_setting.ofs0.*` properties; setting them there inside QuickConnect Studio is TO CONFIRM.

**Sleep.** The idle task puts the CPU to sleep until the next interrupt. The firmware counts the fraction of time spent asleep and reports it. No battery-life number is claimed, because the kit has no way to measure current [call]. The proposal's wording changes accordingly (section 8).

**Compact flash log.** The 4 KB data flash is the store. It can be written while the program runs, whereas writing code flash needs the routines in RAM with interrupts off [F], which would drop bytes from the radio's UART.

A week of raw 10 s samples is 60,480 records. The controller does not need them after it has acted on them. What the welfare analytics, the dashboard history and an insurer or vet would need is the summary, so the log stores **one 4-byte record per 15 minutes**.

```
Data flash, 4096 bytes: 64-byte erase blocks, 4-byte minimum program unit [H]
  blocks 0..1    controller state, two alternating copies with a CRC
  blocks 2..63   log ring, 62 blocks

Log block (64 bytes) = 8-byte header + 14 records of 4 bytes
  header word 0, uint32 little-endian
     bits 31..28  0xC        format marker
     bit  27      1 = slot number comes from synced time, 0 = counted from boot
     bit  26      1 = records came from SIMULATED samples
     bits 25..0   slot number of the first record;  slot = epoch seconds / 900
                  (example: 1651386600 / 900 = 1834874 = 0x1BFF7A; synced and simulated gives 0xCC1BFF7A)
  header word 1, uint32 little-endian
     block sequence number: +1 for every block ever started, never reset

Record, uint32 little-endian
     bits  7..0   mean THI     (value - 50) * 4        50.00 .. 113.75
     bits 15..8   maximum THI  same coding
     bits 22..16  mean RH      whole percent
     bits 26..23  fan on-time  whole minutes, 0..15
     bits 29..27  fog pulses   0..7
     bit  30      a fault or fail-safe occurred in this slot
     bit  31      0 = record written
```

Capacity: 62 × 14 = 868 records = **9.0 days**, of which at least 8.9 days are always intact because the ring erases one block (3.5 hours) at a time. A power cut loses at most the 15-minute slot in progress. One day of raw samples would have been 8,640 records; the same day is 96.

A new block is started when the current one is full, when the slot number is not the next one (a power gap, or time jumping), when the source changes, and when time first becomes synced. Unused record positions in a closed block stay blank. Ordering never depends on time: the block sequence number is the only order, and at boot the board finds the highest one and continues from it.

Mean temperature is not stored. It can be recovered approximately from mean THI and mean RH; that is acceptable for a history view and is stated on the dashboard [call].

Flash facts this relies on, all confirmed [H]: a 4-byte record can be programmed on its own; an erased cell reads as "undefined", so the write position is found with the driver's blank check and never by reading; endurance is at least 100,000 erase cycles (the datasheet says 125,000 in one table and 100,000 on its feature page), against one erase per block per nine days here. A ten-line write-and-read-back test on the board still comes first.

**State block** (about 48 bytes, written once per simulated or real day and on configuration change): ε and μ, the daily THI profile as 24 one-byte entries coded like the log's THI field, today's and yesterday's THI-hours, daytime mean, date of the last severe day, last acknowledged block sequence, thresholds, reset counters, CRC.

**Sync.** When MQTT comes up, the board publishes every closed block with a sequence number above the last acknowledged one on `<u>/ch/log`. The PC logger answers `A;<seq>` with the highest sequence number it has stored without a gap, and only then does the board advance. Re-sending a block is harmless because the logger stores by sequence number. "No lost records" is checked end to end by the logger: block sequence numbers must be consecutive, and inside the offline window the slot numbers must be consecutive too.

**Flash and RAM budget.** All figures are estimates. The first job on day 1 is to build the unmodified template and read the real numbers from its `.map` file.

| Code flash (256 KB) | Estimate |
|---|---|
| BSP, HAL drivers (UART, I2C, GPT, ICU, flash, IWDT, I/O) | 15–20 KB |
| FreeRTOS kernel | 8–10 KB |
| DA16xxx Wi-Fi, AT transport, on-chip MQTT client | 12–20 KB |
| Sensor manager, HS4001 driver | about 5 KB |
| RTT and logging | 3–5 KB |
| C library: integer `snprintf`, single-precision `atan`, `exp`, `sqrt` | 8–12 KB |
| Certificates, only for the AWS fallback | about 5 KB |
| CoolHerd `core/` and `port/` | 10–15 KB |
| **Total** | **about 65–90 KB, roughly a third of the part** |

Float formatting in `printf` is avoided (integers ×100, as the template does [M]); enabling it would add 10 KB or more.

| RAM (40 KB) | Estimate |
|---|---|
| Wi-Fi driver command buffers, defaults 1500 + 3000 bytes [F] | 4.5 KB |
| MQTT RX + TX buffers, defaults 512 + 512 [F] | 1 KB |
| Task stacks: control 2 KB (float), comms 3 KB, sensor 2 KB, UI 0.5 KB, idle and timer 1 KB | 8.5 KB |
| FreeRTOS heap for queues and control blocks | 2–4 KB |
| RTT buffers | 1–2 KB |
| CoolHerd state: 30 one-minute means, daily profile, counters, one log block, two message buffers | under 1 KB |
| Driver and BSP statics, main stack | 3–5 KB |
| **Total** | **about 21–27 KB** |

The Wi-Fi driver also has a "socket RX buffer" option defaulting to 8192 bytes, described as "not used with on-chip APIs" [F]. If the build still allocates it, that is a fifth of the RAM and it must be reduced (TO CONFIRM from the `.map` file).

### 3.4 Using every kit part

| Part | Use |
|---|---|
| RA6E2 FPU | Stull wet-bulb, vapour pressure, regression, all in single precision |
| Data flash | Log ring and controller state |
| IWDT | Recovery from a hung loop, demonstrated with the `C;hang=1` command |
| J-Link | Flashing, RTT log, optional fast SIM transport |
| DA16600 | Wi-Fi and on-chip MQTT for the HIL loop, dashboard, alerts and log sync |
| DA14531 | Separate BLE build for phone status with no network (section 3.3). It is not used alongside Wi-Fi because both need Pmod 1 and the DA16600's own BLE is not exposed by the driver |
| HS4001 | REAL source; live tests below |
| Arduino headers | Unused. Stated as the place a relay shield would go in a later version |

**User switch S1** (on P304, external interrupt 9 [M])

| Gesture | Action |
|---|---|
| Short press | Acknowledge an alert. In DEMO, next scenario |
| Hold 2 s | Cycle the source REAL → SIM → DEMO; the LEDs show the new source for 2 s |
| Held at reset | Start in DEMO for a stand-alone booth |

**Two LEDs.** LED1 is the fan relay, LED2 is the fogger relay. Each has four states, and one of them carries the novelty.

| | LED1 (fan) | LED2 (fog) |
|---|---|---|
| Off | fans off | fog not called for |
| On | fans on | spraying |
| Slow blink, 1 Hz | — | **zone asks for fog, physics gate refused it** |
| Fast blink, 4 Hz | fans on and THI ≥ 84 alert | — |
| Both fast together | sensor fault, fail-safe, fans commanded ON | |
| 50 ms flicker on LED1 | a sample was processed (heartbeat) | |

The LED macros `LED1_LED` and `LED2_LED` come from the generated project [M], so the code does not need pin numbers. For reference, the board schematic and Renesas's lab `configuration.xml` put LED1 on P104 and LED2 on P112, active high. Confirmed on our board on 8 December 2026 with `tools/board_check/led_test.tcl`: driving P104 lit LED1 and driving P112 lit LED2, both active high.

**Live checks of the real HS4001** (REAL mode, nothing simulated). The room is likely near 25 °C and 50 % RH, which is THI 71.8, below the fan-on point of 73.

| Test | Expected physics | Expected controller | Shows |
|---|---|---|---|
| Breathe on the sensor for 10 s | RH jumps above 85 %, T rises 1–3 °C | THI passes 73: LED1 on. Wet-bulb depression is tiny: once THI passes 79, LED2 slow-blinks, fog refused | Response time; the gate reacting to real humid air |
| Hold the board in the laptop's exhaust air | T rises to 35–45 °C, RH falls below 25 % | Fog allowed: LED2 pulses | The gate allowing fog in real dry air |
| Hold the sensor 10 cm above a cup of hot water for under 20 s | T and RH both rise | THI ≥ 84 alert, fog refused | Alert zone. Keep it short to avoid condensation on the sensor |
| Unplug the HS4001 Pmod | I2C error | Fail-safe within one sample | Fail-safe. Hot-unplugging a Pmod is not covered by the manual; do it once for the video and use `C;fault=sensor` otherwise |

Response time is read from RTT timestamps: stimulus to LED change, target ≤ 20 s [P]. The budget is a 10 s control tick, a reading at most 2 s old and the sensor's own response of about 4 s [datasheet], so about 16 s in the worst case. That is why the sensor is read every 2 s and the stimulus is held for 10 s.

---

## 4. Controller details that the proposal leaves open

These are decisions made here so a builder does not have to guess. All are [call].

| Topic | Decision |
|---|---|
| Zones and actions | Zone 0, below 72: everything off. Zone 1, 72–78: fans. Zone 2, 78–84: fans, and fog pulses if predicted gain ≥ Δ. Zone 3, 84 and above: fans, fog pulses if predicted gain ≥ 1, and an alert |
| Hysteresis "±1" | Read literally: a zone is entered at threshold + 1 and left at threshold − 1. So fans come on at 73 and go off at 71, gated fog starts at 79, the alert at 85. CoolHerd and the THI-only controller share this logic exactly; the thermostat has its own temperature hysteresis below; the timer has none |
| Pre-cooling | Entering a higher zone uses max(THI now, THI forecast). Leaving uses THI now only |
| Forecast | `fc = THI + w·slope·30 min + (1 − w)·(profile[t+30] − profile[t])`. `w` is 1 until the daily profile has two full days, then 0.5 |
| Daily profile | 24 hourly means, each updated by an exponential average with weight 0.3 at the end of its hour |
| Zone ≥ 84, "maximum cooling" | Fans on; fog if predicted gain ≥ 1 instead of 2; alert raised. Fogging regardless would contradict the whole idea |
| ε learning | After each pulse, `eps_obs = (T0 + trend − T_min) / (T0 − Tw0)`, where T_min is the lowest temperature up to 12 samples after the pulse starts and `trend` removes the pre-pulse drift. Used only if T0 − Tw0 ≥ 2 °C. `eps ← eps + 0.25·(eps_obs − eps)`, kept within 0.05–0.95. Start value 0.5 |
| μ learning | After each pulse, `mu_obs = (e_at_Tmin − e0 − drift) / (gamma·(T0 + trend − T_min))`, used only if the temperature fell by at least 0.5 °C. `mu ← mu + 0.25·(mu_obs − mu)`, kept within 1.0–4.0. Start value 1.0, which is the proposal's model |
| What ε and μ mean | The trough of one 1-minute pulse, not continuous fogging. The gate tests the predicted trough against Δ; the validation reports time-averaged THI so the benefit is not overstated |
| Probe pulse | If fog has been refused for 360 samples while the zone asks for it and the wet-bulb depression is ≥ 3 °C, one pulse is allowed to refresh ε. Without it a wrong low ε would never be corrected |
| THI-hours | Sum of max(THI − 72, 0) × 10 s, per day, day boundary at midnight IST |
| Night recovery | Recovered if the lowest one-hour mean THI between 20:00 and 06:00 is at least 5 below the 06:00–20:00 mean |
| Severe day | THI-hours above a configurable limit, or THI ≥ 84 for two hours. Raises `YIELD_ADVISORY` with the expected date three days later [P] |
| Thermostat baseline | Fans on at T ≥ 27 °C, off below 26; fog pulses at T ≥ 32 °C, off below 31 |
| Timer baseline | Fans 09:00–19:00; fog pulses 11:00–17:00, 1 minute on, 4 off |
| "THI-only" controller | CoolHerd's zones and hysteresis with the gate removed: fog pulses whenever the zone is 2 or 3. No forecast |

---

## 5. Validation without a heat chamber

**What is compared.** Four controllers on identical inputs: timer, thermostat, THI-only, and CoolHerd. Two ablations of CoolHerd: forecast off, and ε fixed at 0.5. THI-only is the important one, because it is the closest competitor the proposal names and the only difference from CoolHerd is the gate.

**Fairness rules**

1. Same weather file, same noise seed, same plant parameters, same initial state for every controller.
2. The weeks are chosen and written into the repository README **before** any run.
3. All controllers are selectable in the same firmware with `C;ctl=`, so each runs on the chip through the same loop.
4. Plant parameters are swept (ventilation, spray rate, droplet size, herd size, thermal mass) and the comparison is reported across the sweep, not for one tuned set.

**Two ways of running, always labelled**

| Label on every figure | Controller runs on | Used for |
|---|---|---|
| HIL: "controller on RA6E2, shed simulated" | the chip, over MQTT | One hot day per climate for each of the four controllers: 8 simulated days, roughly 5–10 board-hours at ×20–40, one night. A full week of CoolHerd per climate if board time allows |
| SIL: "same C source on PC, shed simulated" | the PC | The full weeks, shoulder-season weeks, parameter sweeps, ablations, the Δ curve |

Every HIL day is also run in SIL, and the fan and fog sequences are compared sample by sample. Any mismatch is reported. That comparison is what entitles the week-long SIL numbers to stand for the chip.

**Metrics**

| Metric | Definition | Replaces in Table I |
|---|---|---|
| Heat load | THI-hours above 72 per day, at the sensor | headline, added |
| Time above THI 72, 78, 84 | hours per day | kept; 72 is expected to discriminate only in shoulder weeks |
| Cow-level heat load | the same using THI_adj | secondary, shows the fans |
| Water sprayed | fog on-time × assumed flow | "relay on-time × rating (ADC current sense)" |
| Water wasted | sprayed minus evaporated, from the twin | new; the direct cost of fogging humid air |
| Fan energy | fan on-time × assumed power | as above |
| Ineffective pulses | pulses whose measured THI drop was under Δ | new; the novelty in one number |
| Time with RH above 90 % | hours per day | new; wet bedding |
| Prediction error | predicted THI′ against the THI reached after each pulse | new; shows ε converging |

Percentage savings in water and energy do not depend on the assumed ratings, since every controller is multiplied by the same number. Absolute litres and kWh do, and are shown with the assumption beside them.

**Assumed ratings** for the demo shed

| Item | Assumed | Basis |
|---|---|---|
| Fogger line | 110 L/h while on | 20 nozzles × 5.5 L/h, Netafim CoolNet Pro catalogue figure |
| Fogger pump | 84 W | The 12 V DC pump in proposal ref [4] |
| Fans | 2 × 0.45 kW | 36-inch fans with 0.5 hp motors (Kansas State EP76); electrical input is not stated there, so 0.45 kW is an assumption |

**Plots**

1. One dry day and one humid day: outdoor THI, shed THI for each controller, with fan and fog bars underneath.
2. Bars per metric, per controller, per climate, with the day-to-day range.
3. A psychrometric chart with an arrow for each fog pulse from before to after, coloured by THI gain. Humid arrows are short and run into the saturation line.
4. Predicted against achieved THI after each pulse, with ε and μ over time.
5. Sensitivity of the CoolHerd-versus-THI-only saving to each plant parameter.
6. The Δ trade-off: water saved against extra heat load as Δ runs from 0 to 4. If the calibrated shed makes fog rarely worth 2 THI points, this curve is the honest headline: how much water each THI point costs, and where CoolHerd chooses to sit.
7. Calibration: the twin's cooling, humidity rise and THI change against the three ranges published in ref [4].

**Tests that are real, not simulated**

| Table I row | Test | Pass |
|---|---|---|
| Control response | Breath test, REAL mode, RTT timestamps | ≤ 20 s |
| Offline operation | Hotspot off for 24 real hours, REAL mode, then on | 96 consecutive slots received by the logger; LEDs kept responding |
| Fail-safe | HS4001 unplugged, and `C;fault=sensor` | Fans ON in the same sample |
| Watchdog | `C;hang=1`, board free-running | Reset and `WDT_RESET` event |

The proposal's targets (25 % and 20 %) become hypotheses. Whatever the runs give is what is reported, including a miss.

---

## 6. Demo video, 2 minutes 45 seconds

Every simulated view carries a fixed corner label: "SIMULATED SHED · REAL CONTROLLER". Speed-ups are labelled with their factor.

| Time | Picture | Words |
|---|---|---|
| 0:00–0:15 | A fogger running in a humid shed (stock or drawn), then the title | Heat stress costs Indian dairy farmers about ₹2,661 crore a year. Sheds fog on a timer. But fog only cools if the air can take the water |
| 0:15–0:35 | The three boards on a desk, close-up as they are plugged in | This is the whole hardware: a Renesas RA6E2, a Wi-Fi module, a humidity sensor. The shed is a physics model on the laptop fed with real Indian weather. The controller is real and runs on the chip |
| 0:35–1:20 | Split screen. Left: Raichur afternoon. Right: Chennai afternoon. Both show THI in the mid-80s. Board camera inset | Same heat stress, two climates. On the left the chip predicts fog is worth [gain from the run] THI points, so it fogs: LED2 on, the curve drops. On the right it predicts under one point. It refuses: LED2 blinks, fans only. Beside it a thermostat fogs anyway; humidity climbs past 90 %, and most of the water lands on the floor. [All numbers are read from the recorded run. If the calibrated shed makes the dry-air gain small too, the left panel uses a breezy late-morning hour where fog passes, and the narration says fog passes less often than people expect.] |
| 1:20–1:45 | Hands and board, REAL mode, dashboard beside | No simulation now. I breathe on the sensor: warm, wet air. Fans on, fog refused. Now the laptop's hot, dry exhaust: fog allowed. The decision follows the real air |
| 1:45–2:05 | Hotspot switched off; LEDs keep working; hotspot on; a counter fills | Wi-Fi gone: control carries on and the day is kept in 4 kilobytes of flash. Wi-Fi back: every record arrives. Sensor unplugged: fans on within one sample |
| 2:05–2:30 | Bar charts, then the psychrometric plot | Timer, thermostat, a plain THI controller and CoolHerd on the same replayed weather: heat load, water, energy. The only difference between the last two is the physics check. [Read the real numbers.] |
| 2:30–2:45 | Phone with the Tamil alert; kit; team | Alerts in Tamil, Hindi and English. Simulated shed, real controller, ready for a real one |

The line at 2:05 is written after the runs. If the numbers disappoint, the video says so and shows the wasted-water and ineffective-pulse figures, which follow directly from the physics.

---

## 7. Risks and unknowns, ranked

| # | Risk or unknown | Fastest check | If it fails |
|---|---|---|---|
| 1 | The real deadline is earlier than assumed | Read your acceptance email today; ask the mentor; write to the contest help address on the call page | Stop at the day-3 or day-10 state in section 9 |
| 2 | Once the twin is calibrated to proposal ref [4], fog may be worth under 2 THI points even in dry air, so CoolHerd would almost never fog and the "fogs in Raichur, refuses in Chennai" contrast shrinks | PC only, no board: build the plant model, replay Raichur for 1–7 May 2022 in the calibration shed, fit k_surf and k_mass to the paper's three ranges, then count the hours where predicted gain ≥ 2 in the demo shed | The Δ trade-off curve becomes the headline (water saved per THI point given up). The story becomes "most fogging is not worth its water, and the chip can tell when it is". Consider Δ = 1 as the default and say why. Do not tune the twin to rescue the contrast |
| 3 | The template cannot be pointed at a non-AWS broker with username and password on port 1883 | Generate the template; in `configuration.xml` set the MQTT stack's port, user name and password and clear the certificate names; run Mosquitto on the hotspot | AWS IoT as in the manual, over the phone's mobile data. The offline claim then rests on the board, not the dashboard |
| 4 | Payload characters: commas or quotes corrupt publishes or received messages; long payloads truncated | Publish and receive ten payloads of 150 characters with semicolons, then with commas and quotes, and compare | Stay with the semicolon format; shorten telemetry |
| 5 | RAM: 40 KB with the Wi-Fi driver's buffers | Build the unmodified template; read `.bss`, `.data`, heap and stacks in the `.map` | Shrink the driver buffers, drop RTT in release builds |
| 6 | Loop too slow for a useful speed-up | Echo test: PC publishes, board republishes, measure 100 round trips | Shorter scenarios for the video; SIL for bulk; USB transport |
| 7 | Reconnect behaviour of the DA16600 after the access point disappears | Toggle the hotspot ten times with the reworked comms task | Full driver close and reopen on failure; as a last resort a deliberate reset with state kept in flash |
| 8 | Adding `r_flash_hp` and the IWDT (OFS0) by hand-editing `configuration.xml`, since no graphical configurator is documented | Copy the stack entries from an FSP example project's `configuration.xml`, build, run a ten-line data-flash write, read-back and blank-check | Download the project and build it in e² studio (Renesas says projects can be imported there; no current walkthrough found). Log in RAM only for the first demo |
| 9 | Inbound MQTT at 2–5 messages per second: loss or reordering | Send 500 numbered messages, count on the board | Lower speed; the twin resends on a sequence gap |
| 10 | One board: overnight HIL runs, the 24-hour offline test and firmware development compete | Write the board calendar on day 1 (section 9 has one) | HIL shrinks to one day per climate; weeks stay in SIL |
| 11 | Sandbox app shows only what the stock `gui_cfg.json` shows | Add a third parameter and look | BLE build shows T, RH and one extra value; say so |
| 12 | J-Link tools and browser debugging on Linux. RTT Viewer is documented for Linux; J-Flash Lite on desktop Linux is from memory. QuickConnect Studio V1.7.0 lists breakpoints as not working on RA6E2 boards | Install the SEGGER Linux package, flash Blinky | Use a Windows machine for flashing; debug with RTT logs |
| 13 | USB fast transport. Two routes: RTT's host-to-target channel (pylink-square has `rtt_read` and `rtt_write`; a telnet port on 19021 exists while a J-Link session is open), or the J-Link virtual COM port, which the board schematic shows wired to SCI0 on P411/P410. Those two pins also reach Arduino D1/D0 and Pmod 2, and the schematic was read from a third-party mirror | Send one line each way on either route with the sensor Pmod plugged in | Drop it; it is optional |
| 14 | Venue Wi-Fi | None needed; bring the hotspot | DEMO source, USB power |

---

## 8. Edits to the proposal

Whether an accepted proposal can be amended is for the organisers. If it cannot, use these as the "changes since the proposal" slide and in the final report.

| Where | Now | Change to |
|---|---|---|
| Abstract, last sentence | "Its benefit will be quantified against timer control in a heat chamber." | "Its benefit is quantified against timer and thermostat control by hardware-in-the-loop tests: the controller runs on the RA6E2 while the shed is simulated from recorded Indian weather." |
| Main idea, sentence 2 | "runs a closed control loop that drives two relays (fans, foggers), a traffic-light LED and a buzzer" | "runs a closed control loop whose fan and fogger commands appear on the two on-board LEDs and are sent over Wi-Fi to a simulated shed and a dashboard. No hardware beyond the kit is used." |
| Section B | "The fogger is pulsed (e.g., 1 min ON / 4 min OFF, after [4])" | "The fogger is pulsed (default 1 min ON / 4 min OFF)". Ref [4] gives timer intervals of 2, 4 and 6 minutes, not this cycle |
| Section B | "obtains RH′ from the psychrometric equation" and "the effectiveness ε is re-estimated from the measured response to each pulse" | Add: "together with a moisture factor μ, because field data [4] show humidity rising more than ideal evaporative cooling predicts" |
| Abstract, sentence 2 | "an Indian field trial measured 2.6–9.2 °C of cooling with a 13–47% rise in relative humidity [4]" | Add the paper's own third figure: "and a THI reduction of only 0.3–1.5 units". It is the strongest evidence for the idea and it is already in the cited paper |
| Fig. 1, right column | Relay 1, Relay 2, traffic-light LED + buzzer | "Fan command → LED1 + shed simulator", "Fogger command → LED2 + shed simulator". Remove the traffic-light and buzzer block |
| Fig. 1, dashed blocks | ZMOD4410 VOC; fan/pump current, 12-bit ADC | Remove both, or mark "future" |
| Fig. 1, radio block | "DA16600 Wi-Fi + BLE Pmod" | "DA16600 Pmod: Wi-Fi, MQTT" and a second note "DA14531 Pmod: BLE build" |
| Fig. 1, scheduler block | "optional: TrustZone + TRNG signed log records" | Remove |
| Section E | "Readings are kept in an on-chip flash ring buffer (≥ 7 days)" | "Fifteen-minute summaries are kept in a ring in the 4 KB data flash (about 9 days)" |
| Section E | "the MCU sleeps between samples, enabling battery/solar backup during power cuts" | "the MCU sleeps between samples; the sleep fraction is reported" |
| Section E | "The DA16600 Pmod provides Wi-Fi (cloud dashboard, alerts in Tamil, Hindi and English) and BLE (phone status without internet)." | "The DA16600 Pmod provides Wi-Fi (dashboard, alerts in Tamil, Hindi and English). Phone status without internet uses the kit's DA14531 Bluetooth Pmod in a second build, since both radios share Pmod 1." |
| Section F, first sentence | "A heat chamber (insulated box, heat lamp, humidifier, 12 V fan, ultrasonic mister) is run through repeatable hot-humid cycles under a fixed timer, a simple thermostat and CoolHerd (Table I); if permitted, a 48-hour log will be taken at a local dairy farm." | "A shed model (air and moisture balance with animal heat, ventilation and droplet evaporation) replays recorded hourly weather for one hot-dry and one hot-humid Indian region. A fixed timer, a thermostat, a THI-threshold controller and CoolHerd each run on the RA6E2 against the same replay (Table I). The real sensor is tested live for response, offline operation and fail-safe. All shed results are simulated and are labelled so." |
| Section F, schedule | "Weeks 1–4 (9 Nov–3 Dec): …" | The dates in section 9 |
| Section F, cost | "Extra hardware ≈ ₹800 (relays, fan, mister, LEDs, buzzer)." | "Extra hardware: none (₹0)." |
| Value add, bullet 3 | "RA6E2 FPU, low-power modes, IWDT and 12-bit ADC; DA16600 Wi-Fi and BLE" | "RA6E2 FPU, data flash, sleep mode and IWDT; DA16600 Wi-Fi; DA14531 BLE" |
| Value add, bullet 4 | "Measured, not claimed" | "Tested, not claimed: a timer vs. thermostat vs. CoolHerd comparison in hardware-in-the-loop simulation, with every simulated figure labelled" |

**Table I, replacement**

| Metric | Measurement | Target |
|---|---|---|
| Heat load (THI-hours above 72) and time above THI 72 | HIL log, simulated shed, four controllers, same weather | ≥ 25 % lower than timer (hypothesis) |
| Fogger water / fan energy | Command on-time × assumed rating | ≥ 20 % lower than timer (hypothesis) |
| Fog pulses with under 2 THI points of benefit | HIL log | Fewer than the THI-threshold controller |
| Control response | Real sensor, breath test, command timestamp | ≤ 20 s |
| Offline operation | Wi-Fi off for 24 h, real sensor | Full local control, no lost 15-minute records |
| Fail-safe | Sensor unplugged | Fans ON within one sample period |

---

## 9. Plan from today

Today is Friday 4 December 2026. The conference is 2–6 January 2027.

| When | Work | State at the end |
|---|---|---|
| **Fri 4 – Sun 6 Dec** | Confirm the deadline. Board: flash Blinky, then the unmodified AWS template; read the `.map`; run checks 3, 4, 5, 6 and 12 from section 7. PC, in parallel and needing no board: fetch the weather weeks, write the plant model, calibrate it against ref [4] (risk 2), write `psychro.c` with tests | **Day-3 demo:** real sensor, THI and wet-bulb computed on the chip and published, LED1 on once THI passes 73. Honest, small, submittable. **Day-3 decision:** whether Δ = 2 survives calibration |
| **Mon 7 – Sun 13 Dec** | `core/` complete with unit tests, including the three baseline controllers. SIL runner, so the comparison can start on the PC. Comms state machine. SIM source and lock-step. Static dashboard. LEDs and switch. First overnight HIL run at the weekend | **Day-10 demo:** closed loop over Wi-Fi with the dry and humid scenarios, breath test, first SIL comparison, first video cut |
| **Mon 14 – Fri 18 Dec** | Mon–Tue: data flash log and sync, fail-safe, IWDT. Mon night and Tue night: HIL headline runs (8 simulated days). Wed evening to Thu evening: 24-hour offline test, board untouched. Meanwhile on the PC: SIL weeks, sweeps, Δ curve, plots. Fri: final video, freeze | Everything in sections 3–6 except stretch items |
| **Sat 19 – Mon 21 Dec** | Implementation report. Buffer for whatever slipped. Submit on Sunday, not on Monday night | **Submission** (if 21 December is confirmed) |
| **Tue 22 – Sun 27 Dec** | BLE build with the DA14531. Tamil and Hindi strings checked by a native reader. Stretch: DEMO source, USB transport | Both builds |
| **Mon 28 Dec – Fri 1 Jan** | Booth rehearsal on the hotspot and with no network. Spare `.srec` files on a USB stick. Poster with the "what is real, what is simulated" panel | Ready for 2–6 January |

If people are short, cut in this order: USB transport, DEMO source, BLE build, forecast ablation, IWDT demo. Never cut the THI-only comparison or the simulated labels.

---

## 10. Left to the builder

- Language and libraries for the dashboard and plots; whether the twin calls the C core through a native build or a small command-line program.
- Stack sizes, queue lengths and back-off intervals, once the `.map` numbers are known.
- Exact blink timings and switch debounce.
- The on-chip DEMO scenario tables.
- Wording of the Tamil and Hindi alerts.

---

## 11. Why this design wins

CoolHerd's claim is that a ₹-scale controller can know something a timer cannot: whether the air will accept water. This design lets a judge watch that claim hold in three independent ways with nothing but the kit. First, the real RA6E2 controls a physics model of a shed that was deliberately not built from the controller's own equation, calibrated against the published Raichur field trial the proposal cites and fed with recorded weather from that same site and season, so the chip's decision to fog or to refuse is visible live, with the reason on screen and on an LED. Second, the real humidity sensor shows the same decision flip between a breath and a blast of dry air, with no simulation involved. Third, a comparison against a timer, a thermostat and an otherwise identical controller without the physics gate isolates exactly what the idea is worth, in water that never reached the floor. Every RA6E2 feature the proposal promised is exercised on the chip, the network can be unplugged mid-demo, and every simulated number is labelled as simulated, which is what makes the real ones believable.
