# CoolHerd Plan 3: firmware port to the BGK-RA6E2 — design

Date: 8 December 2026. Status: approved by the team on 8 December 2026, after one review by a second reader whose findings are folded in. Plan: `docs/superpowers/plans/2026-12-08-coolherd-firmware-port.md`. Nothing in this document has been built, flashed or run on the board.

Parent spec: `docs/2026-12-04-coolherd-kit-only-design.md` ("spec"). Plan 2 design: `docs/2026-12-08-coolherd-plan2-mqtt-design.md` ("P2"). Plans 1 and 2 are done and are reused, not rewritten.

Labels used here:

- **[decided]** chosen by the team in the brainstorming session of 8 December 2026.
- **[call]** a decision made in this document; change it if you disagree.
- **[board]** confirmed on our board by a test under `tools/board_check/` or `tools/board_tests/` (dates in the memory note `coolherd-board-bringup-state`).
- **[pack]** read on 8 December 2026 from the FSP 6.6.0 packs installed with e² studio 2026-10.1. Paths are given relative to the pack named; the packs are in `~/.local/share/renesas/e2_studio/internal/projectgen/ra/packs/`. `RA` = `Renesas.RA.6.6.0.pack`, `MCU` = `Renesas.RA_mcu_ra6e2.6.6.0.pack`, `BGK` = `Renesas.RA_board_ra6e2_bgk.6.6.0.pack`.
- **[found]** read from this repository on 8 December 2026.
- **[spec]** stated in the parent spec, with that document's own source label.
- **TO CONFIRM** not verified; the fastest check is named beside it.
- **YES-GATE** a step that writes code flash, data flash or option words, or changes a DA16600 setting. It needs the team's yes at the time it is run, every time.

The four file and panel labels are used verbatim and nothing is ever called measured:

```
SIL: same C source on PC, shed simulated
HIL: controller on RA6E2, shed simulated
REAL SENSOR: HS4001 on RA6E2, no shed attached
EMULATOR: no sensor, value from the command line
```

---

## 1. Intent

Put the tested `core/` on the RA6E2 so that the board takes the emulator's place and nothing on the PC changes. The twin, the logger and the dashboard must tell the board from the emulator only by `fw=ra6e2-…` in the `stat` line, and switch to the HIL and REAL SENSOR labels by themselves.

Every fact about the board that the firmware relies on is proven by a check with a stated pass and fail, on the one board we have, and is assumed nowhere.

**Goals**

1. A firmware image for the BGK-RA6E2 that links `core/` and supplies the callback table of `ch_node_io_t` and `ch_store_t` (publish, read_real, set_outputs, hang, four storage operations).
2. A persisted state block holding the boot and watchdog-reset counters and the acknowledged log sequence, so all three are right after a reset.
3. Switch S1 changes the source. The DEMO source if time allows.
4. The board facts listed in section 7, each proven or reported as failed.
5. The real flash and RAM numbers from the `.map` file.
6. No change to `host/link/`, `host/sil/`, `host/twin/` or `dashboard/`.

**Non-goals for Plan 3**

- The HIL headline runs, the HIL-versus-SIL row comparison over full days, the 24-hour offline test, video and report (Plan 4).
- The BLE build with the DA14531 (Plan 4; the module was skipped in bring-up).
- The `fogctl.c` fault-recovery fix. **[decided]** It is separate PC-only work that must land before the firmware Plan 4's HIL runs use; Plan 3 builds from whatever `core/` is on master and never edits `fogctl.c`.
- Restoring controller state (daily profile, THI-hours, ε, μ) after a reset, and with it `ctl_export` / `ctl_import`. **[decided]** See 4.6 for why; the daily profile and the THI-hours restart after a reset and the report says so.
- S1 short press "acknowledge alert". **[decided]** `core/` has no hook for it; S1 does the source change only.
- TLS, AWS IoT, SNTP, sleep-fraction reporting.

**Anti-goals**

- A firmware that needs a PC-side change to work.
- Any register value, pin, AT command, period or size that is not cited to a file, a document or a board test.
- A flash step that runs without a yes, or an image that writes an option word nobody compared first.
- A board left in a state we cannot get out of (locked debug, a watchdog we cannot turn off, a module we cannot reach).

**Deadline.** Not confirmed by the team as of 8 December 2026. This design assumes the spec's working date of 21 December 2026 and is ordered so that each bring-up step leaves something that can be shown. Cut order if time runs out: DEMO source first, then the USB bridge.

---

## 2. What exists and what was found

**On the board [board]**

- J-Link OB over SWD with SEGGER J-Link software V10.10a, device name `R7FA6E2BB`. Loading and running a program in SRAM works; code flash has never been written by us.
- LED1 = P104, LED2 = P112, active high. S1 = P304, active low, external pull-up.
- HS4001 answers on P100 (SCL) / P101 (SDA) at address 0x54, CRC valid (bit-banged test).
- DA16600 on SCI9 (P109/P110), 115200 8N1: `ATZ` answers `OK`, `AT+WFSCAN` lists access points. No setting on the module has been changed.
- IWDT is not running after reset. The factory firmware is in LOCKUP.
- After reset the clock is MOCO with all dividers /4.

**In the installed packs [pack]**

