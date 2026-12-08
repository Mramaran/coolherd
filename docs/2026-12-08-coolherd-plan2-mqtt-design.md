# CoolHerd Plan 2: MQTT link, board node, logger and dashboard — design

Date: 8 December 2026. Status: approved by the team on 8 December 2026, with the five open questions in section 6 left at their proposed defaults. Nothing in this document has been built.

Parent spec: `docs/2026-12-04-coolherd-kit-only-design.md` (section numbers below refer to it). Plan 1 (`docs/superpowers/plans/2026-12-04-coolherd-pc-core-and-twin.md`) is done and is reused, not rewritten.

Labels used here:

- **[decided]** chosen by the team in the brainstorming session of 8 December 2026.
- **[call]** a decision made in this document; change it if you disagree.
- **[found]** read from the repository or observed on this machine on 8 December 2026.
- **TO CONFIRM** not verified; the check is named.

---

## 1. Intent

Run the whole CoolHerd loop over real MQTT on the PC, with a board emulator in the place of the RA6E2, so that when the firmware exists (Plan 3) it replaces the emulator and nothing on the PC changes. The twin, the logger and the dashboard must not be able to tell the emulator from the board except by the firmware name in the `stat` message.

**Goals**

1. All board behaviour that is not hardware access is portable C in `core/`, tested on the PC, and linked unchanged into the firmware.
2. A lock-step twin over MQTT that produces exactly the rows `host/sil/run.py` produces for the same weather, shed, configuration and seed.
3. A logger that receives log blocks, acknowledges them, proves that none is missing, and writes labelled CSV.
4. One static dashboard page over MQTT-over-WebSocket, with alert texts in Tamil, Hindi and English, showing the source (S, R or D) on every panel.
5. Every test runs with no board and without touching the system broker.

**Non-goals for Plan 2**

- Anything under `port/`: UART, AT commands, flash driver, LEDs, switch, watchdog hardware.
- The persisted controller state block (data flash blocks 0 and 1) and `ctl_export` / `ctl_import`. Plan 3 owns them, as Plan 1 already says.
- The on-chip DEMO scenario. `C;src=demo` is rejected until a scenario source exists.
- The forecast-off and fixed-model ablations over MQTT. There is no command for `use_forecast`, and spec section 5 runs ablations in SIL only.
- TLS and the AWS fallback broker.
- History charts built from the 15-minute log. The dashboard shows live telemetry only.
- The USB transport.

**Anti-goals**

- An emulator that behaves differently from what the firmware will do, so that Plan 3 has to change the PC side.
- Any file, panel or figure where emulated or simulated data could be read as measured.
- A test suite that passes only because a broker happened to be running on the developer's machine.

---

## 2. What exists and what was found

- **[found]** `core/` has `ctl_step`, `ctl_set_config`, `proto_parse`, `proto_format_tel`, `proto_format_evt`, `proto_format_log`, `logrec_pack`, `loghdr_pack`. It has no code that applies a parsed command, no source selection, no SIM timeout, no block ring, no acknowledgement handling and no `stat` formatter.
- **[found]** Mosquitto 2.0.22 is installed (`/usr/sbin/mosquitto`, `mosquitto_passwd`), linked against libwebsockets, and runs as a system service bound to 127.0.0.1:1883 with anonymous access and no WebSocket listener.
- **[found]** The project `.venv` has `pytest`, `matplotlib` and `numpy` and no MQTT client. Node v22 is installed.
- **[found]** Worst-case line lengths with the current formatters: telemetry 153 characters, a full log block line 144. Both are above the 64-byte stock buffers [spec 3.3] and far below the module's 2048-byte message limit.
- **[found]** During a sensor fault `ctl_step` reports `z=0`, because the output is cleared before the fail-safe path fills it.
- **[found]** Fault recovery restarts the fog cycle. Observed on the built library at 40 °C / 20 % RH with default configuration: with no faults fog is on for 24 of 120 samples (the 6-on / 24-off cycle); with one invalid sample in every eight it is on for 90 of 120, because each fault cancels the cycle and the next good sample starts a new pulse at once. In cool air (22 °C / 50 %), alternating good and bad samples switches the fan output on and off every sample.

