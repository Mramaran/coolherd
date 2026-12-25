# COOLHERD

**Humidity-Aware, Predictive Heat-Stress Control for Dairy Sheds**  
*VLSID 2027 Design Contest — Stage 2, Platform 2: Renesas RA6E2*

Bare-metal embedded firmware and digital-twin validation platform built on the **Renesas QuickConnect Beginner Kit V2.0 (BGK-RA6E2 / R7FA6E2BB3CFM)**, using the **HS4001** temperature/humidity sensor and **DA16600** Wi-Fi module (MQTT) with a local browser dashboard.

![Platform: Renesas BGK-RA6E2](https://img.shields.io/badge/MCU-Renesas_RA6E2_(R7FA6E2BB3CFM)-blue)
![FSP: 6.6.0](https://img.shields.io/badge/FSP-6.6.0-green)
![RTOS: Bare Metal](https://img.shields.io/badge/Firmware-Bare_Metal_Superloop-lightgrey)
![Calibration: Not Accepted](https://img.shields.io/badge/Twin_Calibration-NOT_ACCEPTED-orange)

> **Important status disclaimer:** On-board firmware, HS4001 sensing, DA16600 Wi-Fi/MQTT communication, data-flash logging, IWDT recovery, and hardware-in-the-loop (HIL) controller lock-step with the PC twin are **verified on the BGK-RA6E2 board**. Physical dairy-shed fans and foggers are **not** connected in this repository (outputs are represented by LED1/LED2 and MQTT telemetry). All water, heat-load, and energy figures are **software-in-the-loop (SIL) simulation results** under a shed twin whose calibration is **NOT ACCEPTED** (`1/7` days inside all three published ranges). They do **not** represent real-world farm savings or verified animal heat-stress reduction.

---

## Project Demonstration

[![Watch COOLHERD Project Demonstration](docs/results/dashboard/chennai-zone3-fog-960.jpg)](https://drive.google.com/file/d/1bSJiCiWJt193AEFg4XGWcQAAtA1oC7E9/view?usp=sharing)

**[WATCH COOLHERD PROJECT DEMONSTRATION](https://drive.google.com/file/d/1bSJiCiWJt193AEFg4XGWcQAAtA1oC7E9/view?usp=sharing)** | **[READ FINAL PROJECT REPORT](https://docs.google.com/document/d/19noFY5ragoB3LsR0-2ulxkqWaH02vXX6/edit?usp=drivesdk&ouid=115653626761769912026&rtpof=true&sd=true)**

*Thumbnail above: existing dashboard screenshot (`docs/results/dashboard/chennai-zone3-fog-960.jpg`) captured during an emulator-backed Chennai simulation run. The video link above opens the demonstration hosted on Google Drive.*

---

## Table of Contents

1. [Project Overview](#1-project-overview)
2. [Problem Statement](#2-problem-statement)
3. [Project Objectives](#3-project-objectives)
4. [Key Features and Implementation Status](#4-key-features-and-implementation-status)
5. [System Architecture](#5-system-architecture)
6. [Hardware Requirements](#6-hardware-requirements)
7. [Software Requirements and Development Tools](#7-software-requirements-and-development-tools)
8. [Repository Folder Structure](#8-repository-folder-structure)
9. [Installation and Setup Guide](#9-installation-and-setup-guide)
10. [Renesas e² studio / FSP Configuration](#10-renesas-e²-studio--fsp-configuration)
11. [Firmware Build and Flashing Instructions](#11-firmware-build-and-flashing-instructions)
12. [Sensor Connection and Configuration](#12-sensor-connection-and-configuration)
13. [Wi-Fi and BLE Setup](#13-wi-fi-and-ble-setup)
14. [THI, Wet-Bulb, and Predictive Algorithms](#14-thi-wet-bulb-and-predictive-algorithms)
15. [Adaptive Cooling Decision Workflow](#15-adaptive-cooling-decision-workflow)
16. [Simulation and Testing Instructions](#16-simulation-and-testing-instructions)
17. [Results and Performance Evaluation](#17-results-and-performance-evaluation)
18. [Hardware Limitations and Current Status](#18-hardware-limitations-and-current-status)
19. [Future Improvements](#19-future-improvements)
20. [Team and Acknowledgements](#20-team-and-acknowledgements)
21. [References and Useful Documentation](#21-references-and-useful-documentation)

---

## 1. Project Overview

COOLHERD is a portable C11 heat-stress controller designed for Indian dairy sheds and deployed on the **Renesas BGK-RA6E2** starter kit (`ra6e2-0.3w`). The exact same C core (`core/`) compiles for:

- **Target hardware (`fw/`):** Bare-metal superloop firmware on the R7FA6E2BB3CFM MCU (FSP 6.6.0, no RTOS, 100 ms tick) reading the HS4001 sensor, publishing telemetry/events/logs over Wi-Fi/MQTT via the DA16600 Pmod, persisting a compact log ring and state block in internal data flash, and protected by the Independent Watchdog (IWDT).
- **PC shared libraries (`build/libcoolherd.so`, `build/libchfw.so`):** Executed directly via `ctypes` for SIL simulation, digital-twin comparison, calibration, and automated unit tests.
- **HIL loop (`host/link/twin.py`):** Streams weather-driven shed air into the real RA6E2 over MQTT so the physical microcontroller makes every cooling decision in lock-step with the PC shed model.
- **Monitoring dashboard (`dashboard/`):** Static HTML/CSS/JS frontend connected to a local Mosquitto broker over WebSockets (with draft Tamil and Hindi localizations).

---

## 2. Problem Statement

Dairy cattle experience heat stress as the **Temperature-Humidity Index (THI)** rises above 72. Conventional shed cooling relies on:

- **Fixed timers**, which spray water regardless of ambient humidity or temperature, wasting water on humid or mild days.
- **Temperature-only thermostats** or **THI-only triggers**, which continue fogging even when the air is already near saturation (low wet-bulb depression), producing poor evaporative cooling while raising indoor relative humidity.

Evaporative fogging only lowers THI meaningfully when the air can still absorb moisture. A controller needs psychrometric prediction—and ideally online adaptation to the specific shed's cooling response—to decide *when* fogging is worthwhile, while switching to fail-safe ventilation if the sensor drops out.

---

## 3. Project Objectives

- Implement a **portable, deterministic C11 control core** shared identically between the RA6E2 firmware and PC simulation suite.
- Measure shed temperature and humidity using the **HS4001** sensor on the BGK-RA6E2 without blocking the control loop.
- Compute **THI**, **Stull (2011) wet-bulb temperature**, **predicted post-fogging THI**, and a **30-minute THI forecast** on the microcontroller.
- Provide **online learning** of evaporative cooling efficiency ($\varepsilon$) and vapour-pressure ratio ($\mu$) with drift compensation and periodic probe pulses.
- Stream telemetry, events, and compact 15-minute flash logs over **DA16600 Wi-Fi / MQTT** to a local broker and web dashboard.
- Verify the **exact same control decisions** in SIL and HIL across four selectable controllers (`coolherd`, `timer`, `thermostat`, `thi_only`).
- Report calibration limits and simulation assumptions transparently without conflating model output with farm measurements.

---

## 4. Key Features and Implementation Status

Every feature below is classified from the repository's source code and bring-up record (`docs/results/2026-12-plan3-bringup.md`).

### Implemented and Tested on Hardware (`BGK-RA6E2`, `ra6e2-0.3w`)

| Feature | Verification | Notes |
|---|---|---|
| Bare-metal FSP 6.6.0 superloop (100 ms AGT0 tick) | **PASS** (F1) | 6002 ticks in 600.449 s (expected 6004.5, 0.04% error) |
| HS4001 sensor via `rm_hs400x` / `r_sci_i2c` (SCI0) | **PASS** (H1) | Within 0.11 °C / 0.31 % RH of bit-banged reference; 10 µs max loop pass |
| DA16600 Wi-Fi & MQTT via custom AT layer (`fw/app/at.c`) | **PASS** (M2–M8, N1) | SCI9 UART, 115200 8N1; publishes paced on `+NWMQMSGSND:1` |
| Automatic AP / broker reconnect after outage | **PASS** (Task 11 Step 8) | Reconnected 55 s after >5 min AP outage without touching the board |
| HIL lock-step identical to SIL (all 4 controllers) | **PASS** (N2) | 721/721 rows identical on `ra6e2-0.3` and `ra6e2-0.3w` |
| Data-flash log ring (blocks 2–63, 62×14 records) | **PASS** (F2, F3) | 196 slots, 0 missing, 0 UART errors, max flash call 139 µs |
| Power-cut persistence of log ring | **PASS** (Task 12 Step 6) | 15/15 blocks byte-identical, no slot lost |
| Redundant state block (blocks 0–1: boot, WDT, ack) | **PASS** (S1) | Boot counter incremented per boot; `ack` retained across reset |
| Independent Watchdog (IWDT, OFS0 = `0xFFFFFF5D`) | **PASS** (W1, W2) | Hang recovered in 36.7–37.5 s; 902 s soak with zero false resets |
| On-board LEDs (P104/P112) & S1 source toggle (P304) | **PASS** (U1) | 2 s hold toggles `REAL ↔ SIM`; LEDs show fan/fog/alert/source |

> **Hardware note:** Physical fans, foggers, and relays are **not** connected. `fan` and `fog` outputs drive **LED1** and **LED2** and are published in MQTT telemetry.

### Implemented and Verified Through Simulation / PC

| Feature | Verification | Location |
|---|---|---|
| Psychrometrics (`psy_es`, `psy_thi`, `psy_tw`, `psy_predict`) | pytest | `core/psychro.c` |
| Adaptive fog gate, online $\varepsilon$/$\mu$ learning, drift & probes | pytest + SIL | `core/fogctl.c` |
| 30-min THI forecast (linear slope + 24 h diurnal profile) | pytest + SIL | `core/forecast.c` |
| Zone hysteresis state machine (Zones 0–3, pre-cooling) | pytest + SIL | `core/zone.c`, `core/ctl.c` |
| Daily THI-hours, overnight recovery & yield advisory | pytest | `core/welfare.c` |
| Compact 4-byte log packing & MQTT line protocol | pytest + Node | `core/logrec.c`, `core/proto.c` |
| Shed digital twin & Open-Meteo reanalysis loader | pytest + SIL | `host/twin/` |
| Single-week & 10-city season SIL comparisons | reports | `host/sil/`, `docs/results/` |
| Local Mosquitto broker, RA6E2 emulator, twin & logger | pytest | `host/link/` |
| Web dashboard (WebSocket MQTT, EN/TA/HI) | Node tests + screen check | `dashboard/` (checked with `emu-0.2`) |

### Partially Implemented / With Known Limits

| Feature | Current State |
|---|---|
| HS4001 unplug fault latency (H1) | Fault sets and clears automatically without reset; exact 6 s latency was not timed |
| MQTT `retain` flag (M4) | Not confirmed (UM-WI-003 unavailable). Workaround: firmware re-sends `stat` every 3 s while connected |
| DA16600 hardware reset pin `P005` (M1) | Failed to produce boot text; firmware uses `ATZ` software reset only |
| Dashboard on-screen check | Verified with `emu-0.2`; not yet checked on screen with the real RA6E2 board or physical S1 press |
| Tamil and Hindi dashboard strings | Draft translations marked in UI; awaiting native-speaker review |
| Shed twin calibration | **NOT ACCEPTED** — 1 of 7 Raichur days inside all three published ranges (`docs/results/calibration.md`) |

### Planned / Future Work

- **BLE connectivity (DA14531 Pmod, Plan 4)** — skipped in the current firmware.
- **Physical actuator drivers** (relays/SSRs for dairy-shed fans and fogger pumps) with electrical isolation and enclosure.
- **TLS for MQTT** (currently plaintext port 1883, `AT+NWMQTLS=0`).
- **Persistence of learned diurnal profile, THI-hours, and commanded settings** across reboots.
- **Field validation** in an operating dairy shed (real water/energy metering and animal physiological metrics).
- **DEMO data source** (cut by project decision D1).

---

## 5. System Architecture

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

## 6. Hardware Requirements

| Component | Part / Interface | Role in COOLHERD |
|---|---|---|
| MCU Board | Renesas QuickConnect Beginner Kit V2.0 (`BGK-RA6E2`, `R7FA6E2BB3CFM`) | 256 KB code flash, 40 KB RAM, 4 KB data flash; on-board J-Link OB over USB |
| Temp/RH Sensor | Renesas `HS4001` Pmod (`0x54`, 7-bit) | Air temperature & relative humidity on SCI0 simple I2C (`P100` SCL, `P101` SDA, open-drain) |
| Wi-Fi Module | Renesas `DA16600` Pmod (SDK `3.2.8.1`) | Wi-Fi + MQTT client on SCI9 UART (`P109` TXD9, `P110` RXD9, 115200 8N1) |
| Status LEDs | On-board `LED1` (`P104`), `LED2` (`P112`) | Active-high indicators for fan, fog, alert, fail-safe, heartbeat, and source toggle |
| User Button | On-board `S1` (`P304`, active-low, external pull-up) | Hold 2 s to toggle `REAL ↔ SIM` data source |
| USB Cable | Micro-USB / USB-C (board-dependent) | Power, J-Link OB SWD flashing/debug, and power-cycle reset |
| Wi-Fi Access Point | 2.4 GHz hotspot, **channel 1–11** | Links DA16600 and host PC (board did not join on channel 13) |

> **Physical actuators not included:** Relays, fans, and fogger pumps are not wired in this repository. All cooling outputs are observed on LED1/LED2 and MQTT topics.

---

## 7. Software Requirements and Development Tools

| Tool / Package | Version Verified in Repo | Purpose |
|---|---|---|
| Renesas e² studio | `2026-10.1` | One-time FSP project generation (`fw/e2/`) |
| Renesas FSP | `6.6.0` | Bare-metal RA6E2 drivers & middleware packs |
| GNU Arm Embedded Toolchain | `14.2.1` (system `make fw`) or `15.3.1` (e² studio) | Cross-compiling `fw/` for Cortex-M33 |
| Host C Compiler | `cc` (C11, `-lm`) | Building `build/libcoolherd.so` and `build/libchfw.so` |
| Python | 3.x (`.venv/`) | SIL/HIL twin, broker wrapper, logger, probes, pytest |
| Python Packages | `pytest`, `matplotlib`, `paho-mqtt>=2.1,<3` | Listed in `requirements.txt` |
| Mosquitto | `2.0.22` (observed in bring-up) | Local MQTT + WebSocket broker |
| Node.js | Current LTS with built-in test runner | Running `node --test dashboard/test/*.test.mjs` |
| SEGGER J-Link | `JLinkExe` (`V10.10a` observed) | Used by `tools/fw/flash.sh`, `backup.sh`, and probes |
| OpenOCD (optional) | System package | Supporting configs in `tools/board_check/` |

---

## 8. Repository Folder Structure

```text
coolherd/
├── core/                  # Portable C11 control core (shared by firmware & PC)
│   ├── include/coolherd.h # Public API, constants, ABI structs
│   ├── psychro.c          # es, THI, Stull wet-bulb, evaporative prediction
│   ├── fogctl.c           # Gate, pulse cycle, online ε/μ learning, drift & probes
│   ├── forecast.c         # 30-min THI slope + 24 h diurnal profile forecast
│   ├── zone.c             # Zone 0–3 hysteresis state machine
│   ├── ctl.c              # Top-level controller step, fault fail-safe, config
│   ├── baseline.c         # Timer & thermostat baseline controllers
│   ├── welfare.c          # Daily THI-hours, night recovery & yield advisory
│   ├── logrec.c           # 4-byte compact flash log record pack/unpack
│   ├── ring.c             # 62-block data-flash ring buffer (blocks 2–63)
│   ├── proto.c            # Downlink command parser & uplink MQTT formatters
│   └── node.c             # Board behaviour decoupled from hardware I/O
├── fw/                    # RA6E2 firmware (Plan 3)
│   ├── app/               # Portable C (at.c, outq.c, leds.c, button.c, stateblk.c)
│   ├── port/              # FSP glue (main_loop.c, tick.c, uart.c, sensor.c, store.c, board_io.c)
│   ├── e2/                # Committed e² studio / FSP 6.6.0 project + build_reference/
│   ├── Makefile           # Command-line firmware build (code + OFS0 .srec)
│   └── local.mk.example   # Template for git-ignored fw/local.mk (broker IP, user)
├── host/                  # PC tooling, digital twin, simulation, MQTT link, tests
│   ├── coolherd_ffi.py    # ctypes wrapper for core/
│   ├── fw_ffi.py          # ctypes wrapper for fw/app/
│   ├── node_ffi.py        # ctypes wrapper for node.c
│   ├── twin/              # Shed physics model, weather loader, calibration.json
│   ├── sil/               # compare.py, delta_choice.py, season.py, season_delta1.py, plots.py
│   ├── link/              # broker.py, emu.py, twin.py, logger.py, mqtt.py
│   └── tests/             # pytest suite + DA16600 captured reply fixtures
├── dashboard/             # Static web dashboard (HTML/CSS/JS, MQTT over WebSockets)
│   ├── index.html, app.js, proto.js, style.css, strings.json
│   ├── vendor/mqtt.min.js # Bundled MQTT.js client
│   └── test/proto.test.mjs
├── data/weather/          # Open-Meteo ERA5/ERA5-Land CSVs (4 weekly + 10 season files)
├── tools/
│   ├── fw/                # flash.sh, backup.sh, make_ofs0_srec.py, map_size.py, compare_hil.py, probes
│   ├── board_check/       # SWD/OpenOCD scripts, VCOM listener, udev rule
│   └── board_tests/       # SRAM-only test utilities for DA16600, HS4001, and S1
├── docs/
│   ├── results/           # Bring-up record, calibration, SIL reports, plots, dashboard screenshots
│   └── superpowers/       # Implementation plans and specs
├── Makefile               # Top-level targets: lib, fwlib, fw, test, broker, emu, dashboard
├── pytest.ini
└── requirements.txt
```

---

## 9. Installation and Setup Guide

The scripts in `tools/fw/`, `fw/Makefile`, and `host/link/` were developed and tested on **Ubuntu Linux** (bash shell, `/dev/tty`, AppArmor for Mosquitto). On Windows, use WSL2 or adapt paths/tools as needed.

### 9.1 Clone and set up the Python environment

```bash
git clone https://github.com/SNRNirmal/coolherd.git
cd coolherd
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
```

### 9.2 Build PC libraries and run tests

```bash
make test
```

This builds `build/libcoolherd.so` and `build/libchfw.so`, then executes `.venv/bin/pytest -q` and `node --test dashboard/test/*.test.mjs`.

### 9.3 Configure MQTT credentials (never committed)

Credentials are never stored in the repository. Create a local environment file outside the repo (mode `600`):

```bash
mkdir -p ~/.config/coolherd
cat << 'EOF' > ~/.config/coolherd/mqtt.env
COOLHERD_MQTT_USER=coolherd
COOLHERD_MQTT_PASS='choose-a-strong-password'
EOF
chmod 600 ~/.config/coolherd/mqtt.env
```

Optional overrides: `COOLHERD_MQTT_HOST` (default `127.0.0.1`) and `COOLHERD_MQTT_PORT` (default `1883`).

### 9.4 Stop the system Mosquitto service and configure AppArmor (Ubuntu)

The local broker binds to port `1883` and WebSocket port `9001`. Stop the system service before running `make broker`:

```bash
sudo systemctl stop mosquitto
```

On Ubuntu, allow Mosquitto to read config files under your checkout's `build/` directory:

```bash
echo "owner $(pwd)/build/** r," | sudo tee -a /etc/apparmor.d/local/mosquitto
echo 'signal (receive) set=(term, int, kill),' | sudo tee -a /etc/apparmor.d/local/mosquitto
sudo apparmor_parser -r /etc/apparmor.d/mosquitto
```

---

## 10. Renesas e² studio / FSP Configuration

The FSP 6.6.0 project is already generated and committed under `fw/e2/`. **You do not need to open e² studio just to build the firmware with `make fw`.**

If you want to inspect or regenerate it (full pack-verified checklist in [`fw/e2/README.md`](fw/e2/README.md)):

- **Project:** Flat (non-TrustZone), **No RTOS**, **Bare Metal - Minimal**, Board `BGK-RA6E2`, Device `R7FA6E2BB3CFM`, FSP `6.6.0`, GNU ARM Embedded.
- **Clocks & BSP:** `HOCO 20 MHz` (`BSP_CFG_HOCO_FREQUENCY = 2`, matching board `OFS1_SEC = 0xFFFFFDFF`), Main stack `0x1000`, Heap `0`, `OFS0` IWDT autostart = `0xFFFFFF5D` (2048 cycles, divisor 256).
- **Stacks configured:**

| Stack / Driver | Instance Name | Key Settings |
|---|---|---|
| `r_sci_uart` | `g_uart_wifi` | Channel 9, 115200 8N1, callback `uart_callback`, priorities = 2 |
| `rm_hs400x` | `g_hs400x_sensor0` | 14-bit T & RH, No-Hold Measurement, both H & T |
| `rm_comms_i2c` (device) | `g_comms_i2c_device0` | Slave address `0x54`, 7-bit |
| `rm_comms_i2c` (bus) | `g_comms_i2c_bus0` | Channel 0, Standard (100 kHz) |
| `r_sci_i2c` | (under bus) | Channel 0, Standard, callback `rm_comms_i2c_callback`, priority 3 |
| `r_flash_hp` | `g_flash` | Data flash programming enabled, background operation **disabled** |
| `r_agt` | `g_tick_timer` | Channel 0, AGTW 32-bit, Periodic, 100 ms, `tick_callback`, priority 4 |
| `r_iwdt` | `g_iwdt` | NMI callback `NULL` (parameters come from `OFS0` in BSP tab) |

- **Pins:** `P104` LED1 (out low), `P112` LED2 (out low), `P304` S1 (in, no internal pull), `P109`/`P110` SCI9 TXD9/RXD9, `P100`/`P101` SCI0 RXD0/TXD0 open-drain, `P005` left at board default (high, unused).

If you ever regenerate `fw/e2/`, copy `memory_regions.ld`, `fsp_gen.ld`, `bsp_linker_info.h`, `compile_commands.json`, `coolherd_fsp.elf.in`, and `makefile` from `Debug/` into `fw/e2/build_reference/`.

---

## 11. Firmware Build and Flashing Instructions

### 11.1 Configure `fw/local.mk`

```bash
cp fw/local.mk.example fw/local.mk
```

Edit `fw/local.mk` (git-ignored) and set the **required** broker address (your PC's IPv4 address on the 2.4 GHz hotspot):

```makefile
CH_MQTT_BROKER := 10.20.210.163
CH_MQTT_USER   := coolherd
```

The MQTT password is **never** put in `fw/local.mk` or the firmware image.

### 11.2 Build the firmware

```bash
make fw          # builds ra6e2-0.3  (no watchdog, OFS0 overridden to 0xFFFFFFFF)
make fw WDT=1    # builds ra6e2-0.3w (IWDT enabled, keeps OFS0 = 0xFFFFFF5D)
```

Outputs in `build/fw/` (git-ignored):
- `coolherd.elf`, `coolherd.map`, `sections.txt`, `size.txt`
- `coolherd-code.srec` (checked to lie strictly inside `0x00000000–0x0003FFFF`)
- `coolherd-ofs0.srec` (with `WDT=1` only: exactly `0x0100A100–0x0100A103`)

**Measured footprint of `ra6e2-0.3w`** (`docs/results/2026-12-plan3-size-ra6e2-0.3w.txt`):
- Code flash: **42,800 bytes (41.8 KB)** of 256 KB (**16.3%**)
- RAM: **9,828 bytes (9.6 KB)** of 40 KB (**24.0%**) — main stack 4096 B, heap 0 B, `.data`/`.bss` 5732 B

### 11.3 Flash the RA6E2 board

`tools/fw/flash.sh` is the only supported way to write to the board. It prompts for `yes` interactively on `/dev/tty`, validates address ranges, runs J-Link `loadfile`, and verifies by read-back:

```bash
tools/fw/flash.sh build/fw/coolherd-code.srec
tools/fw/flash.sh build/fw/coolherd-ofs0.srec --allow-ofs0   # only for WDT=1
```

> **Critical IWDT/J-Link note:** Any J-Link session (`flash.sh`, `backup.sh`, `read_sym.py`, RAM tests) stops the IWDT from counting until the next **power-on reset**. Always **unplug and re-plug USB** after using J-Link, or the board will run without watchdog protection.
>
> **Turning IWDT off safely:** First restore OFS0 to `0xFFFFFFFF` (`tools/fw/flash.sh build/fw/ofs0-ffffffff.srec --allow-ofs0`), then flash a `WDT=0` build.

---

## 12. Sensor Connection and Configuration

- **Sensor:** Renesas HS4001 Pmod (7-bit I2C address `0x54`) on the BGK-RA6E2 I2C Pmod header (`P100` = SCL / RXD0, `P101` = SDA / TXD0, N-channel open-drain via `r_sci_i2c` channel 0, 100 kHz).
- **Mode:** 14-bit temperature and humidity, No-Hold measurement triggered via `rm_hs400x`.
- **Verification on board (H1):**
  - Firmware reading vs bit-banged SRAM reference (`tools/board_tests/hs4001/run.sh`): `31.13 °C / 59.09 % RH` vs `31.24 °C / 58.78 % RH` (**0.11 °C** and **0.31 % RH** difference, taken ~53–56 s apart).
  - Read symbols live without halting the core using `tools/fw/read_sym.py` (remember to power-cycle after J-Link if `WDT=1`).
  - With the sensor unplugged, `g_sensor_ok` drops to `0` and the controller enters fail-safe (fan ON, fog OFF). Readings resume automatically upon re-plugging without a reset.

---

## 13. Wi-Fi and BLE Setup

### Wi-Fi & MQTT (DA16600 — Implemented)

1. Use a **2.4 GHz hotspot on channel 1–11** (channel 13 failed to join during bring-up).
2. Provision Wi-Fi credentials and the MQTT login **once by hand** using the SRAM AT console (`tools/board_tests/da16600/run.sh` and `at_console.py`, using `getpass` so passwords are not echoed or saved):
   - `AT+WFMODE=0`
   - `AT+WFJAP=<ssid>,3,1,<passphrase>`
   - `AT+NWDHC=1`
   - `AT+NWMQLI=<user>,<password>`
3. The DA16600 retains the Wi-Fi profile and MQTT login across power cycles (verified in M7 repeated, after the factory firmware was removed).
4. On every boot, `fw/app/at.c` automatically sends the non-secret session settings: `ATZ`, `AT+NWMQCL=0`, `AT+NWMQV311=1`, `AT+NWMQBR=<broker>,1883`, `AT+NWMQTLS=0`, `AT+NWMQCID=coolherd-ra6e2`, `AT+NWMQTS=1,<u>/ch/in`, `AT+NWMQWILL=<u>/ch/lwt,offline,0`, `AT+NWMQCL=1`.
5. Publishes wait for `+NWMQMSGSND:1` rather than `OK` (sending on `OK` lost 31 of 50 messages in M6).

**MQTT Topics** (`<u>` = `CH_MQTT_USER`):
- Downlink: `<u>/ch/in` (samples `S;...`, commands `C;...`, log acks)
- Uplink: `<u>/ch/tel`, `<u>/ch/evt`, `<u>/ch/log`, `<u>/ch/stat` (re-sent every 3 s), `<u>/ch/lwt` (`offline`, no retain)

### BLE (DA14531 — Not Implemented)

BLE is **planned as future work (Plan 4)** using the DA14531 Pmod. The current firmware uses the DA16600 strictly for Wi-Fi/MQTT.

---

## 14. THI, Wet-Bulb, and Predictive Algorithms

All equations live in [`core/psychro.c`](core/psychro.c), [`core/fogctl.c`](core/fogctl.c), [`core/forecast.c`](core/forecast.c), and [`core/welfare.c`](core/welfare.c).

- **Saturation vapour pressure (Magnus-Tetens, kPa):**
  $$e_s(T) = 0.61094 \cdot \exp\left(\frac{17.625\,T}{T + 243.04}\right)$$
- **Temperature-Humidity Index (THI):**
  $$\mathrm{THI} = (1.8\,T + 32) - (0.55 - 0.0055\,\mathrm{RH})(1.8\,T - 26)$$
- **Wet-bulb temperature ($T_w$, Stull 2011, $\mathrm{RH}$ clamped to 5–99%):**
  $$T_w = T\arctan\!\left(0.151977\sqrt{\mathrm{RH}+8.313659}\right) + \arctan(T+\mathrm{RH}) - \arctan(\mathrm{RH}-1.676331) + 0.00391838\,\mathrm{RH}^{3/2}\arctan(0.023101\,\mathrm{RH}) - 4.686035$$
- **Predicted post-fogging state (`psy_predict`):**
  - Wet-bulb depression: $d = \max(0, T - T_w)$
  - Temperature drop: $\Delta T = \varepsilon \cdot d$, so $T_2 = T - \Delta T$
  - Vapour pressure rise: $e_2 = e + \mu \cdot \gamma \cdot \Delta T$ (where $\gamma = \text{PSY\_GAMMA}$)
  - Resulting humidity: $\mathrm{RH}_2 = \min(100,\; 100 \cdot e_2 / e_s(T_2))$
  - Predicted THI gain: $\text{gain} = \mathrm{THI}(T, \mathrm{RH}) - \mathrm{THI}(T_2, \mathrm{RH}_2)$
- **Online adaptation (`core/fogctl.c`):**
  - Starts at $\varepsilon_0 = 0.50$, $\mu_0 = 1.00$ (clamped to $\varepsilon \in [0.05, 0.95]$, $\mu \in [1.0, 4.0]$).
  - Each pulse runs `6` samples ON (60 s) and `24` samples OFF (240 s), searching `12` samples for the temperature trough with linear drift compensation over the `6` pre-pulse samples.
  - Updates with learning rate `0.25` when $T_0 - T_{w0} \ge 2.0\ ^\circ\text{C}$ (for $\varepsilon$) and drift-corrected fall $\ge 0.5\ ^\circ\text{C}$ (for $\mu$).
  - If fogging is blocked for `360` consecutive samples (1 hour) and $T - T_w \ge 3.0\ ^\circ\text{C}$, a single **probe pulse** fires to keep $\varepsilon, \mu$ calibrated.
- **30-minute forecast (`core/forecast.c`):**
  - Maintains a rolling window of up to `30` one-minute THI means and a 24-hour exponential moving-average profile ($\alpha = 0.3$).
  - Before 2 full days of profile exist: $\mathrm{THI}_{\text{fc}} = \mathrm{THI} + 30 \cdot \text{slope}$.
  - After 2+ full days: blends `0.5 ×` linear-slope extrapolation with `0.5 ×` diurnal profile delta.
- **Welfare metrics (`core/welfare.c`):**
  - Accumulates daily THI-hours above `72`, detects lack of overnight recovery (20:00–06:00 minimum within 5 THI points of day mean), and raises a 3-day-ahead yield advisory event when a severe day finishes.

---

## 15. Adaptive Cooling Decision Workflow

```mermaid
flowchart TD
    S["10 s Sample (T, %RH)"] --> V{"Valid sensor?<br/>-10..60 °C, 0..100 %RH"}
    V -- "No (fault)" --> FS["Fail-safe:<br/>Fan = ON, Fog = OFF<br/>Cancel pulse, emit FAULT"]
    V -- "Yes" --> PSY["Compute THI, Tw,<br/>30-min Forecast &amp; Predicted Gain"]
    PSY --> Z["Zone Hysteresis Update<br/>(thr: 72 / 78 / 84, hyst: ±1.0)<br/>Pre-cool if forecast > current THI"]
    Z --> ZC{"Zone?"}
    ZC -- "Zone 0 (THI < 72)" --> OFF["Fan = OFF, Fog = OFF"]
    ZC -- "Zone 1 (72 ≤ THI < 78)" --> FAN["Fan = ON, Fog = OFF"]
    ZC -- "Zone 2 or 3 (THI ≥ 78)" --> ACT{"Pulse already active?"}
    ACT -- "Yes" --> CYC["Continue 6 ON / 24 OFF cycle;<br/>learn ε, μ at k = 12"]
    ACT -- "No" --> G{"gain ≥ gate?<br/>(default Δ = 1.0 in Z2 & Z3;<br/>pre-registered: 2.0 Z2 / 1.0 Z3)"}
    G -- "Yes" --> START["Start fog pulse (60 s ON)"]
    G -- "No" --> P{"Blocked ≥ 360 samples<br/>&amp; T - Tw ≥ 3.0 °C?"}
    P -- "Yes (learning ON)" --> PROBE["Start probe pulse<br/>to re-measure ε, μ"]
    P -- "No" --> BLK["Fog = OFF (BLOCKED)<br/>Fan stays ON"]
```

---

## 16. Simulation and Testing Instructions

### 16.1 Run the full unit test suite

```bash
make test
```

### 16.2 Run the local MQTT demo stack (no board required)

Open separate terminals (each loading credentials from `~/.config/coolherd/mqtt.env`):

```bash
# Terminal 1: Broker (MQTT 1883, WebSocket 9001)
env $(cat ~/.config/coolherd/mqtt.env) make broker

# Terminal 2: Optional emulator (omit if using the real RA6E2 board)
env $(cat ~/.config/coolherd/mqtt.env) make emu

# Terminal 3: Web dashboard on http://localhost:8000
make dashboard

# Terminal 4: Digital twin (20x real time on Chennai week)
env $(cat ~/.config/coolherd/mqtt.env) .venv/bin/python -m host.link.twin \
  --weather data/weather/chennai_2022-05-01.csv --shed demo --ctl coolherd \
  --days 0.25 --seed 1 --speed 20 --out results/demo.csv

# Terminal 5: Logger (stores & acknowledges flash log blocks)
env $(cat ~/.config/coolherd/mqtt.env) .venv/bin/python -m host.link.logger \
  --out results/log/coolherd
```

Append `?controls=1` to `http://localhost:8000/` to show source/controller/fault controls.

### 16.3 Regenerate SIL comparison and season reports

```bash
.venv/bin/python -m host.sil.compare
.venv/bin/python -m host.sil.delta_choice
.venv/bin/python -m host.sil.season run
.venv/bin/python -m host.sil.season_delta1
```

### 16.4 Verify HIL vs SIL lock-step

With the RA6E2 board online and connected to `make broker`:

```bash
env $(cat ~/.config/coolherd/mqtt.env) .venv/bin/python -m host.link.twin \
  --weather host/tests/fixtures/wx_small.csv --shed demo --ctl coolherd \
  --days 0.0834 --seed 1 --speed 0 --out results/hil_n2.csv
```

Compare against a SIL reference using `tools/fw/compare_hil.py`.

---

## 17. Results and Performance Evaluation

> **All cooling, water, and energy metrics below are SIL simulation outputs** driven by Open-Meteo ERA5/ERA5-Land reanalysis weather (`data/weather/`). The shed digital twin is **NOT ACCEPTED** against published trial ranges. These figures are **not** real-world farm measurements.

### 17.1 Shed Twin Calibration Status — `NOT ACCEPTED`

From [`docs/results/calibration.md`](docs/results/calibration.md) (Raichur, 1–7 May 2022, 12:00–16:00 IST means, 180-row grid):
- **Chosen row (rank 1):** `k_surf = 0.004`, `k_mass = 1`, spray `144 L/h`, duty `0.5` (`host/twin/calibration.json`).
- **Days inside all three published ranges:** **1 of 7** (marginal).
  - Cooling ($T_{\text{out}} - T_{\text{in}}$): `3.60–5.78 °C` (7/7 days inside `2.6–9.2 °C`).
  - RH rise ($\mathrm{RH}_{\text{in}} - \mathrm{RH}_{\text{out}}$): `13.61–28.04` pts (7/7 days inside `13–47`).
  - THI drop ($\mathrm{THI}_{\text{out}} - \mathrm{THI}_{\text{in}}$): `1.39–2.18` (only **1/7** days inside `0.3–1.5`; 6/7 above range).
- **Status:** **NOT ACCEPTED** per spec section 3.2.

### 17.2 Pre-Registered 10-City Seasonal SIL Results (`Δ = 2.0` Zone 2 / `1.0` Zone 3)

From [`docs/results/season.md`](docs/results/season.md) and the Final Project Report (122-day season: 1 March – 30 June 2022, 10 Indian cities, Open-Meteo reanalysis weather, shed-twin outputs only — **not** field measurements):

| Metric | Reported Model Result |
|---|---|
| CoolHerd modelled season water total | **50,895 L** |
| Timer modelled season water total | **161,040 L** |
| Modelled water reduction vs `timer` (season total) | **68.4%** (lower in all 10 cities: 36–86%) |
| Modelled water reduction vs `thermostat` | **69–94%** |
| Modelled water reduction vs `thi_only` | **82–92%** |
| Cities within the 2% adjusted heat-load limit | **9 of 10** (Bikaner: 2.5% above best baseline) |

### 17.3 Pre-Registered 7-Day Hot-Week Trade-Off (`Δ = 2.0` Zone 2 / `1.0` Zone 3)

From [`docs/results/comparison.md`](docs/results/comparison.md) (7-day weeks, calibrated `k_surf`/`k_mass`, demo shed 110 L/h fogger, 0.9 kW fans):

| Week | Controller | Heat Load (THI·h/d) | Water (L/d) | vs Timer | vs THI-only | Fan (kWh/d) | Pulses/d |
|---|---|---|---|---|---|---|---|
| `raichur_may` | `timer` | 199.91 | 132.00 | — | — | 9.00 | 72.00 |
| `raichur_may` | `thi_only` | 194.19 | 336.63 | +155.0% | — | 21.60 | 184.00 |
| `raichur_may` | `coolherd` | 197.89 | **42.08** | **−68.1%** | **−87.5%** | 21.60 | 24.71 |
| `chennai_may` | `timer` | 281.21 | 132.00 | — | — | 9.00 | 72.00 |
| `chennai_may` | `thi_only` | 277.40 | 528.00 | +300.0% | — | 21.60 | 288.00 |
| `chennai_may` | `coolherd` | 278.40 | **34.57** | **−73.8%** | **−93.5%** | 21.60 | 18.86 |

*Note on the two water-reduction figures:* **68.4%** is the **10-city, 122-day season total** vs `timer` (`50,895 L` vs `161,040 L`), while **−68.1%** is the **7-day `raichur_may`** run vs `timer` (`42.08 L/d` vs `132.00 L/d`). Modelled fan energy rises from `9.00` to `21.60 kWh/d` (+140% vs timer) during the May weeks. All values are **simulation results**, not real-world farm savings.

**Post-hoc firmware default change (`Δ = 1.0` in both Zones 2 & 3):**  
After viewing the May weeks, the firmware default was changed to `delta_d = 10`, `delta_max_d = 10` (`docs/results/delta_choice.md`, `docs/results/season_delta1.md`). At `Δ = 1/1`, simulated Raichur May water rises to `271.12 L/d` (+105.4% vs timer, −19.5% vs `thi_only`), while Chennai May remains `37.71 L/d` (−71.4% vs timer, −92.9% vs `thi_only`). Across the 10-city season simulations, `Δ = 1/1` passes the water-saving rule in **4/10** cities (`166,444 L` total), compared with **9/10** at `Δ = 2` (`50,895 L` total).

### 17.4 Hardware Bring-Up, Regression & HIL Timing (`BGK-RA6E2`)

From [`docs/results/2026-12-plan3-bringup.md`](docs/results/2026-12-plan3-bringup.md) (PC-timed round trips over hotspot Wi-Fi + Mosquitto; 9 December 2026 regression: **781 Python tests passed, 1 skipped**, dashboard protocol tests **8/8 passed**):

| Run | Firmware | Samples | Resends | RTT median / p95 / max | Lock-step vs SIL |
|---|---|---|---|---|---|
| N2 `coolherd` | `ra6e2-p3b` | 721 | 3 | 307.5 / 413.3 / 3921.3 ms | 0 differing rows |
| F3 (2.09 d, persisted) | `ra6e2-p5` | 18,058 | 170 | 253.2 / 587.6 / 6488.4 ms | 196 slots, 0 missing |
| N2 regression | `ra6e2-0.3` | 721 | 23 | 205.7 / 757.9 / 7990.9 ms | 0 differing rows |
| N2 regression | `ra6e2-0.3w` | 721 | 21 | 202.0 / 417.8 / 5535.7 ms | 0 differing rows |

### 17.5 Generated Figures & Dashboard Screenshots

| Artifact | Preview |
|---|---|
| Calibration ranges | ![Calibration](docs/results/fig_calibration.png) |
| Controller bar comparison | ![Bars](docs/results/fig_bars.png) |
| Dashboard (Zone 3 fogging, emulator) | ![Dashboard Zone 3](docs/results/dashboard/chennai-zone3-fog-960.jpg) |
| Dashboard (sensor fault view, emulator) | ![Dashboard Fault](docs/results/dashboard/fix-sensor-fault-960.jpg) |

Additional figures are available in [`docs/results/`](docs/results/) (`fig_day_raichur.png`, `fig_day_chennai.png`, `fig_delta.png`, `fig_learning.png`, `fig_psychro.png`, `fig_season_savings.png`, `fig_season_delta1_savings.png`, `fig_sensitivity.png`) and [`docs/results/dashboard/`](docs/results/dashboard/).

---

## 18. Hardware Limitations and Current Status

- **No physical actuators:** Relay/SSR control for fans and foggers is not implemented.
- **No TLS:** MQTT runs in plaintext on port `1883` (`AT+NWMQTLS=0`) intended for a local hotspot.
- **Volatile learned state:** Only `boot_count`, `wdt_count`, and `ack` sequence persist in data flash blocks 0–1; diurnal profiles, THI-hours, and commanded threshold changes reset on reboot.
- **J-Link stops IWDT:** Connecting any J-Link tool halts IWDT counting until the next power-on reset.
- **Blocking I2C setup edge case:** `RM_HS400X_Open` in `fw/port/sensor.c` can poll up to 1000 × 1 ms if an I2C bus stalls with no callback (missing sensor returns quickly via NACK).
- **`uart.c` `s_tx_busy`:** Has no timeout if a TX-complete interrupt were ever lost (not observed in testing).
- **2.4 GHz channel limit:** DA16600 joined channel 11 but not channel 13.
- **LED timing:** Fast blink is 5 Hz (100 ms tick base) vs 4 Hz in the original spec.
- **State-block flash wear:** Up to ~720 erases/block/day if `ack` changed every minute; 100,000-cycle endurance not confirmed for RA6E2.
- **Reset button:** The board button tried during bring-up did not reset the MCU; power-cycle via USB.
- **Model vs reality:** Controller verification on the RA6E2 does **not** prove dairy-shed heat-stress reduction or real-world water/energy savings.

---

## 19. Future Improvements

- Wire isolated relay/SSR drivers for real shed fans and fogger pumps, with current/flow feedback.
- Implement **DA14531 BLE** mobile commissioning and offline status view (Plan 4).
- Enable MQTT over TLS (port 8883) with certificate provisioning.
- Persist diurnal THI profile, THI-hours, and user-commanded thresholds in data flash.
- Add multi-sensor averaging and outdoor ambient reference sensing.
- Complete native-speaker review of Tamil and Hindi dashboard translations.
- Re-calibrate and validate the shed twin against real instrumented dairy-shed measurements.
- Add CI workflow to run `make test` and `make fw` checks automatically on push/PR.

---

## 20. Team and Acknowledgements

- **Contest / Context:** VLSID 2027 Design Contest, Stage 2, Platform 2: Renesas RA6E2
- **Final Project Report:** [COOLHERD Final Project Report (Google Docs)](https://docs.google.com/document/d/19noFY5ragoB3LsR0-2ulxkqWaH02vXX6/edit?usp=drivesdk&ouid=115653626761769912026&rtpof=true&sd=true)
- **Repository Fork / Maintainer:** [SNRNirmal](https://github.com/SNRNirmal/coolherd)
- **Co-Author:** Mramaran
- **Hardware Platform:** Renesas Electronics (QuickConnect Beginner Kit V2.0, RA6E2, HS4001, DA16600, FSP 6.6.0)
- **Weather Data:** Open-Meteo Historical Weather API (ERA5 / ERA5-Land reanalysis, CC BY 4.0) — [https://open-meteo.com/](https://open-meteo.com/)

*(Add your team members' names, roles, and institution here before publishing.)*

---

## 21. References and Useful Documentation

- **Renesas RA6E2 Group / BGK-RA6E2:** [Renesas RA6E2 Product Page](https://www.renesas.com/en/products/microcontrollers-microprocessors/ra-cortex-m-mcus/ra6e2-200mhz-arm-cortex-m33-entry-line-microcontrollers-can-fd)
- **Renesas Flexible Software Package (FSP):** [FSP GitHub & Documentation](https://github.com/renesas/fsp)
- **Renesas e² studio IDE:** [e² studio Product Page](https://www.renesas.com/en/software-tool/e-studio)
- **Renesas HS4001 Sensor:** [HS400x Series Humidity & Temperature Sensors](https://www.renesas.com/en/products/sensor-products/humidity-sensors/hs400x-high-performance-relative-humidity-and-temperature-sensors)
- **Renesas DA16600 Wi-Fi + BLE Combo Module:** [DA16600MOD Product Page](https://www.renesas.com/en/products/wireless-connectivity/wi-fi/low-power-wi-fi/da16600mod-ultra-low-power-wi-fi-bluetooth-low-energy-combo-modules)
- **Wet-bulb approximation:** Stull, R. (2011), *Wet-Bulb Temperature from Relative Humidity and Air Temperature*, Journal of Applied Meteorology and Climatology, 50(11), 2267–2269.
- **Repository documentation:**
  - [`fw/README.md`](fw/README.md) — firmware build, flash, watchdog, operating notes
  - [`fw/e2/README.md`](fw/e2/README.md) — e² studio / FSP 6.6.0 configuration walkthrough
  - [`host/link/README.md`](host/link/README.md) — MQTT broker, emulator, twin, logger, dashboard
  - [`docs/results/2026-12-plan3-bringup.md`](docs/results/2026-12-plan3-bringup.md) — complete hardware bring-up record
  - [`docs/results/calibration.md`](docs/results/calibration.md) — shed twin calibration (`NOT ACCEPTED`)
  - [`docs/results/comparison.md`](docs/results/comparison.md) — pre-registered SIL comparison (`Δ = 2`)
  - [`docs/results/delta_choice.md`](docs/results/delta_choice.md) — post-hoc `Δ = 1 / 1` default rationale
  - [`docs/results/season.md`](docs/results/season.md) & [`docs/results/season_delta1.md`](docs/results/season_delta1.md) — 10-city season simulations