- Board pack pin names (`BGK/.module_descriptions/Renesas##BSP##Board##ra6e2_bgk####6.6.0##configuration.xml`): `p005 = PMOD1_RESET` (output, high), `p104 = LED1`, `p112 = LED2`, `p109 = PMOD1_TX…`, `p110 = PMOD1_RX…` on `sci9` asynchronous UART, `p100`/`p101` = Pmod 2 SCL/SDA configured as **SCI0 simple I2C**, `p402 = PMOD1_IRQ`, `p205 = PMOD2_IRQ`. Clock: PLL from HOCO, main oscillator disabled. The pack has no symbol for S1 or S2 and no debug-UART pins.
- **The DA16600 reset pin is therefore P005 according to the board pack.** TO CONFIRM on the board: pulse P005 low for 20 ms from the RAM console and see the module's boot text on SCI9. A reset changes no stored setting, but the step is still announced before it is run.
- FSP's on-chip MQTT driver (`RA/ra/fsp/src/rm_mqtt_onchip_da16xxx/rm_mqtt_onchip_da16xxx.c`):
  - publish is `"AT+NWMQQOS=%d\r"` then `"AT+NWMQMSG=%s,%s\r"` (payload, topic), and it does not wait for `OK` (L402–419);
  - **it has no retain parameter anywhere**: not in the publish structure, not in the last-will (`"AT+NWMQWILL=%s,%s,%d\r"`, topic, message, QoS; L803–810), and the word "retain" does not occur in its source, header or module description;
  - connect is `"AT+NWMQCL=1\r"`, a blocking 5 s delay, then `"AT+NWMQCL=?\r"` and a check for `+NWMQCL:1` (L331–354);
  - a received message arrives as `\r\n+NWMQMSG:<payload>,<topic>,<length>` and is split at the first two commas (L588–647);
  - broker `"AT+NWMQBR=%s,%d\r"`, user and password `"AT+NWMQLI=%s,%s\r"` followed by `"AT+NWMQTLS=0\r"`, keep-alive `"AT+NWMQPING=%d\r"`, client id `"AT+NWMQCID=%s\r"`, clean session off `"AT+NWMQCS=0\r"`, protocol `"AT+NWMQV311=%d\r"`, subscribe `"AT+NWMQTS=%d,<topic>…\r"`, disconnect `"AT+NWMQCL=0\r"`.
- FSP's Wi-Fi driver (`RA/ra/fsp/src/rm_wifi_da16xxx/rm_wifi_da16xxx.c`): `"AT+WFMODE=0\r"`, join `"AT+WFJAP=<ssid>,<security>,<encryption>,<passphrase>\r"` with security `3` for WPA2 and encryption `1` for AES, expected reply `+WFJAP:1`; `"AT+NWDHC=1\r"`, `"AT+NWIP=?\r"`, `"AT+SDKVER\r"`.
- FSP's AT transport (`rm_at_transport_da16xxx_uart.c`): `"ATZ\r"` expecting `OK`; reset is the pin low, 20 ms, high (L1425–1441); default 115200.
- None of the three DA16xxx modules has a hard FreeRTOS requirement, and the transport has a bare-metal branch (`#if (BSP_CFG_RTOS == 0)`).
- Data flash (`MCU/ra/fsp/src/bsp/mcu/ra6e2/bsp_feature.h` L287, L301–302; `MCU/.mcu/.devices/zone/R7FA6E2BB3CFM.rzone` L9): starts at `0x08000000`, size `0x1000`, erase block 64 bytes, program unit 4 bytes. `R_FLASH_HP_BlankCheck` exists. The FSP manual says erased data flash does not read as a fixed value and blank check must be used, that data flash can be driven blocking or in the background, and that code-flash programming runs from RAM with interrupts off.
- IWDT (`bsp_feature.h` L384–386; `RA/ra/fsp/src/r_iwdt/r_iwdt.c`; `MCU/.module_descriptions/Renesas##BSP##ra6e2##linker####6.6.0.xml`): clock 15 000 Hz; **it can only be started by OFS0** (`BSP_FEATURE_IWDT_SUPPORTS_REGISTER_START_MODE (0UL)`, and `R_IWDT_Open` returns `FSP_ERR_NOT_ENABLED` otherwise); timeout options 128, 512, 1024, 2048 counts; divisors offered 1, 16, 32, 64, 128, 256; the default OFS0 has the IWDT stopped. The reset flag is `RSTSR1.IWDTRF`, bit 0 (`R7FA6E2BB.h` L13651–13655); no FSP source reads it, so the port reads the register itself.
- Option words placed in the image by the BSP (`R7FA6E2BB3CFM.rzone` L11–15, `bsp_linker.c`): OFS0 at `0x0100A100`, OSIS (the ID code, 16 bytes) at `0x0100A120`, OFS1_SEC at `0x0100A200`, BPS_SEC at `0x0100A240`, PBPS_SEC at `0x0100A260`.
- HS400x driver (`RA/ra/fsp/src/rm_hs400x/rm_hs400x.c` L54–57, L431–447): humidity = raw14 × 100 / 16383, temperature = raw14 × 165 / 16383 − 40; it has a bare-metal path.
- Templates: "Bare Metal - Minimal" and "Bare Metal - Blinky" exist for any device (`RA/.templates/`).
- Tools: `e2studio-cli` exists with `project create`, `project import` and `project build` commands. **No headless way to generate `ra_gen/` and `ra_cfg/` from `configuration.xml` was found**, and there is no `rasc` binary on this machine.
- J-Link V10.10a release notes list "Renesas RA6E2: Added debug and flash programming support" and a fix for verifying option-setting bytes on RA6E2.
- `pylink` is not installed in the project `.venv`.

