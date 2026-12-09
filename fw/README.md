# CoolHerd firmware for the BGK-RA6E2 (Plan 3)

The CoolHerd node (`core/`) running on the R7FA6E2BB3CFM of the BGK-RA6E2 kit, talking MQTT through the DA16600 Wi-Fi module, reading the HS4001 sensor and logging to data flash. FSP 6.6.0 for the chip (BSP, UART, I2C, data flash, IWDT, timer, pins), no RTOS: one superloop with a 100 ms tick. Design: `docs/2026-12-08-coolherd-plan3-firmware-design.md`. Every bring-up check, with its evidence: `docs/results/2026-12-plan3-bringup.md` (summary table at its top).

The board currently runs **`ra6e2-0.3w`** (watchdog on, OFS0 = `0xFFFFFF5D`).

## Layout

| Path | What |
|---|---|
| `fw/e2/` | The e² studio project (FSP 6.6.0, Flat, No RTOS, Bare Metal - Minimal), generated once by a person (`fw/e2/README.md`) and committed without `Debug/` |
| `fw/e2/build_log.txt` | Console output of the one e² studio build; the compile and link flags used by the Makefile came from `fw/e2/build_reference/` |
| `fw/e2/build_reference/` | Files the e² build generates and `make fw` needs (`memory_regions.ld`, `fsp_gen.ld`, `bsp_linker_info.h`, and for reference `compile_commands.json`, `coolherd_fsp.elf.in` with the link arguments, `makefile`). **If the project is regenerated in e² studio, copy these again by hand from its `Debug/`**; `make fw` does not regenerate them |
| `fw/port/` | The only files that include FSP headers: `main_loop.c` (`hal_entry`, the loop), `tick.c`, `uart.c`, `sensor.c`, `store.c`, `board_io.c`; `probe_store.c` (data-flash probe, `PROBE=store` only) |
| `fw/app/` | Portable C, no FSP headers, also built for the PC tests (`build/libchfw.so`): `at.c` (DA16600 AT layer and MQTT session), `outq.c`, `leds.c`, `button.c`, `stateblk.c` |
| `tools/fw/` | `flash.sh` (the only way an image reaches the board), `backup.sh` (read-only), `make_ofs0_srec.py`, `srec_ranges.py`, `map_size.py`, `compare_hil.py`, and the board probes `read_sym.py`, `probe_cmd.py`, `iwdt_halt_probe.py` |

## Build

Needs `arm-none-eabi-gcc` on `PATH` (the images below were built with the system GCC 14.2.1, 20241119); `fw/local.mk.example` shows how to use e² studio's GCC 15.3.1 instead (`CROSS := …`).

First copy `fw/local.mk.example` to `fw/local.mk` (git-ignored) and set:

- `CH_MQTT_BROKER` — **required**: the broker's host or IPv4 address, port 1883 (for the bring-up, the PC's address on the hotspot, `10.20.210.163`). `make fw` stops with an error while it is unset or malformed. The address is compiled in, so if the PC's address changes the image must be rebuilt and flashed again.
- `CH_MQTT_USER` — the MQTT user name, also the topic prefix `<u>/ch/…`; default `coolherd`.

The MQTT password is never in the build or the repository; it is entered by hand in the module (see Operating notes).

| Command | Image (`fw=` in `stat`) | Notes |
|---|---|---|
| `make fw` | `ra6e2-0.3` | No watchdog: the ELF's OFS0 is overridden to `0xFFFFFFFF` (the board's value read in B0); no OFS0 file written |
| `make fw WDT=1` | `ra6e2-0.3w` | Keeps the generated OFS0 `0xFFFFFF5D` (IWDT auto-start) and also writes `coolherd-ofs0.srec` |
| `make fw FWNAME=ra6e2-p4` | name as given | Probe builds during bring-up were `ra6e2-p<step>` |
| `make fw FWNAME=ra6e2-p4 PROBE=store` | as given | Builds `fw/port/probe_store.c` (data-flash probe of F2, block 63 only, driven by `tools/fw/probe_cmd.py`) instead of `main_loop.c` |

`make fw` is `make -C fw`. Changing `FWNAME`, `WDT`, `PROBE`, the compiler or the MQTT settings rebuilds everything (`build/fw/build-options.txt`).