---

## 3. Approaches considered

| | Approach | Trade-off | Outcome |
|---|---|---|---|
| A | Board behaviour as portable C in `core/` (a "node" module and a "ring" module). The Python emulator is a thin MQTT wrapper around it. Plan 3 links the same C and supplies only flash, UART and timers | More C in Plan 2. Behaviour is written and tested once and cannot drift between emulator and firmware | **[decided]** |
| B | Board behaviour in the Python emulator as the reference; Plan 3 re-implements it in C | Faster now. Two implementations of the block ring, command rules and timeouts, kept equal only by replaying traces | Rejected: it moves the risk into the week when the one board is also the bottleneck |
| C | No emulator; mock the MQTT transport in tests and wait for the board | Smallest. Proves nothing about topics, ordering, retained messages or the dashboard until the firmware exists | Rejected: it does not make Plan 3 a drop-in |

Smaller choices:

| Choice | Picked | Rejected, and why |
|---|---|---|
| Python MQTT client | `paho-mqtt`, installed with `uv pip install` **[decided]** | A hand-written MQTT 3.1.1 client: a second protocol implementation to test |
| Browser MQTT client | One `mqtt.js` browser bundle committed under `dashboard/vendor/` with its version and SHA-256 **[decided]** | A CDN link: the demo network has no internet. A hand-written client: same reason as above |
| Broker in tests | A private `mosquitto` process per test session on a free port, with a temporary configuration and password file **[call]** | The system service: tests would depend on machine state and would write to a shared broker. An embedded Python broker: a second broker implementation whose behaviour is not the demo's |
| Telemetry format | Two fields added at the end, `g=` and `ev=` **[decided]** | Leaving it as in the spec: the equivalence check would have to skip two columns, and events would depend on no `evt` message ever being lost |
| First time sync | Reset the clock-indexed state only, keep ε, μ, zone and pulse **[decided]** | Full reset: drops learned values. No reset: daily profile out of phase and a possible advisory dated January 1970 |

---

## 4. Design

### 4.1 Parts

```
core/ring.c      62-block log ring over a storage interface (read, program word, erase block, blank check)
core/node.c      the board's behaviour: commands, source, timeouts, time, sync, what to publish
host/link/       PC only
  mqtt.py        connection settings, topic names, thin paho wrapper
  broker.py      write a Mosquitto configuration and password file; start and stop a private broker
  emu.py         board emulator: paho + node.c through ctypes + a flash model in RAM or in a file
  twin.py        lock-step twin over MQTT; reuses host/sil/run.py for the shed and the rows
  logger.py      block store, acknowledgement, continuity checks, time sync, CSV
dashboard/       static page: index.html, app.js, proto.js, strings.json, vendor/mqtt.min.js
```

`node.c` and `ring.c` obey Plan 1's Global Constraints for `core/`: no OS or hardware headers, no `malloc`, single precision, integers across the boundary.

### 4.2 The node (`core/node.c`) [call]

The node is driven by the calls below and talks to the outside through a table of callbacks. It never blocks and never reads a clock itself. A fifth call, `node_on_disconnect(node)`, only tells it the MQTT session is down, so that no log block is sent into nothing. `node_init` also takes `now_ms`, the start of the device clock.

| Call | When | Does |
|---|---|---|
| `node_init(node, io, boot)` | boot | scans the ring for the highest block sequence, source = REAL, outputs in fail-safe (fans on), queues `BOOT` (and `WDT_RESET` if that was the cause). `boot` carries the reset cause and the boot and watchdog-reset counters; the caller owns them (the emulator keeps them beside its flash file, Plan 3 reads them from the state block) |
| `node_on_connect(node, now_ms)` | MQTT session up | publishes `stat` and `online`, starts a log sync pass |
| `node_on_line(node, line, now_ms)` | a payload arrived on `<u>/ch/in` | parses with `proto_parse`, then handles a sample, a command or an acknowledgement |
| `node_tick(node, now_ms)` | every 100 ms of wall-clock time | REAL 10 s tick, SIM timeout, sync pacing and resend |