**In the repository [found]**

- `ctl_export` and `ctl_import` do not exist. The node keeps the controller state and the acknowledged sequence private, with no call to read or set either. `command_valid` rejects `C;src=demo`, and `host/tests/test_node_cmd.py` L20 pins that rejection.
- After a reset the node takes a REAL sample on its first tick, stamped with seconds since boot (`core/node.c` L299, L454). The controller treats that as a time discontinuity and a new day (`core/ctl.c` L113, `core/welfare.c` L40–47), and the first `C;time=` then clears the clock-indexed state as well (P2 4.4). A restored daily profile or THI-hours total would therefore be gone before the logger could send the time.
- The daily profile is 24 floats, 96 bytes (`core/internal.h` L19). "Yesterday's THI-hours" and "date of the last severe day", which the spec lists for the state block, are not fields of the controller.
- After `hang()` the emulator stops calling the node and drops inbound lines (`host/link/emu.py` L147–157).
- `core/psychro.c` uses `expf`, `atanf` and `sqrtf`, so the chip's C library and the PC's may differ in the last digit of a printed value.

**Three facts that disagree with the spec, and what follows**

| # | Spec says | Found | Consequence |
|---|---|---|---|
| 1 | Retained `stat` and a retained last-will through the FSP driver | The FSP driver cannot set retain at all [pack] | Our own AT layer is needed for retain in any case. Whether the module's `AT+NWMQMSG` and `AT+NWMQWILL` take a retain argument is TO CONFIRM against UM-WI-003 and on the board (section 7, checks M4 and M5) |
| 2 | Sensor on the IIC peripheral via the template | The board pack configures P100/P101 as SCI0 simple I2C; the factory image had those pins at PSEL 7 [board] | Use what the board pack configures. Which peripheral works is TO CONFIRM (check H1) |
| 3 | The USB fallback could use the J-Link virtual COM port on SCI0 | SCI0 is the sensor's I2C bus in the board pack, and the RA6E2 has only SCI0 and SCI9 [board] | The USB fallback is RTT only |

---

## 3. Approaches considered

| | Approach | Trade-off | Outcome |
|---|---|---|---|
| A | The spec's route: QuickConnect template, FreeRTOS, FSP's on-chip MQTT driver | Matches the manual. Never built here; the template halts on a failed publish so comms is rewritten anyway; task stacks in 40 KB; the node must be called from one task and `publish` must not block, so the tasks serve nothing; the driver cannot set retain | Rejected |
| B | Plain Makefile, register-level C, no FSP, as the board tests do | The only route proven on this board. We would hand-write the data-flash sequence, the clock setup and the option words on our only board, and drop the proposal's "drivers come from … the Renesas FSP" | Rejected |
| C | FSP for the chip (BSP, UART, I2C, data flash, IWDT, timer, pins), **no RTOS**, one superloop with a 100 ms tick. Project generated once by e² studio and committed under `fw/` | Renesas's flash and watchdog code; keeps the proposal's FSP claim; the superloop is exactly the node's calling contract; smallest RAM. The spec's task table becomes a loop, which the report must say. Project generation needs the e² studio window once | **[decided]** |

Smaller choices:

| Choice | Picked | Rejected, and why |
|---|---|---|
| MQTT layer | Our own non-blocking AT state machine on the FSP UART driver, using the FSP driver's source as the reference for the command sequence **[call, not objected to]** | FSP's `rm_mqtt_onchip_da16xxx`: no retain, a 5 s blocking delay in connect, and calls that wait for the module |
| If MQTT through the module fails | First the module (the FSP driver as a cross-check, then a factory reset of the module, each a YES-GATE); then a USB bridge over J-Link RTT with a new PC relay script **[call, not objected to]** | AWS IoT: needs internet, an account and certificates stored on the module, and proves less |
| Build | `make fw`: a plain Makefile over the committed generated FSP sources with the installed `arm-none-eabi-gcc` 14.2.1 **[call]** | Building through `e2studio-cli project build`: an Eclipse workspace in the loop for every build. It stays as a cross-check if the Makefile build misbehaves |
| Flash route | `JLinkExe` with the built image **[call]** | QuickConnect Studio on Windows: a second machine. OpenOCD: cannot program RA flash [board note] |
| Option words in the first images | Left out of the flashed file, so only code flash is written **[call]** | Flashing the whole image from the start: one wrong ID-code or OFS word could lock the only board |
| Wi-Fi and broker credentials | Entered once by hand into the module over the RAM console (YES-GATE); the firmware and the repository hold none **[call]**. Whether the module keeps them over a power cycle is TO CONFIRM (check M7) | Compiled into the image: secrets in a file that is easy to commit by mistake. It is the fallback, as an untracked `fw/secrets.h` |
| Topic prefix `<u>` | The MQTT user name, compiled in from an untracked `fw/local.mk` (`CH_MQTT_USER`, default `coolherd`) **[call]**. A user name is not a secret; the password is only in the module | Asking the module for it at boot: one more command to prove, for no gain |
| Module commands the firmware may send by itself | Session commands only: the reset pulse on P005, `ATZ`, status queries, last-will, subscribe, connect, publish. They are approved once, listed in the YES-GATE of the first image that contains the AT layer (N1) **[call]**. Stored settings (Wi-Fi profile, broker address, login) are entered by hand, a YES-GATE each time | A yes for every boot: the board could not run unattended |
| Lock-step pass rule on the board | Zone, fan, fog and reason equal in every row; numeric columns compared and every difference counted and reported **[call]**, which is the spec's own rule (section 5: "the fan and fog sequences are compared sample by sample. Any mismatch is reported") | Every field equal, as in Plan 2's emulator test: the chip's maths library may differ from the PC's in the last digit, and that is a finding to report, not a failure of the port |
| `core/` additions | New functions only, no existing struct or signature changed **[decided]** | Extending `ch_boot_t`: `host/node_ffi.py` mirrors it, and the PC side must not change |