Outputs in `build/fw/` (git-ignored): `coolherd.elf`, `coolherd.map`, `sections.txt`, `size.txt` (from the `.map`), **`coolherd-code.srec`** (code flash only; every section loaded at or above `0x01000000` is removed and the result is checked to lie inside `0x00000000–0x0003FFFF`) and, with `WDT=1`, **`coolherd-ofs0.srec`** (exactly `0x0100A100–0x0100A103`). The two `.srec` files are what gets flashed; the ELF is never given to J-Link. `make -C fw clean` deletes all of `build/fw/`, including the hand-made OFS0 files described under Watchdog.

The S0 header of `coolherd-code.srec` holds the absolute build path, so the SHA-256 values in the results file reproduce only from a checkout at the same path.

### Size of `ra6e2-0.3w`

From its `.map` (`build/fw/size.txt` after `make fw WDT=1`, rebuilt on 2026-12-09; the rebuilt `coolherd-code.srec` has SHA-256 `b7fadd32…e627`, equal to the flashed image, and `size.txt` is identical to the one kept in `build/fw-ra6e2-0.3w/`):

- **Code flash 42 800 bytes** (41.8 KB) of 256 KB, 16.3 %; the code file covers `0x00000000–0x0000A72F`.
- **RAM 9 828 bytes** (9.6 KB) of 40 KB, 24.0 %: main stack 4096, heap 0, data and bss 5732.

The spec's estimates were 65–90 KB flash and 21–27 KB RAM.

## Flash