Callbacks supplied by the emulator now and by `port/` later: `publish(topic_id, line, retain)`, `read_real(&t_c, &rh_c) -> ok`, `set_outputs(fan, fog, pattern)`, `hang()`, and the four storage operations used by `ring.c`.

`pattern` in `set_outputs` is a bit mask (fog refused, alert, fail-safe), because LED1 and LED2 can each carry a blink pattern at the same time [spec 3.4]. A sample that arrives while the source is not SIM is ignored and counted in `rej`.

**Calling contract** [call]. The node is not re-entrant: all four calls come from one task. On the board that is the control task; the comms task hands received lines to it through the downlink queue, as spec 3.3 already has it. `publish` must return at once: it queues the line or reports that the queue is full, and never waits for the network. A dropped telemetry or event line is acceptable (the twin resends its sample); log blocks are covered by the acknowledgement.

**Settings** [call]. `ctl`, `thr`, `delta`, `learn` and `persist` are held in RAM, start at the defaults after every boot, and survive a source change, a SIM timeout and `reset=1`. `stat` shows the commanded `learn`; the node passes `learn = 0` to the controller whenever the source is REAL and the commanded value again when it is not.

**One controller state** [call]. The spec says both that controller state is "kept per source" and that it is reset "automatically on every `C;src=` or `C;ctl=` change". The second sentence makes the first unobservable, so the node holds one `ch_state_t` and resets it on every source change, whatever caused it (command, SIM timeout, and in Plan 3 the switch). This also saves 1 KB of RAM. See open question 1.

**Samples in SIM.** A sample with the same `n` and `t` as the last one processed is a duplicate: the controller is not stepped again and the stored telemetry line is published again. Any other sample is processed. After `C;reset=1` there is no "last sample". This is what makes the twin's resend safe.

**Commands.** A `C;` line is applied as a whole or not at all. Order inside one line [call]: `src`, `ctl`, `thr`, `delta`, `learn`, `persist`, `time`, then `reset`, then `sync`, `fault`, `hang`. After every `C;` line, accepted or rejected, the node publishes `stat`; a rejected line increments the `rej` counter in it. That is how a sender learns the outcome, with no new event code.

**[found]** `proto_parse` accepts `reset=0`, `sync=0` and `hang=0` and reports them exactly like `=1`, because it keeps only the "present" bit. Plan 2 changes the parser so these three keys accept only `1`; `0` makes the line malformed [call].

| Key | Accepted when | Effect |
|---|---|---|
| `src` | `sim` or `real`; `demo` is rejected in Plan 2 | change source, reset controller state |
| `ctl` | any of the four | `ctl_set_config`, which resets state on a change |
| `thr=a:b:c` | each 50…110, strictly ascending, neighbours at least 2 apart [call] | thresholds. The gap of 2 keeps the ±1 hysteresis bands from overlapping; 50…110 is inside the log record's THI coding range |
| `delta=d` | 0…100 tenths, that is 0.0…10.0 THI [call] | sets `delta_d` only. `delta_max_d` keeps its default of 10 |
| `learn`, `persist` | 0 or 1 | as the spec says |
| `time=e` | e ≥ 1 600 000 000 [call] | sets the device clock and `ts=1`. The first one after boot also performs the first-sync reset (4.4), but only if the source is REAL at that moment |
| `reset=1` | always | `ctl_init` with the current configuration; forgets the last sample |
| `sync=1` | always | closes the open log block if it holds at least one record, then starts a sync pass |
| `fault=sensor` | always | the next 6 samples are treated as invalid, then it clears by itself [call]. See open question 2 |
| `hang=1` | always | calls `hang()`. On the board that stops the watchdog refresh; in the emulator it simulates the reset (4.6) |