---

## 4. Design

### 4.1 Parts

```
fw/
  e2/                  the e² studio project, generated once, committed:
                         configuration.xml, ra/ (FSP sources), ra_gen/, ra_cfg/, script/ (linker scripts)
  port/                hardware access, the only files that include FSP headers
    main_loop.c          hal_entry: init, 100 ms tick, the loop
    tick.c               100 ms time base from an FSP timer
    uart.c               SCI9 through r_sci_uart: receive ring filled in the callback, non-blocking send
    sensor.c             HS4001 through rm_hs400x: a reading every 2 s, cached
    store.c              the four ch_store_t operations and the state block, through r_flash_hp
    board_io.c           LED pins, S1 pin, P005, IWDT refresh, reset cause
  app/                 portable C, no FSP headers; compiled for the board and for the PC tests
    at.c                 DA16600 line splitter and MQTT session state machine
    outq.c               outbound queue of lines
    leds.c               LED patterns from (fan, fog, pattern) and time
    button.c             S1 debounce and press length
    stateblk.c           pack, check and choose between the two state-block copies
    demo.c               on-chip scenario (last task)
  Makefile             builds build/fw/coolherd.elf, .srec, .map; size report
host/tests/            new test files for fw/app/ and for the core/ additions
tools/fw/              flash.sh (YES-GATE prompt inside), backup.sh (read-only), console and probe scripts
```

`fw/app/` follows the `core/` rules: no hardware headers, no `malloc`, integers across the boundary. It is built into a second PC library, `build/libchfw.so`, by a new Makefile target, and tested through `ctypes` like `core/`. The existing `lib` target and `libcoolherd.so` are not changed.

### 4.2 The loop [call]

One loop, no interrupts doing work. Interrupt callbacks only move bytes into a ring (UART) or set a flag (timer, I2C done).

```
init: clocks (BSP), pins, UART, timer, flash, sensor
      read reset cause (RSTSR1.IWDTRF), then clear it
      load the state block -> boot counters, acknowledged sequence; save it with the new counters
      node_init(...); node_restore_ack(...)  (4.6)
loop: uart: move received bytes to the line splitter
      at:   advance the module state machine; hand complete inbound payloads to node_on_line
      every 100 ms: button, leds, sensor step, node_tick(now_ms), save-if-due (4.6)
      outq: give the next line to the AT layer if it is idle
      refresh the IWDT, unless hang() was called
```