**Only a person runs `tools/fw/flash.sh`**, in their own terminal; it asks for `yes` on `/dev/tty`, so no pipe, script or agent can answer it. It prints the file, size, SHA-256 and address ranges, refuses any range outside code flash `0x00000000–0x0003FFFF` unless `--allow-ofs0` (which then allows exactly `0x0100A100–0x0100A103` and shows the board's five option words read live beside the new word), then runs J-Link `loadfile`, `r`, `g`, reads the written ranges back and exits 0 only if they match.

```
tools/fw/flash.sh build/fw/coolherd-code.srec                  # code flash
tools/fw/flash.sh build/fw/coolherd-ofs0.srec --allow-ofs0     # OFS0 word, only with a WDT=1 build
```

What ends up written to the board:

| Written by | Where | When |
|---|---|---|
| `flash.sh` with a code file | Code flash, the file's range (for `ra6e2-0.3w` J-Link reported `1 range affected (49152 bytes)` in bank 1) | Each flash |
| `flash.sh --allow-ofs0` | OFS0 only; J-Link does a read-modify-write over a 16-byte unit and the other option words stayed unchanged (W1) | Each OFS0 flash |
| The firmware itself (`ra6e2-0.3`, `ra6e2-0.3w`) | Data flash blocks 0–1: the state block | Every boot (one erase and 16 words), and at most once per 60 s while the acknowledged log sequence changes |
| The firmware itself (from `ra6e2-p5` on) | Data flash blocks 2–63: the log ring | REAL: one record per 900 s; SIM only with `persist=1`; one erase per new block |

Data flash is 4 KB at `0x08000000`, 64 blocks of 64 bytes (block `b`, word `w` at `0x08000000 + 64·b + 4·w`). The ring never touches blocks 0–1.

`flash.sh` refuses its own J-Link command file when the file path contains a J-Link command word as a whole word (`erase`, `w1`, `w2`, `w4`, `wreg`, `setpc`, `unlock`, `restore`, `exec`, `loadbin`, `h`, `halt`): `ofs0-restore.srec` was refused for that reason (W1, nothing written). Name files and directories accordingly; `build/fw/ofs0-restore.srec` is still there and cannot be used, `ofs0-ffffffff.srec` has the same content.

### Factory backup

`build/board_backup/2026-12-08/` holds the factory code flash, data flash and option words, read twice (B0; SHA-256 values in the results file). `build/` is git-ignored, so this is the only copy: **keep a copy off this machine.** The factory image's code flash has since been overwritten. Restoring it from this backup has not been tried.

## Watchdog

The IWDT starts only from OFS0. `ra6e2-0.3w` with `coolherd-ofs0.srec` sets OFS0 = **`0xFFFFFF5D`**: auto-start, 2048 counts, divisor 256, 34.95 s nominal (32–39 s with the oscillator tolerance). Against the board's earlier `0xFFFFFFFF` only bits 1, 5 and 7 differ. On the board a hang (`C;hang=1`) was followed by `BOOT` and `WDT_RESET` 37.5 s and 36.7 s after the last telemetry (W2, timed on the PC from subscriber timestamps), and `wdt` in `stat` went up by 1 each time.

**Turning it off again, in this order:** first write OFS0 back to stopped with `tools/fw/flash.sh build/fw/ofs0-ffffffff.srec --allow-ofs0`, then flash a WDT=0 image (`make fw`, then `tools/fw/flash.sh build/fw/coolherd-code.srec`). The order matters: if the sequence is interrupted between the two steps, a WDT=0 image running with the IWDT still auto-starting would be reset every ~35 s (it never refreshes the IWDT) and would erase a state block on each boot. A `WDT=1` image running with the IWDT stopped is assumed harmless (its refresh writes to IWDTRR); not verified on the board. Writing that file was proven in W1b (`0xFFFFFF5F` → `0xFFFFFFFF`, read back live, other option words unchanged); the whole switch-off from `ra6e2-0.3w` has not been run. If `build/fw/` was cleaned, regenerate the file with `tools/fw/make_ofs0_srec.py 0xFFFFFFFF build/fw/ofs0-ffffffff.srec` (SHA-256 `25d7e250…cef5f3`). The file name must not contain a J-Link command word (see Flash).

**J-Link sessions stop the IWDT.** After any J-Link connection (`flash.sh`, `backup.sh`, `read_sym.py`, `probe_cmd.py`, `iwdt_halt_probe.py`, the RAM test tools' `run.sh`) the IWDT did not count at all, halted or not, until the next power-on reset: `DBGSTOPCR` (`0x4001B010`) read `0x00000003`, `IWDTSR` stayed `0x07FF`, and a hang produced no reset in over 2 minutes (W2). Whether `0x3` is the register's reset value or set by J-Link is not established. The J-Link OB shares the USB cable, so **unplug and re-plug the USB after using any J-Link tool**, or the board runs without a watchdog. The RAM test tools under `tools/board_tests/` do not refresh the IWDT; they connect J-Link, so the IWDT does not cut them off (not tried).

## Operating notes (found during bring-up)

- **Module login, by hand, once (decision A).** The firmware never sends the MQTT login. A person enters `AT+NWMQLI=<user>,<password>` once through the RAM console (`tools/board_tests/da16600/run.sh` and `at_console.py`, password at a getpass prompt); the module keeps it, the Wi-Fi profile and its other MQTT settings over a power cycle (M7 repeated). After a password change the login must be entered again. The Wi-Fi join (`AT+WFMODE=0`, `AT+WFJAP=…`, `AT+NWDHC=1`) is also by hand only.
- **Non-secret MQTT settings are sent by the firmware at every boot:** `ATZ`, `AT+NWMQCL=0`, `AT+NWMQV311=1`, `AT+NWMQBR=<broker>,1883`, `AT+NWMQTLS=0`, `AT+NWMQCID=coolherd-ra6e2`, `AT+NWMQTS=1,<u>/ch/in`, `AT+NWMQWILL=<u>/ch/lwt,offline,0`, `AT+NWMQCL=1`, then status polls. The first M7 showed the module's MQTT settings rewritten after a power cycle while the factory firmware was still in code flash.
- **Hotspot: 2.4 GHz, channel 1–11.** The board did not join when the hotspot came up on channel 13 (2472 MHz) and rejoined by itself on channel 11 (F3). A country/channel limit of the DA16600 is the likely cause, not verified. A loss of the access point for over 5 minutes was recovered without touching the board (Task 11 Step 8).
- **Broker credentials** live in `~/.config/coolherd/mqtt.env` (outside the repository, mode 600). Start the broker with `env $(cat ~/.config/coolherd/mqtt.env) make broker` (`host/link/broker.py` reads `COOLHERD_MQTT_USER` and `COOLHERD_MQTT_PASS`); the twin and logger were run from the same file. The system mosquitto holds port 1883 and must be stopped first (by the person).
- **Reset the board by unplugging the USB.** A press of the board button tried during bring-up did not reset the MCU (Task 12 Step 6). S1 (P304) held 2 s switches REAL → SIM → REAL; a short press does nothing.

## Known limits (from the reviews)

- State-block wear: if the acknowledged sequence changed every minute, up to about 720 erases per block per day (the design estimated about 10 saves a day in steady use); the 100 000-cycle endurance is not confirmed for the RA6E2.
- The LED "show source" indication would reappear after the 32-bit millisecond counter wraps (about 49.7 days); cosmetic.
- `fw/port/sensor.c` makes a blocking call in the loop: `RM_HS400X_Open` polls up to 1000 x 1 ms for each setup transfer that gets no callback at all (for example a stuck I2C bus). A missing sensor does not trigger this: a NACK returns fast. When it happens the loop can stall about 1 s per setup transfer every 2 s; the IWDT still covers a real stall. The code was kept as it is.
- `uart.c` `s_tx_busy` has no timeout: a lost TX_COMPLETE would stop MQTT sending until reset while control continues (not observed in any run).
- `r_iwdt.c` reads the OFS0 setting at compile time, so the IWDT code paths are only valid in `WDT=1` builds.

## What the report must say

- **A superloop, not the spec's FreeRTOS tasks:** FSP for the chip, no RTOS, one loop with a 100 ms tick; the watchdog is refreshed once per pass at the end of the loop.
- **Our own AT layer** (`fw/app/at.c`), not FSP's on-chip MQTT driver or the QuickConnect template.
- **The state block holds the boot counter, the watchdog-reset counter and the acknowledged log sequence only.** The daily profile and the THI-hours restart after every reset; commanded settings (thresholds, delta, controller) start at their defaults after every boot (P2 4.2).
- **LED timing:** the "fast blink" is 100 ms on / 100 ms off, i.e. 5 Hz (spec: 4 Hz), and the heartbeat flicker is 100 ms (spec: 50 ms), because the loop's time base is 100 ms.
- **No retain.** No retain form of `AT+NWMQMSG` or `AT+NWMQWILL` was confirmed (M4: UM-WI-003 not available), so nothing is published retained and the last-will is set without retain (whether a late subscriber sees it retained was not checked). Instead the port re-sends the last `stat` every **3 s** while the session is up (decision B; first 10 s, shortened because the twin waits 5 s for `stat`).
- **Session survival:** the module's MQTT session survived an MCU reset (M8); the firmware's boot sequence then drops it and connects again (it reconfigures on every boot, because `+NWMQCL:1` alone did not prove a session with our broker in M7).
- **Publishes wait for `+NWMQMSGSND:1`**, not for `OK`: sending the next publish on `OK` lost 31 of 50 (M6).
- **Reset pin not confirmed** (M1: no boot text after a P005 pulse); the firmware uses `ATZ` only. `ATZ` was answered `OK`, `ERROR:-1` or not at all on the RAM console, so both are retry cases.
- **M7:** the first power-cycle check failed (the module's MQTT settings were overwritten, consistent with the factory firmware rewriting them at boot, not proven); once the factory firmware was gone the settings and login were persistent and the module rejoined and reconnected by itself.
- **HIL lock-step identical to SIL for all four controllers** (`coolherd`, `timer`, `thermo`, `thi`) over the 721-sample fixture: zone, fan, fog and reason equal on every row and every other column 0 differing rows (N2), repeated identically with `ra6e2-0.3` and `ra6e2-0.3w`.
- **Resends and round trips, timed on the PC with the board in the loop** (PC to broker to board):

  | Run | Image | Samples | Resends | Round trip median / 95th / max |
  |---|---|---|---|---|
  | N2 coolherd | ra6e2-p3b | 721 | 3 | 307.52 / 413.26 / 3921.25 ms |
  | N2 timer | ra6e2-p3b | 721 | 2 | 306.97 / 411.41 / 3465.88 ms |
  | N2 thermo | ra6e2-p3b | 721 | 3 | 305.82 / 410.83 / 3486.71 ms |
  | N2 thi | ra6e2-p3b | 721 | 1 | 396.20 / 411.99 / 3291.00 ms |
  | F3 (2.09 days, persisted) | ra6e2-p5 | 18 058 | 170 | 253.19 / 587.58 / 6488.40 ms |
  | N2 regression | ra6e2-0.3 | 721 | 23 | 205.67 / 757.89 / 7990.86 ms |
  | N2 regression | ra6e2-0.3w | 721 | 21 | 202.01 / 417.83 / 5535.74 ms |

  The resends are not caused by flash calls (longest 139 µs, longest loop pass 1.2 ms in F3); their cause is not determined.
- **The IWDT/J-Link finding:** the IWDT does not count after a J-Link session until the next power-on reset (observed; mechanism not confirmed from the manual).
- **DEMO source cut** (D1, the person's decision): it would need a `core/` change and a dashboard change.
- **Daily profile and THI-hours restart after a reset** (see the state block above); restoring them needs its own design in `core/`.
- Also recorded honestly: the sensor-unplug fault latency (H1, "within 6 s") was not timed; S1's boot counter rose by 6 for the 5 power cycles the person reported, matching the 6 boots the broker log shows.