**REAL source.** Every 10 s of wall-clock time the node calls `read_real` and steps the controller. A failed read is an invalid sample. Learning is forced off in REAL [spec 3.3].

**SIM timeout.** In SIM, 30 s of wall-clock time without a sample publishes `SIM_TIMEOUT`, switches the source to REAL and publishes `stat`.

**Events.** `ZONE`, `FOG_BLOCKED`, `HEAT_SEVERE`, `SENSOR_FAULT`, `FAILSAFE_ON`, `NIGHT_NO_RECOVERY` and `YIELD_ADVISORY` are published from the controller's event bits, before the telemetry line of the same sample. `BOOT`, `WDT_RESET`, `SIM_TIMEOUT` and `SYNC_DONE` come from the node.

**Advisory date** [call]. The controller reports the expected date of a yield drop as a local day index (`advisory_day`), and the spec's `evt` line has no field for it. The `YIELD_ADVISORY` line alone gets one more field at the end, `day=<index>` (days since 1 January 1970 in the configured time zone); every other event line is unchanged. This is a second small amendment to spec 3.3, made in the same way as the telemetry one.

### 4.3 Topics and payloads

Unchanged from spec 3.3 except where stated. `<u>` is the MQTT user name. QoS 0 everywhere [call]; loss is handled by the lock-step resend and by the block acknowledgement.

**Telemetry, amended [decided].** Two fields are added at the end:

```
n=4320;t=1651386600;src=S;ctl=C;T=3300;H=8000;thi=877;tw=3001;thp=869;fc=881;z=3;fan=1;fog=0;why=2;eps=61;mu=140;flt=0;g=8;ev=2
```

`g` is the predicted gain in tenths of a THI point (`gain_d`), `ev` is the event bit mask of that sample in decimal. Worst-case length becomes 171 characters. The longest outbound line is `stat` at 200 characters, so Plan 3 must give the publish buffer at least 224 bytes (`CH_OUT_MAX`). The spec's section 3.3 gets a dated amendment note in the same commit that changes the formatter.

**Zone during a fault [call].** A fail-safe sample reports the zone the controller was in before the fault, not 0. Fan, fog, `why=5` and `flt=1` are unchanged. This is a telemetry correction; it does not alter any decision, and SIL results are unaffected because SIL never feeds invalid samples.

**Status, defined here [call]** (the spec lists only its contents). Published retained on `<u>/ch/stat`:

```
fw=emu-0.2;src=S;ctl=C;thr=72:78:84;delta=10;learn=1;persist=0;ts=1;eps=50;mu=100;boot=3;wdt=0;rej=0;lo=981;hi=1042;ack=1040
```

`ts` is 1 once time is synced. `lo` and `hi` are the oldest and newest closed block sequence numbers in the ring (both 0 when it is empty). `fw` begins with `emu-` for the emulator and with `ra6e2-` for the firmware; nothing else distinguishes them.

**Presence [call].** At connect the node publishes `online`, retained, on `<u>/ch/lwt`; the last-will message is `offline`, retained. Whether the DA16600 sets the retain flag on a last-will is TO CONFIRM in Plan 3, so the dashboard also treats 30 s without telemetry as offline and does not rely on it.

**Character rule.** Every outbound line matches `^[A-Za-z0-9=;:._-]+$`. A test formats worst-case values for every line type and checks the rule and the lengths.

### 4.4 Time and the first sync [decided]

Until a `C;time=` arrives, REAL-mode samples carry seconds since boot and log blocks have the "synced" bit clear. On the first `C;time=` a new `core/` function clears the forecast window, the daily profile and all welfare counters, and keeps ε, μ, the zone and the running pulse. No advisory is raised for the unsynced period, and the log starts a new block with the synced bit set. Any later `C;time=` only moves the clock; a jump goes through the controller's existing discontinuity rule. In SIM, sample time comes from the samples and is always "synced". A `C;time=` that arrives while the source is SIM sets the device clock for later and resets nothing, so it cannot disturb a run; the switch back to REAL resets the controller state anyway.

