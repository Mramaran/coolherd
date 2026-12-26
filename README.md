# COOLHERD

**Humidity-Aware, Predictive Heat-Stress Control for Dairy Sheds**  
*VLSID 2027 Design Contest — Stage 2, Platform 2: Renesas RA6E2*

What's more, bare-metal embedded firmware and digital-twin validation platform built on the **Renesas QuickConnect Beginner Kit V2.0 (BGK-RA6E2 / R7FA6E2BB3CFM)**, employing the **HS4001** temperature/humidity sensor and **DA16600** Wi-Fi module (MQTT) with a local browser dashboard, to a significant degree.

![Platform: Renesas BGK-RA6E2](https://img.shields.io/badge/MCU-Renesas_RA6E2_(R7FA6E2BB3CFM)-blue)
![FSP: 6.6.0](https://img.shields.io/badge/FSP-6.6.0-green)
![RTOS: Bare Metal](https://img.shields.io/badge/Firmware-Bare_Metal_Superloop-lightgrey)
![Calibration: Not Accepted](https://img.shields.io/badge/Twin_Calibration-NOT_ACCEPTED-orange)

> **Status & Scope Disclaimer:** What's more, on-board firmware, HS4001 sensing, DA16600 Wi-Fi/MQTT communication, data-flash logging, IWDT recovery, and hardware-in-the-loop (HIL) controller lock-step with the PC twin are **verified on the BGK-RA6E2 board**, in actual application. In fact, all water, heat-load, and energy figures are **software-in-the-loop (SIL) simulation outputs**, under a shed twin whose calibration is **NOT ACCEPTED** (`1/7` days inside all three published ranges), on the whole. Physical dairy-shed fans and foggers are **not** connected in this store (outputs drive LED1/LED2 and MQTT telemetry), and do **not** represent real-world farm savings.

---

## Project Demonstration

[![Watch COOLHERD Project Demonstration](docs/results/dashboard/demo-thumb.jpg)](https://drive.google.com/file/d/1bSJiCiWJt193AEFg4XGWcQAAtA1oC7E9/view?usp=sharing)

**[Watch Project Demonstration (Google Drive)](https://drive.google.com/file/d/1bSJiCiWJt193AEFg4XGWcQAAtA1oC7E9/view?usp=sharing)** · **[Read Final Project Report (Google Docs)](https://docs.google.com/document/d/19noFY5ragoB3LsR0-2ulxkqWaH02vXX6/edit?usp=drivesdk&ouid=115653626761769912026&rtpof=true&sd=true)**

---

## Table of Contents

1. [Overview & Problem](#1-overview--problem)
2. [System Architecture](#2-system-architecture)
3. [Control & Psychrometric Algorithms](#3-control--psychrometric-algorithms)
4. [Implementation Status & Known Limits](#4-implementation-status--known-limits)
5. [Hardware & Software Requirements](#5-hardware--software-requirements)
6. [Getting Started (PC Simulation & MQTT Loop)](#6-getting-started-pc-simulation--mqtt-loop)
7. [Firmware Build, Flash & Board Setup (BGK-RA6E2)](#7-firmware-build-flash--board-setup-bgk-ra6e2)
8. [Results & Performance Evaluation](#8-results--performance-evaluation)
9. [Repository Structure](#9-repository-structure)
10. [Team, Acknowledgements & References](#10-team-acknowledgements--references)

---

## 1. Overview & Problem

Dairy cattle experience heat stress as the **Temperature-Humidity Index (THI)** rises above 72. In turn, standard shed cooling wastes water or crashes to cool basically:
- Fixed timers: spray regardless of temperature or humidity.
- Thermostats: and **THI-only triggers** are keeping fogging even when indoor air is currently near saturation (low wet-bulb depression), raising humidity with little evaporative cooling, in many respects.

**COOLHERD** resolves this with a single **portable C11 control core** (`core/`) that's computing THI, Stull (2011) wet-bulb temperature, a 30-minute THI forecast, and online-learned evaporative efficiency ($\varepsilon, \mu$) to gate fogging pulses only when anticipated cooling justifies water use, falling back to fan-only ventilation if the sensor drops out, in real-world scenarios.

The exact same C11 source compiles for:
- Target MCU (`fw/`): Bare-metal FSP 6.6.0 superloop (100 ms tick, no RTOS) on the **BGK-RA6E2** (`ra6e2-0.3w`).
- PC Libraries (`build/libcoolherd.so`, `build/libchfw.so`): You'd think, performed via Python `ctypes` for SIL comparisons, twin calibration, and `pytest`.
- HIL Loop (`host/link/twin.py`): Shed air was, by design, copied to the physical RA6E2 over MQTT by streams so the MCU is deciding in lock-step with the PC twin, broadly speaking.
- Web Dashboard (`dashboard/`): Static HTML/CSS/JS frontend over MQTT-over-WebSockets (English, plus draft Tamil and Hindi localizations).

---

## 2. System Architecture

```mermaid
flowchart LR
    subgraph Hardware["BGK-RA6E2 Board (R7FA6E2BB3CFM)"]
        direction TB
        HS4001["HS4001 Sensor<br/>(T, %RH)"] -->|"I2C (SCI0, P100/P101)<br/>0x54, 7-bit"| PORT["fw/port/<br/>FSP 6.6.0 Drivers"]
        S1["S1 Button (P304)<br/>2 s hold: REAL ↔ SIM"] --> PORT
        PORT <--> CORE["core/<br/>Portable C11 Controller<br/>(THI, Tw, Forecast, ε/μ)"]
        CORE <--> FLASH["Internal Data Flash (4 KB)<br/>Blocks 0–1: State Block<br/>Blocks 2–63: Log Ring"]
        CORE --> LEDS["LED1 (P104): Fan / Alert<br/>LED2 (P112): Fog / Refused"]
        PORT <--> AT["fw/app/at.c<br/>Custom AT & Outbound Queue"]
        AT <-->|"UART (SCI9, P109/P110)<br/>115200 8N1"| DA16600["DA16600 Wi-Fi Pmod<br/>(MQTT 3.1.1)"]
        IWDT["IWDT (OFS0: 0xFFFFFF5D)<br/>~34.95 s timeout"] -.-> PORT
    end

    subgraph PC["Local Host PC (2.4 GHz Hotspot)"]
        direction TB
        BROKER["Mosquitto Broker<br/>host/link/broker.py<br/>TCP 1883 / WS 9001"]
        TWIN["Shed Twin / HIL Driver<br/>host/link/twin.py"]
        LOGGER["Log Collector & Verifier<br/>host/link/logger.py"]
        EMU["Optional PC Emulator<br/>host/link/emu.py<br/>(replaces board)"]
        DASH["Web Dashboard<br/>dashboard/<br/>HTTP 8000"]
    end

    DA16600 <-->|"Wi-Fi MQTT<br/>&lt;user&gt;/ch/in,tel,evt,log,stat,lwt"| BROKER
    TWIN <-->|"MQTT 1883"| BROKER
    LOGGER <-->|"MQTT 1883"| BROKER
    EMU -.->|"Optional MQTT 1883"| BROKER
    BROKER <-->|"WebSocket 9001"| DASH
```

---

## 3. Control & Psychrometric Algorithms

```mermaid
flowchart TD
    S["10 s Sample (T, %RH)"] --> V{"Valid sensor?<br/>-10..60 °C, 0..100 %RH"}
    V -- "No (fault)" --> FS["Fail-safe:<br/>Fan = ON, Fog = OFF<br/>Cancel pulse, emit FAULT"]
    V -- "Yes" --> PSY["Compute THI, Tw,<br/>30-min Forecast &amp. Predicted Gain"]
    PSY --> Z["Zone Hysteresis Update<br/>(thr: 72 / 78 / 84, hyst: ±1.0)<br/>Pre-cool if forecast > current THI"]
    Z --> ZC{"Zone?"}
    ZC -- "Zone 0 (THI < 72)" --> OFF["Fan = OFF, Fog = OFF"]
    ZC -- "Zone 1 (72 ≤ THI < 78)" --> FAN["Fan = ON, Fog = OFF"]
    ZC -- "Zone 2 or 3 (THI ≥ 78)" --> ACT{"Pulse already active?"}
    ACT -- "Yes" --> CYC["Continue 6 ON / 24 OFF cycle;<br/>learn ε, μ at k = 12"]
    ACT -- "No" --> G{"gain ≥ gate?<br/>(default Δ = 1.0 in Z2 & Z3;<br/>pre-registered: 2.0 Z2 / 1.0 Z3)"}
    G -- "Yes" --> START["Start fog pulse (60 s ON)"]
    G -- "No" --> P{"Blocked ≥ 360 samples<br/>&amp. T - Tw ≥ 3.0 °C?"}
    P -- "Yes (learning ON)" --> PROBE["Start probe pulse<br/>to re-measure ε, μ"]
    P -- "No" --> BLK["Fog = OFF (BLOCKED)<br/>Fan stays ON"]
```

<details>
<summary><strong>Equations &amp. Adaptation Details</strong> (applied in <code>core/psychro.c</code>, <code>core/fogctl.c</code>, <code>core/forecast.c</code>, <code>core/welfare.c</code>)</summary>

* Saturation vapour pressure (Magnus-Tetens, kPa)
  $$e_s(T) = 0.61094 \cdot \exp\left(\frac{17.625\,T}{T + 243.04}\right)$$
* Temperature-Humidity Index (THI)
  $$\mathrm{THI} = (1.8\,T + 32) - (0.55 - 0.0055\,\mathrm{RH})(1.8\,T - 26)$$
* Wet-bulb temperature ($T_w$, Stull 2011, $\mathrm{RH}$ clamped to 5–99%)
  $$T_w = T\arctan\!\left(0.151977\sqrt{\mathrm{RH}+8.313659}\right) + \arctan(T+\mathrm{RH}) - \arctan(\mathrm{RH}-1.676331) + 0.00391838\,\mathrm{RH}^{3/2}\arctan(0.023101\,\mathrm{RH}) - 4.686035$$
* Predicted post-fogging state (`psy_predict`)
  * Wet-bulb depression: $d = \max(0, T - T_w)$
  * Temperature drop: $\Delta T = \varepsilon \cdot d$, so $T_2 = T - \Delta T$
  * Vapour pressure rise: $e_2 = e + \mu \cdot \gamma \cdot \Delta T$ ($\gamma = \text{PSY\_GAMMA}$)
  * Finding humidity: $\mathrm{RH}_2 = \min(100,\; 100 \cdot e_2 / e_s(T_2))$
  * Projected THI gain: $\text{gain} = \mathrm{THI}(T, \mathrm{RH}) - \mathrm{THI}(T_2, \mathrm{RH}_2)$
* Online adaptation (`core/fogctl.c`): Starts at $\varepsilon_0 = 0.50$, $\mu_0 = 1.00$ (clamped to $\varepsilon \in [0.05, 0.95]$, $\mu \in [1.0, 4.0]$). Each pulse is running `6` samples ON (60 s) and `24` samples OFF (240 s), searching `12` samples for the trough with linear drift compensation over `6` pre-pulse samples (learning rate `0.25` when $T_0 - T_{w0} \ge 2.0\ ^\circ\text{C}$ and drift-corrected fall $\ge 0.5\ ^\circ\text{C}$), in actual application. A single **probe pulse** fires, after `360` blocked samples (1 h) with $T - T_w \ge 3.0\ ^\circ\text{C}$, to a significant degree.
* 30-minute forecast (`core/forecast.c`): Rolling window of up to `30` one-minute THI means plus a 24-hour EMA profile ($\alpha = 0.3$), broadly speaking. Blends `0.5 ×` linear slope and `0.5 ×` diurnal profile delta once 2+ full days are, in practice, available, in actual application.
* Welfare metrics (`core/welfare.c`): Tracks daily THI-hours above `72`, overnight recovery (20:00-06:00 minimum, within 5 THI points of day mean), and raises a 3-day-ahead yield advisory event after severe days, to a significant degree.

</details>

---

## 4. Implementation Status & Known Limits

### Verified on Hardware (`BGK-RA6E2`, `ra6e2-0.3w`)

| Feature | Result | Notes |
|---|---|---|
| Bare-metal FSP 6.6.0 superloop (100 ms AGT0 tick) | **PASS** (F1) | 6002 ticks in 600.449 s (0.04% error) |
| HS4001 sensor via `rm_hs400x` / `r_sci_i2c` (SCI0) | **PASS** (H1) | Within 0.11 °C / 0.31 % RH of bit-banged reference; 10 µs max loop pass |
| DA16600 Wi-Fi & MQTT (`fw/app/at.c`) | **PASS** (M2–M8, N1) | SCI9 UART, 115200 8N1. Publishes paced on `+NWMQMSGSND:1` |
| Automatic AP / broker reconnect after outage | **PASS** (Task 11) | Reconnected 55 s after >5 min AP outage untouched |
| HIL lock-step identical to SIL (all 4 controllers) | **PASS** (N2) | 721/721 rows identical on `ra6e2-0.3` and `ra6e2-0.3w` |
| Data-flash log ring (blocks 2–63, 62×14 records) | **PASS** (F2, F3) | 196 slots, 0 missing, 0 UART errors, max flash call 139 µs |
| Power-cut persistence of log ring & state block | **PASS** (S1, Task 12) | 15/15 blocks byte-identical; `boot_count` & `ack` retained |
| Independent Watchdog (IWDT, `OFS0 = 0xFFFFFF5D`) | **PASS** (W1, W2) | Hang recovered in 36.7–37.5 s; 902 s soak with zero false resets |
| On-board LEDs (`P104`/`P112`) & S1 button (`P304`) | **PASS** (U1) | 2 s hold toggles `REAL ↔ SIM`. LEDs show fan/fog/alert/source |

### Verified on PC (SIL, Emulator & Dashboard)

* Control core & baselines (`core/`): `psychro.c`, `fogctl.c`, `forecast.c`, `zone.c`, `ctl.c`, `welfare.c`, `logrec.c`, `proto.c` covered by `pytest` and `node --test`.
* Digital twin & MQTT loop (`host/twin/`, `host/sil/`, `host/link/`): Local Mosquitto broker, C-backed board emulator (`emu-0.2`), lock-step twin, CSV logger, and 10-city season scripts, broadly speaking.
* Dashboard (`dashboard/`): Static WebSocket MQTT UI confirmed with `emu-0.2` (not yet inspected on screen with the live RA6E2 board. Tamil/Hindi strings are marked as draft translations), in real-world scenarios.

### Known Limits & Future Work

* No physical actuators: Relay/SSR drivers for shed fans and fogger pumps aren't wired (outputs use LED1/LED2).
* No TLS: MQTT is running in plaintext on port `1883` (`AT+NWMQTLS=0`) for local hotspot use.
* Twin calibration `NOT ACCEPTED`: Only 1 of 7 Raichur days fell inside all three published ranges ([calibration.md](docs/results/calibration.md)).
* Volatile learned state: Diurnal profiles, THI-hours, and commanded threshold is overriding reset on reboot (only `boot_count`, `wdt_count`, and `ack` persist), in many respects.
* Hardware/driver caveats: Any J-Link session halts IWDT until the next USB power-cycle. DA16600 joined 2.4 GHz channel 11 but not channel 13; `P005` hardware reset didn't trigger boot text (employs `ATZ`); `RM_HS400X_Open` can poll up to 1000 × 1 ms on a stuck I2C bus (NACK returns fast); `uart.c` `s_tx_busy` has no timeout; `retain` on DA16600 was unconfirmed so `stat` re-sends every 3 s. Board reset button didn't reset MCU (power-cycle USB), in many respects.
* Planned: DA14531 BLE commissioning (Plan 4), isolated relay/SSR actuation, MQTT over TLS, flash persistence for learned profiles, CI workflow, and real dairy-shed field validation, to a significant degree.

---

## 5. Hardware & Software Requirements

### Hardware (for Board Operation)

| Component | Part / Interface | Role |
|---|---|---|
| MCU Board | Renesas `BGK-RA6E2` (`R7FA6E2BB3CFM`) | 256 KB code flash, 40 KB RAM, 4 KB data flash, on-board J-Link OB |
| Temp/RH Sensor | Renesas `HS4001` Pmod (`0x54`, 7-bit) | SCI0 simple I2C (`P100` SCL, `P101` SDA, open-drain, 100 kHz) |
| Wi-Fi Module | Renesas `DA16600` Pmod (SDK `3.2.8.1`) | SCI9 UART (`P109` TXD9, `P110` RXD9, 115200 8N1) |
| Board I/O | `LED1` (`P104`), `LED2` (`P112`), `S1` (`P304`) | Fan/fog/alert status & 2 s `REAL ↔ SIM` toggle |
| Wi-Fi AP | 2.4 GHz hotspot, **channel 1–11** | Connects DA16600 and host PC |

### Software

* PC: Ubuntu Linux (tested), `cc` (C11), `make`, Python 3 (`.venv` with `pytest`, `matplotlib`, `paho-mqtt>=2.1,<3`), Node.js (built-in test runner), Mosquitto (`2.0.22` gathered), broadly speaking.
* Firmware: `arm-none-eabi-gcc` (`14.2.1` or e² studio's `15.3.1`), SEGGER `JLinkExe`, and optionally Renesas e² studio `2026-10.1` + FSP `6.6.0` (only needed if regenerating `fw/e2/`), in actual application.

---

## 6. Getting Started (PC Simulation & MQTT Loop)

Everything in this section is running on a single PC with no board needed, on the whole.

### 6.1 Clone, install dependencies & run tests

```bash
git clone https://github.com/Mramaran/coolherd.git
cd coolherd
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
make test
```

`make test` builds `build/libcoolherd.so` and `build/libchfw.so`, then runs `.venv/bin/pytest -q` and `node --test dashboard/test/*.test.mjs`.

### 6.2 Configure MQTT credentials & Mosquitto (Ubuntu)

Create a local credentials file outside the store:

```bash
mkdir -p ~/.config/coolherd
cat << 'EOF' > ~/.config/coolherd/mqtt.env
COOLHERD_MQTT_USER=coolherd
COOLHERD_MQTT_PASS='choose-a-strong-password'
EOF
chmod 600 ~/.config/coolherd/mqtt.env
```

Stop the framework Mosquitto service (so `make broker` can bind `1883`/`9001`) and add the one-time AppArmor rules for `build/`:

```bash
sudo systemctl stop mosquitto
echo "owner $(pwd)/build/** r," | sudo tee -a /etc/apparmor.d/local/mosquitto
echo 'signal (receive) set=(term, int, kill),' | sudo tee -a /etc/apparmor.d/local/mosquitto
sudo apparmor_parser -r /etc/apparmor.d/mosquitto
```

### 6.3 Run the Live Demo Stack

Open separate terminals, each loading `~/.config/coolherd/mqtt.env`:

```bash
# Terminal 1: Mosquitto broker (TCP 1883, WebSocket 9001)
env $(cat ~/.config/coolherd/mqtt.env) make broker

# Terminal 2: C-node board emulator (omit when using the real RA6E2)
env $(cat ~/.config/coolherd/mqtt.env) make emu

# Terminal 3: Web dashboard at http://localhost:8000
make dashboard

# Terminal 4: Paced digital twin (20x real time on Chennai week)
env $(cat ~/.config/coolherd/mqtt.env) .venv/bin/python -m host.link.twin \
  --weather data/weather/chennai_2022-05-01.csv --shed demo --ctl coolherd \
  --days 0.25 --seed 1 --speed 20 --out results/demo.csv

# Terminal 5: Logger (stores & acknowledges flash log blocks)
env $(cat ~/.config/coolherd/mqtt.env) .venv/bin/python -m host.link.logger \
  --out results/log/coolherd
```

Open `http://localhost:8000/` (append `?controls=1` for demo control buttons) and connect with your host, port `9001`, username, and password, in many respects.

### 6.4 Regenerate SIL Reports

```bash
.venv/bin/python -m host.sil.compare
.venv/bin/python -m host.sil.delta_choice
.venv/bin/python -m host.sil.season run
.venv/bin/python -m host.sil.season_delta1
```

---

## 7. Firmware Build, Flash & Board Setup (BGK-RA6E2)

### 7.1 Build & Flash

1. Arrange your PC's hotspot IPv4 tackle and MQTT username in `fw/local.mk` (git-ignored. Never put passwords here):
   ```bash
   cp fw/local.mk.example fw/local.mk
   # Set CH_MQTT_BROKER := <your-pc-ipv4> and CH_MQTT_USER := coolherd
   ```
2. Build the firmware:
   ```bash
   make fw          # ra6e2-0.3  (no IWDT, OFS0 overridden to 0xFFFFFFFF)
   make fw WDT=1    # ra6e2-0.3w (IWDT enabled, OFS0 = 0xFFFFFF5D)
   ```
   **Footprint (`ra6e2-0.3w`):** **42,800 B** (41.8 KB, 16.3%) code flash · **9,828 B** (9.6 KB, 24.0%) RAM, system memory.
3. Flash interactively employing `tools/fw/flash.sh` (prompts for `yes` on `/dev/tty` and verifies read-back):
   ```bash
   tools/fw/flash.sh build/fw/coolherd-code.srec
   tools/fw/flash.sh build/fw/coolherd-ofs0.srec --allow-ofs0   # only for WDT=1
   ```
   > **Important:** Any J-Link session stops the IWDT until the next **USB power-cycle**. In turn, always unplug and re-plug USB after flashing or running probes, in real-world scenarios. Indeed, to disable IWDT safely, flash `ofs0-ffffffff.srec --allow-ofs0` first, then flash a `WDT=0` build.

### 7.2 One-Time DA16600 Wi-Fi & MQTT Provisioning

Use a **2.4 GHz hotspot on channel 1–11** and rule credentials once via the SRAM AT console (`tools/board_tests/da16600/run.sh` + `at_console.py`):
- `AT+WFMODE=0`, `AT+WFJAP=<ssid>,3,1,<passphrase>`, `AT+NWDHC=1`, `AT+NWMQLI=<user>,<password>`.
- On every boot, the non-secret MQTT settings and subscribes are, more accurately, arranged to `<u>/ch/in` by `fw/app/at.c`, publishing to `/tel`, `/evt`, `/log`, `/stat` (every 3 s), and `/lwt`, in many respects.

### 7.3 Verify HIL vs SIL Lock-Step

With the RA6E2 connected to `make broker`, run the twin (`--speed 0`) and compare with `tools/fw/compare_hil.py`:

```bash
env $(cat ~/.config/coolherd/mqtt.env) .venv/bin/python -m host.link.twin \
  --weather host/tests/fixtures/wx_small.csv --shed demo --ctl coolherd \
  --days 0.0834 --seed 1 --speed 0 --out results/hil_n2.csv
```

<details>
<summary><strong>FSP 6.6.0 Configuration Summary</strong> (for regenerating <code>fw/e2/</code> in e² studio, not needed for <code>are making fw</code>)</summary>

* Project: Flat (non-TrustZone), No RTOS, Bare Metal - Minimal, `BGK-RA6E2`, `R7FA6E2BB3CFM`, FSP `6.6.0`, `HOCO 20 MHz`, Main stack `0x1000`, Heap `0`, `OFS0 = 0xFFFFFF5D`, in real-world scenarios.
* Stacks: `r_sci_uart` (`g_uart_wifi`, ch 9, 115200 8N1), `rm_hs400x` (`g_hs400x_sensor0`, 14-bit No-Hold) + `rm_comms_i2c` (`0x54`) + `r_sci_i2c` (ch 0, 100 kHz), `r_flash_hp` (`g_flash`, background op disabled), `r_agt` (`g_tick_timer`, ch 0, 100 ms), `r_iwdt` (`g_iwdt`), on the whole.
* Look [`fw/e2/README.md`](fw/e2/README.md) and [`fw/README.md`](fw/README.md) for the complete pinout and build reference details.

</details>

---

## 8. Results & Performance Evaluation

> **Reminder:** The shed digital twin is **NOT ACCEPTED** against published trial ranges. In turn, water, heat-load, and energy metrics below are **SIL simulation outputs** driven by Open-Meteo ERA5/ERA5-Land reanalysis weather, to a significant degree.

### 8.1 Shed Twin Calibration — `NOT ACCEPTED`

From [`docs/results/calibration.md`](docs/results/calibration.md) (Raichur, 1-7 May 2022, 12:00-16:00 IST means, 180-row grid. Chosen: `k_surf = 0.004`, `k_mass = 1`, spray `144 L/h`, duty `0.5`):
- Cooling ($T_{\text{out}} - T_{\text{in}}$): `3.60–5.78 °C` (7/7 days inside `2.6–9.2 °C`).
- RH rise ($\mathrm{RH}_{\text{in}} - \mathrm{RH}_{\text{out}}$): `13.61–28.04` pts (7/7 days inside `13–47`).
- THI drop ($\mathrm{THI}_{\text{out}} - \mathrm{THI}_{\text{in}}$): `1.39–2.18` (**1/7** days inside `0.3–1.5`; 6/7 above range) → **NOT ACCEPTED** per spec section 3.2, to a significant degree.

### 8.2 Pre-Registered 10-City Season & 7-Day Hot-Week SIL Results (`Δ = 2.0` Z2 / `1.0` Z3)

From [`docs/results/season.md`](docs/results/season.md) (122 days, 1 Mar, 30 Jun 2022, 10 cities):
- Modelled season water: `50,895 L` (CoolHerd) vs `161,040 L` (`timer`), **68.4%** overall reduction (lower in all 10 cities: 36-86% vs `timer`, 69-94% vs `thermostat`, 82-92% vs `thi_only`), with **9/10** cities within the 2% adjusted heat-load limit (Bikaner +2.5%), in many respects.

From [`docs/results/comparison.md`](docs/results/comparison.md) (7-day May weeks, 110 L/h fogger, 0.9 kW fans):

| Week | Controller | Heat Load (THI·h/d) | Water (L/d) | vs Timer | vs THI-only | Fan (kWh/d) | Pulses/d |
|---|---|---|---|---|---|---|---|
| `raichur_may` | `timer` | 199.91 | 132.00 | — | — | 9.00 | 72.00 |
| `raichur_may` | `thi_only` | 194.19 | 336.63 | +155.0% | — | 21.60 | 184.00 |
| `raichur_may` | `coolherd` | 197.89 | **42.08** | **−68.1%** | **−87.5%** | 21.60 | 24.71 |
| `chennai_may` | `timer` | 281.21 | 132.00 | — | — | 9.00 | 72.00 |
| `chennai_may` | `thi_only` | 277.40 | 528.00 | +300.0% | — | 21.60 | 288.00 |
| `chennai_may` | `coolherd` | 278.40 | **34.57** | **−73.8%** | **−93.5%** | 21.60 | 18.86 |

*Post-hoc firmware default (`Δ = 1.0` in both Zones 2 & 3, [`docs/results/season_delta1.md`](docs/results/season_delta1.md)):* Raises Raichur May water to `271.12 L/d` (+105.4% vs timer), keeps Chennai May at `37.71 L/d` (−71.4% vs timer), and passes the season water-saving rule in **4/10** cities (`166,444 L` total), in real-world scenarios.

### 8.3 Hardware Bring-Up & HIL Timing (`BGK-RA6E2`)

From [`docs/results/2026-12-plan3-bringup.md`](docs/results/2026-12-plan3-bringup.md) (regression: **781 Python tests passed, 1 skipped**. Dashboard **8/8 passed**):

| Run | Firmware | Samples | Resends | RTT median / p95 / max | Lock-step vs SIL |
|---|---|---|---|---|---|
| N2 `coolherd` | `ra6e2-p3b` | 721 | 3 | 307.5 / 413.3 / 3921.3 ms | 0 differing rows |
| F3 (2.09 d, persisted) | `ra6e2-p5` | 18,058 | 170 | 253.2 / 587.6 / 6488.4 ms | 196 slots, 0 missing |
| N2 regression | `ra6e2-0.3` | 721 | 23 | 205.7 / 757.9 / 7990.9 ms | 0 differing rows |
| N2 regression | `ra6e2-0.3w` | 721 | 21 | 202.0 / 417.8 / 5535.7 ms | 0 differing rows |

### 8.4 Generated Figures & Dashboard Screenshots

| Artifact | Preview |
|---|---|
| Calibration ranges | ![Calibration](docs/results/fig_calibration.png) |
| Controller bar comparison | ![Bars](docs/results/fig_bars.png) |
| Dashboard (Zone 3 fogging, emulator) | ![Dashboard Zone 3](docs/results/dashboard/chennai-zone3-fog-960.jpg) |
| Dashboard (sensor fault view, emulator) | ![Dashboard Fault](docs/results/dashboard/fix-sensor-fault-960.jpg) |

---

## 9. Repository Structure

```text
coolherd/
├── core/                  # Portable C11 control core (psychro, fogctl, forecast, zone, ctl, welfare, ring, proto, node)
├── fw/                    # RA6E2 firmware: portable app/ (AT, outq, leds, button, stateblk), FSP port/, e2/, Makefile
├── host/                  # Python ctypes FFI, digital twin (twin/), SIL studies (sil/), MQTT loop (link/), pytest suite
├── dashboard/             # Static HTML/CSS/JS MQTT-over-WebSocket dashboard + node --test suite
├── data/weather/          # 2022 Open-Meteo ERA5/ERA5-Land CSVs (4 weekly + 10 season files)
├── tools/                 # flash.sh, backup.sh, OFS0/SREC/HIL tools (fw/), SWD checks (board_check/), SRAM tests (board_tests/)
├── docs/                  # Design specs, plans, and recorded results (docs/results/)
├── Makefile               # Targets: lib, fwlib, fw, test, broker, emu, dashboard
├── pytest.ini
└── requirements.txt
```

---

## 10. Team, Acknowledgements & References

* Contest: VLSID 2027 Design Contest, Stage 2, Platform 2 - Renesas RA6E2
* Team: [Thirumaran S L](https://github.com/Mramaran) · [Nirmal Raj S](https://github.com/SNRNirmal) · [Sujith B V](https://github.com/sujithbv06-bit) · [Vettrivel](https://github.com/Vettrivel-7)
* Hardware & SDK: Renesas Electronics (`BGK-RA6E2`, `HS4001`, `DA16600`, FSP `6.6.0`, e² studio)
* Weather Data: Open-Meteo Historical Weather API (ERA5 / ERA5-Land, CC BY 4.0)
* Wet-Bulb Formula: Stull, R. (2011), *Wet-Bulb Temperature from Relative Humidity and Air Temperature*, JAMC 50(11), 2267-2269
* Detailed Docs: [fw/README.md](fw/README.md) · [fw/e2/README.md](fw/e2/README.md) · [host/link/README.md](host/link/README.md) · [docs/results/2026-12-plan3-bringup.md](docs/results/2026-12-plan3-bringup.md) · [docs/results/calibration.md](docs/results/calibration.md) · [docs/results/season.md](docs/results/season.md)