- `now_ms` is a counter increased by 100 in the timer callback; the node compares by unsigned difference, so the wrap is harmless.
- The watchdog is refreshed once per pass at the end of the loop and nowhere else, so a stall anywhere in the loop is a hang. This keeps the spec's rule ("only at the end of each pass of the control task, never from a timer") in the superloop.
- `hang()` makes the board behave as the emulator does [found]: the lines already queued are sent (the node's `stat` goes out), then the loop stops calling the node, drops inbound lines, freezes the LEDs and stops refreshing the watchdog. In the build without the watchdog that is a stop until the board is reset by hand, which is the truth about that build.
- Nothing in the loop may wait longer than one tick. The two places that could are the data-flash calls (4.5) and the sensor driver (4.4); both get a timing check.

### 4.3 MQTT through the DA16600 (`fw/app/at.c`, `fw/app/outq.c`)

**Session state machine.** States: `RESET` (pulse P005, wait for the module, `ATZ`) → `WIFI` (wait for an address; the module joins by itself from its stored profile, TO CONFIRM, check M7) → `MQTT_CFG` (last-will, subscribe topic `<u>/ch/in`) → `CONNECTING` (`AT+NWMQCL=1`, then poll `AT+NWMQCL=?` once a second, no blocking delay) → `UP` → on any failure, back-off and retry from the lowest state that failed. Entering `UP` calls `node_on_connect`; leaving it calls `node_on_disconnect`. The state machine never halts.

Every command literal is taken from the FSP sources cited in section 2 and checked by hand on the board before the firmware uses it (section 7, group M). The commands for the last-will's retain flag and for a retained publish are TO CONFIRM.

**At boot the module may already be connected** (it is a separate processor, and an MCU reset may not reset it). The state machine therefore starts by asking `AT+NWMQCL=?` before it resets anything. Whether the session survives an MCU reset, and what P005 does while the MCU is in reset, is check M8.

**Outbound queue.** `publish(topic, line, retain)` copies the line into a ring of fixed slots and returns 0, or returns non-zero when the ring is full. Each slot is `CH_OUT_MAX` (224) bytes plus topic and retain. Depth [call]: 6 slots, about 1.4 KB; the worst burst is a connect (`online`, `stat`, `BOOT`, `WDT_RESET`) or a sample with several events plus telemetry. When the session is not `UP`, telemetry and event lines are refused at once (the node tolerates it; the log carries the history) and `stat` and `online` are produced again by `node_on_connect`.

**Sending one line.** `AT+NWMQMSG=<line>,<u>/ch/<topic>[,<retain>]` (the retain form TO CONFIRM). The FSP driver does not wait for `OK` after a publish; whether the module answers at all, and how soon the next command may follow, is check M6. Until it is known, the AT layer waits for `OK` or 300 ms [call], whichever comes first. QoS is 0 everywhere (P2 4.3).

**Receiving.** The splitter looks for `+NWMQMSG:` at the start of a line and cuts at the **last two** commas, not the first two, so a payload can never be cut short even though our payloads contain no commas (P2's character rule). The payload is passed to `node_on_line` if it is at most `CH_LINE_MAX − 1` (159) characters; longer ones are counted and dropped. All other lines are replies or unsolicited status and go to the state machine.

**PC tests.** `at.c` is driven by a scripted fake module: a list of (expect this command, answer these bytes, after this many ms). Cases: clean bring-up; every reply split across two reads at each position; `ERROR` and silence at each step; a publish while a reply is pending; an inbound sample in the middle of a reply; a 159-character inbound line and a 160-character one; a queue-full burst; loss of the access point; the module already connected at boot. The replies used are the ones recorded on the board in group M, kept under `host/tests/fixtures/da16600/`.

### 4.4 Sensor (`fw/port/sensor.c`)

The FSP `rm_hs400x` driver over the I2C peripheral the board pack configures. A reading is started every 2 s [spec] and cached; `read_real` returns the cached value and never touches the bus. It reports a fault when the last good reading is older than 6 s, when the driver reported an error, or when the value is outside −10…60 °C or 0…100 % [spec]. Values cross as °C × 100 and % × 100, computed in integers from the raw counts with the pack's formula.

The spec's "frozen for 30 samples" fault rule is **not** added in the port [call]: REAL-mode room air can be steady to a hundredth for five minutes, and the rule belongs to `core/` if it is wanted.

### 4.5 Storage (`fw/port/store.c`)

Block `b`, word `w` is the address `0x08000000 + 64·b + 4·w` [pack]. The four operations map to `R_FLASH_HP_BlankCheck` (4 bytes), a direct read, `R_FLASH_HP_Write` (4 bytes) and `R_FLASH_HP_Erase` (one block), all in blocking mode [call]: the ring writes one word per 15 minutes and erases one block per 3.5 hours, so background operation buys nothing and its interrupts cost complexity.

- How long a blocking erase and a blocking 4-byte program take, and whether UART bytes are lost meanwhile, is check F3. The UART receives by interrupt into a ring, so nothing should be lost; the check proves it with the twin running.
- `prog_word` verifies by reading back and returns an error on a mismatch, which `ring.c` already handles.
- A data-flash access error must not hard-fault the loop; the driver's error return is passed up.
- Blocks 0 and 1 are the state block and are never touched by the ring (`CH_RING_FIRST` = 2).

### 4.6 State block: counters and acknowledged sequence

**Scope [decided].** The state block holds the boot counter, the watchdog-reset counter and the acknowledged log sequence. It does not hold controller state. Restoring the daily profile and the THI-hours was examined and left out: the first unsynced sample after a reset would clear them (section 2), the profile does not fit the block without losing precision, the result could not be checked from `stat` or telemetry, and in REAL on this kit ε and μ are frozen at their defaults anyway. It is later work, and it needs its own design in `core/`.

**Layout [call].** Blocks 0 and 1 each hold one copy of 16 words:

```
word 0       bits 31..16 magic 0xC57A, bits 15..8 layout version (1), bits 7..0 reserved (0)
word 1       generation: +1 on every save
word 2       boot_count
word 3       wdt_count
word 4       acknowledged log sequence
words 5..14  reserved, programmed as 0
word 15      CRC-32 of words 0..14
```

A save erases the older copy's block and programs the 16 words there, CRC last. At boot the copy with a valid magic, version and CRC and the higher generation wins; a half-written copy fails its CRC and the other is used; with none valid, the counters and the acknowledged sequence start at 0. The pure parts (pack, CRC, choose) are `fw/app/stateblk.c`, tested on the PC against `host/link/flash.py`'s flash model, including a power cut after every single word of a save.

**When it is saved [call].**

| Trigger | Why | Wear |
|---|---|---|
| Every boot, after the counters are increased | The counters must be true after the next reset | One erase per boot |
| The node's acknowledged sequence differs from the saved one, at most once per 60 s | So a reset does not offer the whole ring again | A sync pass of many blocks costs one or two saves; in steady use about 7 a day |

That is about 10 erases a day over two blocks against an endurance of at least 100 000 [spec, H]. A stale acknowledged sequence after a reset only causes blocks to be offered again, which the logger ignores.

**`core/` additions [decided]: two small functions in `node.c`, one commit with PC tests, the existing tests unchanged and the SIL comparison re-run.**

| Addition | Contract |
|---|---|
| `uint32_t node_ack(const ch_node_t*)` | The acknowledged sequence the node holds now |
| `void node_restore_ack(ch_node_t*, uint32_t ack)` | Called once, right after `node_init`, before any other call. Sets the acknowledged sequence, limited to `lo − 1 … hi` exactly as an `A;` line is (`core/node.c` L208–211) |

No existing struct or signature changes, so `host/node_ffi.py` and the emulator are untouched; the emulator keeps offering every block after a restart, as it does today.

Thresholds and the other commanded settings are not persisted, although the spec's state-block list names thresholds: P2 4.2 decided that settings start at the defaults after every boot, and that later decision stands [call].

### 4.7 LEDs and switch (`fw/app/leds.c`, `fw/app/button.c`, `fw/port/board_io.c`)

`set_outputs(fan, fog, pattern)` only stores the three values. `leds_step(now_ms)` draws them, from spec 3.4:

| | LED1 (P104) | LED2 (P112) |
|---|---|---|
| Steady | fan on | fog on |
| Slow blink, 1 Hz | — | `CH_PAT_FOG_REFUSED` |
| Fast blink | `CH_PAT_ALERT` with fan on | — |
| Both fast together | `CH_PAT_FAILSAFE` | |
| 100 ms flicker on LED1 | a sample was processed | |

The heartbeat flicker is 100 ms, not the spec's 50 ms, because the loop's time base is 100 ms [call]. With a 100 ms step the spec's 4 Hz blink is drawn as 100 ms on, 100 ms off, which is 5 Hz [call]; the report says "fast blink".

S1 is polled every 100 ms and needs two equal samples to change state. A hold of 2 s cycles the source REAL → SIM → REAL (→ DEMO once it exists) by passing `C;src=sim` or `C;src=real` to `node_on_line`, so the switch needs no `core/` hook and the node publishes `stat` as for any command. The LEDs show the new source for 2 s [spec]: REAL = LED1, SIM = LED2, DEMO = both [call]. A short press does nothing [decided]. "Held at reset starts in DEMO" comes with the DEMO task.

Pure parts are tested on the PC with a fake clock: every pattern combination, and presses of 100 ms, 1.9 s, 2.0 s and 10 s with bounce.

### 4.8 Watchdog (`fw/port/board_io.c`)

- The IWDT starts only from OFS0 [pack]. Period [call]: 2048 counts with divisor 256, the longest the BSP offers: 2048 × 256 / 15 000 Hz = 34.95 s nominal, which is the spec's "about 35 s". The oscillator tolerance in the spec (13.5–16.5 kHz [H]) makes that 32–39 s; check W2 times it.
- The firmware is built in two variants from one source: `ra6e2-0.3` without the watchdog, and `ra6e2-0.3w` whose image carries the OFS0 word with auto-start. The suffix makes the running variant visible in `stat`.
- Until the OFS0 step, the firmware runs without a watchdog, so `C;hang=1` stops the board until it is reset by hand (4.2); the `fw` name in `stat` shows which build is running.
- **Consequences of turning the IWDT on, to be accepted at the YES-GATE:** it runs from every reset from then on. The RAM test programs under `tools/board_tests/` do not refresh it and would be reset after about 35 s unless the counter stops in debug halt (TO CONFIRM, check W1 reads the "IWDT stop control" behaviour first). Turning it off again means writing OFS0 back; whether J-Link rewrites that word freely on this part is TO CONFIRM and is checked **before** the IWDT is enabled, by writing the word back to the value it already has (check W1).
- The boot code reads `RSTSR1.IWDTRF`, reports `CH_RESET_WDT` and increases `wdt_count`, then clears the flag.

### 4.9 DEMO source (last task, cut first)

`fw/app/demo.c` holds a short scenario table (a dry hot hour, a humid hot hour) and yields one sample per 10 s. It needs `core/` to accept `C;src=demo` and to pull samples from a new callback, which changes one existing test (`host/tests/test_node_cmd.py` L20) and adds a node path. **It is designed in its own short note at the time, and only if every check in section 7 has passed.** DEMO is never used for results, and the dashboard needs a banner for source D that does not exist today, which is a PC-side change and therefore a question for the team at that point.

### 4.10 Firmware name

`ra6e2-0.3` (no watchdog) and `ra6e2-0.3w` (watchdog on); probe builds used during bring-up are `ra6e2-p<step>`. All match `[A-Za-z0-9._-]`, at most 23 characters, and begin with `ra6e2-`, which is all the PC side looks at.

### 4.11 USB bridge (only if group M fails)

The same firmware with the AT layer replaced by an RTT transport behind the same outbound queue and the same `node_on_line` call. A new PC script, `tools/fw/rtt_bridge.py`, relays lines between RTT and the broker, publishing with the retain flags the firmware asks for. `host/link/` is untouched. The trace and logger labels stay `HIL: controller on RA6E2, shed simulated`, and the report states that Wi-Fi was not in the loop. `pylink-square` would be installed with `uv pip install`; RTT from Python on this board is TO CONFIRM (one line each way).

---

## 5. Protecting the board

1. **Backup first, read-only.** `tools/fw/backup.sh` saves code flash (`0x00000000`, 256 KB), data flash (`0x08000000`, 4 KB) and the option words at the addresses in section 2 to `build/board_backup/<date>/`, with SHA-256 sums, and reads them twice to see the two reads agree. Data flash reads of erased cells are not stable [pack]; a difference there is noted, not treated as a failure. Whether the factory image can be restored from this backup is TO CONFIRM and is not relied on: the factory firmware is in LOCKUP and is not needed again.
2. **First images write code flash only.** The option-word sections are removed from the file given to J-Link. One consequence [pack]: the HOCO frequency is a field of OFS1_SEC (`BSP_CFG_HOCO_FREQUENCY << BSP_FEATURE_BSP_OFS1_HOCOFRQ_OFFSET`, linker module description L237), so the project's HOCO setting must equal the value read from the board in the backup, or every clock and the UART rate would be off; the tick check F1 proves it. Before any image that contains them is flashed (only the watchdog variant), the plan prints each option word in the image beside the value read from the board; OSIS must be all `FF` in both, and only OFS0 may differ, in the IWDT fields only.
3. **Every flash goes through `tools/fw/flash.sh`**, which prints the file, its size, its SHA-256, the address ranges it will write and the option-word comparison, and stops until a person types yes. The executing agent never passes that answer itself.
4. **DA16600 settings.** Stored settings are changed only by hand and each change is a YES-GATE; the session commands the firmware sends by itself are listed and approved once, at N1 (section 3). Before the first setting is changed, the module's current values are read and saved (`AT+NWMQBR=?`-style queries where they exist, TO CONFIRM per command; and the reply to `AT+SDKVER`). A factory reset of the module is a separate YES-GATE and is only step 1 of the failure ladder.
5. **Data flash.** The first write test uses one block in the ring area (block 63), after a blank check of the whole 4 KB has been saved. It is a YES-GATE.
6. **Stop rule.** If a check fails in a way this document does not name, the plan stops and reports; it does not try a second register value, a second pin or a second command on its own.

---

## 6. Testing

| Layer | What | Where |
|---|---|---|
| 1 | `core/` additions: `node_ack` and `node_restore_ack` with their limits and their effect on the next sync pass, every existing test unchanged, and the unchanged SIL comparison | PC, `make test` |
| 2 | `fw/app/`: AT layer against a scripted module, queue, LED patterns, button, state-block choice under power cuts | PC, `make test` |
| 3 | Build: the image links, the `.map` gives code flash, RAM, stack and heap, each compared with the spec's budget | PC, `make fw` |
| 4 | Probes on the board, one fact each (section 7) | Board, RAM-loaded where the probe fits, otherwise flashed |
| 5 | Acceptance with the unchanged PC side (section 8) | Board and PC |

The emulator stays the reference: any behaviour question is answered by running the same lines against `emu.py`.

---

## 7. Bring-up order and checks

Each step has one pass and one fail outcome. A failed step stops the plan at that step unless the "if it fails" column says otherwise.

| Step | Check | Pass | If it fails | Gate |
|---|---|---|---|---|
| B0 | Backup (section 5.1) | Two reads agree; files saved | Stop | read-only |
| B1 | Create the project in e² studio from "Bare Metal - Minimal" for R7FA6E2BB3CFM with the BGK board, add the stacks from a written list, generate, commit `fw/e2/`. A person does the clicking; the plan gives the list | `fw/e2/ra_gen/` exists and names the stacks | Fall back to approach B's register-level code for the missing driver only, after asking | none |
| B2 | `make fw` builds an empty loop; read the `.map` | Links; flash and RAM figures recorded in `docs/results/` | Cross-check with `e2studio-cli project build` | none |
| M1 | Reset pin: pulse P005 from the RAM console | Module boot text seen on SCI9 | Reset pin stays unknown; the firmware uses `ATZ` only | announced |
| M2 | Save the module's current settings | Replies saved | Note which queries the module rejects | read-only |
| M3 | Join the hotspot and connect to `make broker` by hand, with user name and password, no TLS | `+WFJAP:1`, an address, `+NWMQCL:1`, and the broker log shows the client | Failure ladder, section 3 | **YES-GATE** |
| M4 | Publish a 200-character line with the allowed characters; then one with retain | `mosquitto_sub` shows the exact 200 characters; a subscriber started afterwards receives the retained one with the retain flag | Without retain: section 9, item 1 | **YES-GATE** (first use) |
| M5 | Last-will: set it, connect, cut the module's power | Broker publishes `offline`; a later subscriber sees whether it is retained | The dashboard already treats 30 s without telemetry as offline (P2 4.3); record the result | **YES-GATE** |
| M6 | Timing: 50 publishes of 171 characters back to back, and 500 numbered inbound lines at 5 per second | All 50 arrive in order; all 500 seen by the console with no UART error; reply behaviour after a publish recorded | Slow the queue; the twin's resend covers inbound loss | none |
| M7 | Power-cycle the board with nothing sent | Module rejoins and reconnects by itself, or does not: recorded | Credentials go into an untracked `fw/secrets.h` | none |
| F1 | First flash: probe image with the loop, LEDs alternating, 100 ms tick counted against the PC clock for 10 minutes through J-Link | Flash verifies; 6000 ± 60 ticks (± 1 %) | Read the clock setup; a HOCO trim question stops the plan | **YES-GATE** |
| H1 | Sensor through the FSP driver | Within 1 °C and 5 % RH of the bit-banged test read in the same minute; unplugged gives a fault within 6 s | Try the other I2C peripheral the pins allow, after reading `r_ioport.h`; then the bit-banged reader as the port's driver | **YES-GATE** (flash) |
| N1 | Node online: AT layer, queue, node | Retained `stat` with `fw=ra6e2-p…` on the broker; the dashboard shows `REAL SENSOR · REAL CONTROLLER`; telemetry every 10 s for 10 minutes with `n` increasing by 1 | Compare line by line with `emu.py` | **YES-GATE** (flash; lists the session commands the firmware will send) |
| N2 | Lock-step: the unchanged `host.link.twin` over the 720-sample fixture, CoolHerd controller, `--speed 0` | Trace's first line is `HIL: controller on RA6E2, shed simulated`; zone, fan, fog and reason equal `host.sil.run` in every row for the same seed; differences in the numeric columns counted and listed; round-trip median, 95th percentile and maximum recorded | A differing decision is a finding to report, not to tune away: record the first differing sample and stop | none |
| F2 | Data-flash probe on block 63: blank check, program one word, read back, blank check, erase, blank check | Each step as expected | Stop; the log would be RAM-only | **YES-GATE** |
| F3 | Ring and logger: `persist=1` SIM run of 200 slots at speed, then `logger --verify`; time the erase and program calls | No missing sequence or slot; no twin resend caused by a flash call; durations recorded | Move the flash call to a quiet point in the loop | **YES-GATE** (data flash in use from here) |
| S1 | State block: power-cycle and reset several times | `boot` increases by 1 each time; after a completed sync and a reset, `ack` in `stat` equals the earlier value and no block is resent; a reset in the middle of a save leaves the older copy in use | — | **YES-GATE** (flash) |
| W1 | Read OFS0 from the board; write the same value back; read again | Unchanged, and J-Link reports success | The watchdog is not enabled; the report says the IWDT could not be configured safely | **YES-GATE** |
| W2 | Flash `ra6e2-0.3w`; send `C;hang=1` with the board free-running | Reset after 32–39 s; `BOOT` and `WDT_RESET` events; `wdt` in `stat` up by 1 | Write OFS0 back to stopped | **YES-GATE** |
| M8 | During W2: does the module's session survive the MCU reset? | Recorded either way; the firmware handles both (4.3) | — | none |
| U1 | S1 held 2 s | Source changes, `stat` shows it, LEDs show it for 2 s | — | none |
| D1 | DEMO, only if everything above passed | Its own note | Cut | — |

M1–M7 need no flash and come first because MQTT through the module is the largest unknown. They use the existing RAM console (`tools/board_tests/da16600/`), extended only as far as needed (longer commands than its 62-character limit).

---

## 8. Done means

1. `make test` passes, including every Plan 1 and Plan 2 test unchanged.
2. `make fw` builds both variants; the size report is committed under `docs/results/`.
3. Checks B0–U1 each have a recorded outcome in `docs/results/2026-12-xx-plan3-bringup.md`, pass or fail, with the evidence file named. A failed check is a result, written down as such.
4. With the board running and `make broker`, the unchanged `host.link.twin`, `host.link.logger` and dashboard work against it and show the HIL and REAL SENSOR labels.
5. `git diff` over `host/link/`, `host/sil/`, `host/twin/` and `dashboard/` since 5465858 is empty.

---

## 9. Open points

For the team:

1. **If the module cannot retain a publish (M4).** The twin waits for `stat` when it connects, so an unretained `stat` could leave it waiting. Proposed then: the firmware publishes `stat` again every 10 s through one more small node call. That is a `core/` addition and would be asked for at the time, with the M4 result in hand.
2. **The e² studio step (B1)** needs a person at the e² studio window for about a quarter of an hour, once. The plan gives the list of stacks and properties.
3. **The deadline** is still an assumption.

TO CONFIRM items not tied to a check above:

- Blocking time of `rm_hs400x` in bare metal (found in H1 by timing the loop pass).
- Whether `r_sci_uart`'s default receive handling keeps up at 115200 while a data-flash call blocks (F3).
- HOCO accuracy from the RA6E2 datasheet, for the F1 tolerance.
- UM-WI-003's wording for the retain argument of `AT+NWMQMSG` and `AT+NWMQWILL`; the team has the PDF, this machine does not.

---

## 10. Left to the builder

- Timer choice (AGT or GPT) and interrupt priorities.
- Back-off intervals of the AT state machine, and stack and heap sizes once the `.map` is known.
- The scripted-module test format.
- The stack list for step B1, derived from the module descriptions cited in section 2.