### 4.5 Log ring and sync (`core/ring.c`) [call]

The ring is the spec's layout: blocks 2…63 of a 64 × 64-byte store, an 8-byte header and 14 four-byte records per block. It is written against flash semantics from the start: a word is programmed once, only after a blank check; a block is erased whole; the write position is found by blank check, never by reading. The emulator's flash model raises an error if a non-blank word is programmed, so a ring bug shows up on the PC.

- A new block is started when the open one is full, when the next slot number is not the previous one plus one, when the source changes, and when time first becomes synced [spec 3.3].
- In SIM, records go to the ring only when `persist=1` [spec 3.3]. In REAL they always do.
- At boot the ring is scanned for the highest sequence number and writing continues after it.
- A sync pass publishes every closed block above the acknowledged sequence, oldest first, one per tick, always with 14 record words (a blank position is sent as `FFFFFFFF`). When the acknowledgement reaches `hi`, the node publishes `SYNC_DONE`.
- A pass is started by: the MQTT session coming up, `C;sync=1`, a block closing while connected, and any `A;` that leaves the acknowledged sequence below `hi`.
- If no acknowledgement covering the blocks sent arrives within 5 s of wall-clock time, the pass is repeated from the acknowledged sequence plus one, at most 3 times. Then the node stops sending until the next start condition, so a broker with no logger attached is not flooded.
- `A;<seq>` is taken as what the logger holds, in either direction, limited to `lo − 1 … hi`. A logger that lost its files can therefore ask for everything again with `A;0`.
- The acknowledged sequence lives in RAM in Plan 2. After a reset the node offers every closed block again, which is harmless because the logger stores by sequence.

### 4.6 Board emulator (`host/link/emu.py`)

A paho client around `node.c`. It owns the "flash" (4096 bytes plus a blank map, in RAM or in a file given with `--flash`, so that stopping and starting the emulator is a power cycle), feeds received payloads to `node_on_line`, and calls `node_tick` every 100 ms with a monotonic clock. `hang()` makes it stop calling the node, so nothing is published, while the MQTT connection stays open: on the board the session lives in the DA16600 [spec 3.1], so a hung MCU does not by itself trigger the last-will. After `--wdt-s` seconds (default 35) the emulator re-initialises the node with reset cause "watchdog" on the same flash and reports the session as up again, which gives `BOOT`, `WDT_RESET` and a fresh `stat`. Whether the real module drops and re-opens its session when the MCU resets is TO CONFIRM in Plan 3; no test in Plan 2 expects `offline` after a hang.

**The emulator has no sensor** [call]. In REAL it reports a sensor fault and stays in fail-safe, which is the truthful behaviour and also exercises the "SIM timeout, REAL also bad" path. A bench value can be given with `--real T:H` for rehearsing the REAL-mode dashboard and the logger's time sync; it is constant, comes from the command line, and everything downstream still shows the emulator label.

Tests of commands, timeouts, the ring and sync call `node.c` through ctypes with a fake clock and capture the published lines. They need no broker and no waiting.

### 4.7 Lock-step twin (`host/link/twin.py`)

`host/sil/run.py` gains one optional argument: the function that turns a sample into controller outputs. The default is the in-process `Controller`, so existing behaviour and tests are unchanged. The MQTT twin passes a function that publishes the sample and waits for the telemetry line. The shed, the sensor model, the weather and the row layout are therefore the same code in both loops.

1. Connect, wait for `stat`. Publish one `C;` line with `src=sim`, `ctl`, `thr`, `delta`, `learn`, `persist` (0 unless `--persist` is given) and `reset=1`. Wait for the next `stat` and check that every field is what was asked and that `rej` did not rise; otherwise stop with an error.
2. For each `n`: publish `S;n;t;T;H`; wait for a telemetry line with that `n`. Lines with any other `n` are ignored.
3. If none arrives within 2 s of wall-clock time, publish the same sample again, up to 5 times; then stop with an error. The trace written so far is kept and its first line says it is incomplete.
4. If a telemetry or `stat` message shows a source other than S, stop with an error naming `SIM_TIMEOUT`.
5. Pacing: `--speed k` waits until `10/k` s of wall-clock time have passed since the previous sample was published, or until the reply arrives, whichever is later. `--speed 0` means no pacing. The twin prints the round-trip time (median, 95th percentile, maximum) and the number of resends at the end; that is the measurement spec risk 6 asks for, ready for the board.

**Label.** The trace file's first line is chosen from the `fw` field: `SIL: same C source on PC, shed simulated` for `emu-`, `HIL: controller on RA6E2, shed simulated` for `ra6e2-`. An unknown prefix stops the run.

**Equivalence test.** For each of the four controllers, the MQTT loop (private broker, emulator in the test process, `--speed 0`) over the 720-sample weather fixture gives a row list equal to `sil.run` with the same seed, every field. A second test makes the emulator drop a chosen sample and a chosen telemetry line and requires the same equality, which is the answer to spec risk 9.

### 4.8 Logger (`host/link/logger.py`)

- Subscribes to `log`, `stat` and `evt`. Stores each block by sequence number; a repeated block with identical content is ignored, one with different content is an error that is reported and not stored.
- After every block it publishes `A;<s>` on `<u>/ch/in`, where `s` is the highest sequence it holds with no gap below it. Blocks below the node's `lo` can no longer be sent; the logger records them as "overwritten on the device" and counts from `lo`.
- When a `stat` message shows `src=R` and `ts=0` it publishes `C;time=<now>`.
- Output, under `results/log/<u>/`: `blocks.csv` (sequence, header, record words as received) and `records.csv` (one row per written record: sequence, slot, slot start time when synced, synced, source S or R, mean THI, maximum THI, mean RH, fan minutes, fog pulses, fault). The first line of each is the label chosen as in 4.7.
- `--verify` reports missing block sequences and, between two given slots, missing slot numbers. This is the "no lost records" check of spec section 5.

### 4.9 Dashboard (`dashboard/`)

One static page, plain HTML, CSS and JavaScript, no build step, no framework [call]. It is served with `python -m http.server` from `dashboard/` and connects to the broker's WebSocket listener (port 9001). Broker host, user name and password are typed into a connection form on first open and kept for the browser session only; nothing secret is in the repository.

```
┌───────────────────────────────────────────────────────────────────────┐
│ SIMULATED SHED · CONTROLLER EMULATED ON PC          online  ta│hi│en   │
├──────────────────┬──────────────────┬─────────────────────────────────┤
│ Air          [S] │ Decision     [S] │ Alerts                      [S] │
│ 33.0 °C  80 %    │ Zone 3   Fan ON  │ 13:10 கடும் வெப்ப அழுத்தம் …      │
│ THI 87.7         │ Fog REFUSED      │ 13:10 Fog blocked: gain 0.8     │
│ Wet bulb 30.0 °C │ gain 0.8 < 1.0   │ (draft translation)             │
├──────────────────┴──────────────────┴─────────────────────────────────┤
│ THI now, predicted after fog, 30-min forecast; fan and fog bars   [S] │
├───────────────────────────────────────────────────────────────────────┤
│ Controller: CoolHerd   ε 0.61   μ 1.40   thresholds 72/78/84   Δ 1.0  │
└───────────────────────────────────────────────────────────────────────┘
```

- The banner is chosen from `fw` and `src`: `SIMULATED SHED · CONTROLLER EMULATED ON PC` (emulator, S), `SIMULATED SHED · REAL CONTROLLER` (board, S), `REAL SENSOR · REAL CONTROLLER` (board, R), `EMULATOR · NO SENSOR` (emulator, R). Every panel carries the source letter of the message it last drew, and a panel whose data is older than 30 s is greyed.
- `proto.js` holds the pure functions (parse a line, map `why` and event codes, choose the banner). They are tested with `node --test`, run from `make test`.
- `strings.json` holds every alert and label text keyed by code, in `en`, `ta` and `hi`. The Tamil and Hindi entries are drafts: the file marks each language `reviewed: false`, and the page prints "draft translation" beside any text from an unreviewed language. A test checks that every event code and every `why` value has all three texts. The texts become final only when a native reader on the team sets the flag.
- The page is read-only by default. Opening it with `?controls=1` adds a strip of buttons for the demo (source, controller, `fault=sensor`, `sync=1`) [call].
- The chart is drawn on a canvas by the page itself; no chart library is added.

### 4.10 Broker

`host/link/broker.py` writes a Mosquitto configuration (a TCP listener, a WebSocket listener, `allow_anonymous false`, a password file made with `mosquitto_passwd`) into a directory and can start a private broker from it.

- **Tests:** a session fixture starts one on two free ports with a random password and stops it at the end. If `mosquitto` is not installed the broker tests fail with a message naming the package, unless `COOLHERD_NO_BROKER=1` is set, in which case they are skipped and say so.
- **Demo:** `make broker` starts one on 1883 and 9001 on all interfaces with the user name and password from the environment. The system service already holds 127.0.0.1:1883, so it must be stopped first with `sudo systemctl stop mosquitto`; the plan states this as a step for a person and never runs it.

### 4.11 Deferred items from Plan 1, and where they land

| Item | Outcome |
|---|---|
| First time sync | 4.4 |
| Validation of `thr` and `delta` | 4.2 command table, in `node.c` |
| Zone in telemetry during a sensor fault | 4.3, a small change in `ctl.c` |
| Relay chatter after a fail-safe | Not changed in Plan 2. A test pins the behaviour described in section 2 as it is today, with a comment saying it is a known limitation, and the design states it here. See open question 3 |
| Payload risk 4 | 4.3 character rule and length test; 224-byte buffer requirement for Plan 3 |

---

## 5. What Plan 3 gets from this

- `core/node.c` and `core/ring.c` to link as they are, with the callback table as the whole porting surface.
- Buffer sizes: `stat` up to 200 characters, telemetry 171, log line 144; one 224-byte outbound buffer covers all. Inbound line limit 159.
- A twin, logger and dashboard that already speak to a broker with a user name and password on 1883, with the HIL label switched on by the firmware's `fw=ra6e2-` prefix.
- Still to be proved on the board, none of it assumed here: MQTT through the DA16600 at all, retained publishes and the retained last-will, QoS, the 100 ms tick, and whether a 171-character publish passes the AT interface.

---

## 6. Open questions for you

1. **One controller state, reset on every source change** (4.2). The alternative is three states, one per source, so that REAL keeps its daily profile across a SIM demo. That costs 1 KB of RAM and contradicts the spec's "reset on every `C;src=`" sentence. Keep one?
2. **`C;fault=sensor` lasts 6 samples and clears by itself** (4.2). The parser has no way to end a fault. The alternative is a new value, `fault=none`, and a fault that lasts until it is sent. Which do you want for the demo?
3. **Fault recovery bypasses the fog off-phase** (section 2). With one bad sample in eight, fog is on 75 % of the time instead of 20 %. Plan 2 only records this. Fixing it means changing `fogctl.c` so a fault pauses the cycle instead of cancelling it, which is a controller change and would be done as its own labelled commit, with the SIL comparison re-run to show the results did not move. Do you want that fix scheduled, and in which plan?
4. **Label for REAL-source logs from the real board.** `HIL: controller on RA6E2, shed simulated` is wrong for them, because nothing is simulated, and the rule is that nothing is called measured. Plan 2 cannot produce such a file, but the logger needs the text before Plan 4. Proposed: `REAL SENSOR: HS4001 on RA6E2, no shed attached`.
5. **Native-speaker check.** Who on the team reviews the Tamil and Hindi texts, so the plan can name the step?
