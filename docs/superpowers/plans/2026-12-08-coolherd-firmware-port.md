# CoolHerd Plan 3: Firmware Port to the BGK-RA6E2 — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Run the tested `core/` on the BGK-RA6E2 as `fw=ra6e2-…`, with every board fact proven by a recorded check, so the unchanged twin, logger and dashboard work against the board.

**Architecture:** FSP 6.6.0 drivers, no RTOS, one superloop with a 100 ms tick. Portable application code in `fw/app/` (AT layer, queue, LEDs, button, state block) is tested on the PC; `fw/port/` is the only code that includes FSP headers. The DA16600 is driven by our own non-blocking AT state machine.

**Tech Stack:** C11, `arm-none-eabi-gcc` 14.2.1, FSP 6.6.0 (project generated once in e² studio 2026-10.1), SEGGER J-Link V10.10a (`JLinkExe`, device `R7FA6E2BB`), Python 3 with `pytest` and `ctypes`, Mosquitto 2.0.22.

**Spec:** `docs/2026-12-08-coolherd-plan3-firmware-design.md` ("the design"; section numbers below refer to it). Its parents: `docs/2026-12-04-coolherd-kit-only-design.md` and `docs/2026-12-08-coolherd-plan2-mqtt-design.md`. Read the design in full before Task 1.

## Global Constraints

- **One board.** A step marked **YES-GATE** writes code flash, data flash or an option word, or changes a stored DA16600 setting. Stop before it, show the person what will be written, and wait for their yes in the conversation. A yes covers that one step. Never answer the prompt of `tools/fw/flash.sh` yourself.
- **Stop rule.** If a check fails in a way this plan does not name, stop and report. Do not try a second register value, pin or AT command on your own.
- **No invented values.** Every register value, pin, AT command, period and size comes from the design's section 2, from a file cited there, or from an entry in `docs/results/2026-12-plan3-bringup.md` written by an earlier task. Anything else is marked TO CONFIRM with its check and is not used until confirmed.
- **Never called measured.** Results are "recorded", "observed" or "timed". The four labels are used verbatim: `SIL: same C source on PC, shed simulated`, `HIL: controller on RA6E2, shed simulated`, `REAL SENSOR: HS4001 on RA6E2, no shed attached`, `EMULATOR: no sensor, value from the command line`.
- **Untouched paths.** No change under `host/link/`, `host/sil/`, `host/twin/`, `dashboard/`. In `core/` only Task 3's two functions are added; `fogctl.c` is never edited. No existing struct or function signature changes. If a task seems to need more, stop and ask.
- **Shared working tree.** Other sessions work in this checkout. Never `git add -A`, `git add .` or `git commit -a`; stage only the files named in the task, by path. Never stash, checkout, switch or rebase. Put this rule in every subagent brief.
- **Hooks.** The repository's hooks block the first Bash call and the first write of each new file until a few facts are stated. State them and retry; never disable the hooks.
- **No sudo.** If a step needs it, give the person the exact command.
- **Broker.** `make broker` needs the system Mosquitto stopped by the person (`sudo systemctl stop mosquitto`) and the two AppArmor rules of `host/link/README.md` section 3, which are already in place on this machine. Set `COOLHERD_MQTT_USER` and `COOLHERD_MQTT_PASS` in every terminal.
- **`fw/app/` rules** (same as `core/`): no OS or hardware headers, no `malloc`, integers across the boundary, compiled with the root Makefile's `CFLAGS`.
- **Firmware names:** `ra6e2-0.3`, `ra6e2-0.3w` (watchdog on), `ra6e2-p<step>` for probe builds. Lines are at most `CH_OUT_MAX` − 1 = 223 characters outbound and `CH_LINE_MAX` − 1 = 159 inbound.
- **Results file.** Every board check appends a section to `docs/results/2026-12-plan3-bringup.md`: check id, date, what was done, what was observed, PASS or FAIL, the evidence file under `build/` (and its SHA-256), and the gate that was given. A failed check is written down as a result.
- **Deadline** is assumed to be 21 December 2026 and is not confirmed. If time runs out, cut Task 15 first.

## Review Focus

1. **The module answers differently from the recordings** (extra unsolicited lines, a reply split across UART reads, an `ERROR` where `OK` was expected): the AT layer must retry and never stall the loop. Tests in Task 5.
2. **Power lost in the middle of a state-block save or a ring write:** the next boot must come up with the older copy and a consistent ring. Tests in Task 7; on the board in Task 12 Step 6 and Task 13.
3. **The broker or the access point disappears for a long time and returns:** control continues, the queue does not leak, the session comes back by itself, the log syncs. Tests in Task 5; on the board in Task 11 Step 8.
4. **An inbound line that is too long, empty, or contains commas:** dropped and counted, the next line still parses. Tests in Task 5.
5. **S1 held at power-on, or bouncing:** no source change at boot; one change per 2 s hold. Tests in Task 6.

---

## File map

```
core/node.c, core/include/coolherd.h      Task 3: node_ack, node_restore_ack
host/fw_ffi.py                            ctypes bindings for the two node calls and for build/libchfw.so
host/tests/conftest.py                    Task 4: also builds build/libchfw.so
host/tests/test_node_restore.py           Task 3
host/tests/test_fw_outq.py, test_fw_at.py, test_fw_leds.py, test_fw_button.py, test_fw_stateblk.py
host/tests/fake_module.py                 scripted DA16600 for the AT tests
host/tests/fixtures/da16600/              replies recorded on the board in Task 2
Makefile                                  new targets: fwlib, fw; `lib` and `test` recipes otherwise unchanged
fw/app/{outq,at,leds,button,stateblk}.{c,h}
fw/port/{main_loop,tick,uart,sensor,store,board_io}.c, fw/port/port.h
fw/e2/                                    generated e² studio project (Task 8)
fw/Makefile, fw/local.mk.example          fw/local.mk is untracked (add to .gitignore)
tools/fw/{backup.sh,flash.sh,srec_ranges.py,read_sym.py,compare_hil.py}
tools/board_tests/da16600/                Task 2: longer console commands, P005 pulse
docs/results/2026-12-plan3-bringup.md     the record of every check
```

---

### Task 1: Read-only backup of the board (check B0)

**Files:**
- Create: `tools/fw/backup.sh`, `docs/results/2026-12-plan3-bringup.md`

**Interfaces:**
- Produces: `build/board_backup/<YYYY-MM-DD>/{code.bin,data.bin,option_words.txt,SHA256SUMS}`; later tasks read `option_words.txt` (lines `<name> <address> <hex words>`).

- [ ] **Step 1: Write `tools/fw/backup.sh`.** It runs `JLinkExe -NoGui 1 -device R7FA6E2BB -if SWD -speed 4000 -autoconnect 1 -CommandFile <file>` (the invocation `tools/board_tests/da16600/run.sh` uses) with a command file that only halts and reads: `savebin <dir>/code.bin 0x0 0x40000`, `savebin <dir>/data.bin 0x08000000 0x1000`, and `mem32` for the option words at the design's section 2 addresses: OFS0 `0x0100A100` 1 word, OSIS `0x0100A120` 4 words, OFS1_SEC `0x0100A200` 1, BPS_SEC `0x0100A240` 1, PBPS_SEC `0x0100A260` 1. It contains no `loadfile`, `loadbin`, `erase`, `w1`, `w2`, `w4` or `wreg`; the script greps its own command file for those words and aborts if one is present. It runs the read twice into `a/` and `b/`, compares, and writes `SHA256SUMS`.
- [ ] **Step 2: Run it.** Expected: `code.bin` is 262144 bytes and identical in both reads; the five option-word lines are identical in both reads. `data.bin` may differ between reads (erased data flash does not read as a fixed value): note it, do not fail.
- [ ] **Step 3: Decode and record.** In the results file write section B0 with: the raw option words; OFS0 bit 1 (1 = IWDT stopped, per `r_iwdt.c` L33 and the linker module description L8–10); whether OSIS is all `FF`; and the OFS1_SEC HOCO fields: bit 8 (HOCO oscillation after reset) and the HOCO frequency field starting at bit 9 (`bsp_feature.h` L106), decoded with the frequency options listed in `MCU/.module_descriptions/Renesas##BSP##ra6e2##linker####6.6.0.xml` and the BSP clock module description. **The project's HOCO frequency in Task 8 must equal this value, because the option words are not flashed.** If the field cannot be decoded from the pack files, mark it TO CONFIRM and say so in the report.
- [ ] **Step 4: Commit** `tools/fw/backup.sh` and `docs/results/2026-12-plan3-bringup.md` by path. `build/` is ignored and stays local; tell the person where the backup is and ask them to copy it somewhere off this machine.

### Task 2: MQTT through the DA16600 by hand (checks M1–M7)

No flash is written. The RAM console is used: `tools/board_tests/da16600/run.sh`, then `at_console.py`.

**Files:**
- Modify: `tools/board_tests/da16600/main.c` (command buffer 64 → 320 bytes; the 1024-byte reply buffer becomes a ring with a write index the host can follow; a host-settable `pulse_flag` that drives P005 low for 20 ms then high, with P005 made an output only when the flag is first used), `tools/board_tests/da16600/at_console.py` (offsets, the 62-character limit → 318, a `--pulse` option, a `--save <file>` option that writes the raw reply bytes)
- Create: `host/tests/fixtures/da16600/*.txt` (raw replies), results sections M1–M7

**Interfaces:**
- Produces: the section **"Commands proven"** in the results file: a table of every AT command the firmware may use, each with the exact bytes sent, the exact reply, the time to the reply, and the fixture file. Task 5 uses only commands in this table.

Pin address for P005: the PFS register is at `0x40080800 + 0x40·port + 4·pin`, as `main.c` already uses for P109 and P110 (`0x40080864`, `0x40080868`), so P005 is `0x40080814`; write protection as `main.c` already does. The output-level and direction bits of a PFS register are read from `R7FA6E2BB.h` before they are used; quote the lines in the results file.

- [ ] **Step 1: Extend the console** as listed, rebuild, run `run.sh`; expected: stage "OK received" as before. Commit the two tool files by path.
- [ ] **Step 2 (M2, read-only): save the module's state.** Send `AT+SDKVER`, `AT+WFMODE=?`, `AT+NWIP=?`, `AT+NWMQCL=?`, `AT+NWMQBR=?`, `AT+NWMQTS=?`, each with `--save`. A query the module rejects is recorded as rejected. PASS when the replies are saved.
- [ ] **Step 3 (M1, announce first): reset pin.** Tell the person: "pulsing P005, the board pack's PMOD1_RESET". Run `at_console.py --pulse`. PASS: boot text or a fresh `OK` to `ATZ` within 5 s, and the module answered nothing while P005 was low. FAIL: no change; record "reset pin not confirmed"; the firmware then uses `ATZ` only.
- [ ] **Step 4 (M3, YES-GATE): join and connect.** The person starts `make broker` on this PC on the hotspot and gives the SSID, the passphrase and the PC's address. Show them the exact command list first: `AT+WFMODE=0`, `AT+WFJAP=<ssid>,3,1,<passphrase>`, `AT+NWDHC=1`, `AT+NWIP=?`, `AT+NWMQV311=1`, `AT+NWMQBR=<pc address>,1883`, `AT+NWMQLI=<user>,<password>`, `AT+NWMQTLS=0`, `AT+NWMQCID=coolherd-ra6e2`, `AT+NWMQTS=1,<user>/ch/in`, `AT+NWMQCL=1`, then `AT+NWMQCL=?` once a second for up to 20 s (all from the design's section 2). Never write the passphrase or the password into a file, a commit or the results file; fixtures have them replaced by `<redacted>`. PASS: `+WFJAP:1`, an address, `+NWMQCL:1`, and the broker's output shows the client connecting. FAIL: stop; the failure ladder (design section 3) is a decision for the person.
- [ ] **Step 5 (M4): publish.** In another terminal: `mosquitto_sub -h 127.0.0.1 -u "$COOLHERD_MQTT_USER" -P "$COOLHERD_MQTT_PASS" -t "$COOLHERD_MQTT_USER/ch/#" -v`. Send `AT+NWMQMSG=<200 characters from [A-Za-z0-9=;:._-]>,<user>/ch/stat`. PASS: the subscriber prints the same 200 characters. Then the retain form: ask the person to read the `AT+NWMQMSG` and `AT+NWMQWILL` entries of UM-WI-003 and give the exact syntax of any retain argument (this machine does not have the manual). Send it; start a second `mosquitto_sub -v --retained-only`. PASS (retain): the late subscriber receives the line. If the manual has no retain argument or the late subscriber gets nothing: record "module cannot retain", and stop for the person's decision on design section 9 item 1 before Task 11.
- [ ] **Step 6 (M5, YES-GATE): last-will.** `AT+NWMQCL=0`, `AT+NWMQWILL=<user>/ch/lwt,offline,0` (plus the retain argument if Step 5 found one), `AT+NWMQCL=1`. The person unplugs the board's USB. PASS: the subscriber shows `offline` on `<user>/ch/lwt` within twice the keep-alive; record whether a late subscriber sees it retained.
- [ ] **Step 7 (M7): persistence.** After the board is powered again, run `run.sh` and send nothing but `AT+NWIP=?` and `AT+NWMQCL=?` every 2 s for 60 s. Record: does the module rejoin the hotspot by itself; does it reconnect MQTT by itself; are broker, login, subscription and will still set (the `=?` queries of Step 2). The outcome decides Task 5's `AT_ST_MQTT_CFG` state: only commands whose settings did **not** persist are sent by the firmware at boot. If the Wi-Fi profile or the login did not persist, stop for the person: the fallback is an untracked `fw/secrets.h` (design section 3).
- [ ] **Step 8 (M6): timing.** Publish 50 lines of 171 characters numbered 0–49 back to back from the console (one command per reply or per 300 ms); PASS: the subscriber has all 50 in order. From the PC: `mosquitto_pub` 500 numbered `S;…` lines to `<user>/ch/in` at 5 per second; PASS: the console's ring shows 500 `+NWMQMSG:` lines and `uart errors 0`. Record whether a publish is answered by `OK`, by nothing, or by something else, and the time.
- [ ] **Step 9: Write "Commands proven"** and sections M1–M7, copy the redacted replies into `host/tests/fixtures/da16600/`, and commit the fixtures and the results file by path.

### Task 3: `core/` — the acknowledged sequence can be read and restored

**Files:**
- Modify: `core/node.c`, `core/include/coolherd.h`
- Create: `host/fw_ffi.py`, `host/tests/test_node_restore.py`

**Interfaces:**
- Produces (C): `uint32_t node_ack(const ch_node_t *nd);` and `void node_restore_ack(ch_node_t *nd, uint32_t ack);`
- Produces (Python, `host/fw_ffi.py`): `node_ack(node) -> int`, `node_restore_ack(node, ack) -> None`, taking a `host.node_ffi.Node` and using its `_mem`. `host/node_ffi.py` is not edited.

- [ ] **Step 1: Write the failing tests** in `host/tests/test_node_restore.py`, with `persisted()`, `ticks()` and `seqs()` copied from `host/tests/test_node_sync.py` (`persisted()` leaves blocks 1 and 2 closed and `ack` 0):

```python
def reboot(n):                     # same flash, new node: a reset
    return Node(flash=n.flash, boot=(2, 0, RESET_POWER))

def test_a_restored_ack_at_hi_sends_nothing():
    m = reboot(persisted()); fw.node_restore_ack(m, 2); m.connect(0); ticks(m, 100, 1000)
    assert lines(m, "log") == [] and kv(last(m, "stat"))["ack"] == "2"

def test_a_restored_ack_below_hi_sends_only_the_rest():
    m = reboot(persisted()); fw.node_restore_ack(m, 1); m.connect(0); ticks(m, 100, 1000)
    assert seqs(m) == [2]

def test_restore_is_limited_like_an_ack_line():
    m = reboot(persisted()); fw.node_restore_ack(m, 99); assert fw.node_ack(m) == 2
    e = Node();              fw.node_restore_ack(e, 5);  assert fw.node_ack(e) == 0

def test_node_ack_follows_ack_lines():
    n = persisted(); assert fw.node_ack(n) == 0
    n.line("A;1", 500); assert fw.node_ack(n) == 1

def test_without_restore_a_reset_offers_everything_as_before():
    m = reboot(persisted()); m.connect(0); ticks(m, 100, 1000); assert seqs(m) == [1, 2]
```

- [ ] **Step 2: Run** `.venv/bin/pytest -q host/tests/test_node_restore.py`. Expected: FAIL, `node_ack` not found in the library.
- [ ] **Step 3: Implement** both functions at the end of `core/node.c` and declare them in `coolherd.h` under a comment "Plan 3 (design 4.6)". `node_restore_ack` applies the same limits as `on_ack` (`core/node.c` L208–211: 0 when the ring is empty, otherwise within `lo − 1 … hi`), sets `ack` and nothing else: no publish, no sync start.
- [ ] **Step 4: Run** `make test`. Expected: all pass, the five new tests included, no existing test edited.
- [ ] **Step 5: Show the SIL results did not move.** Run the comparison the repository already has (`.venv/bin/python -m host.sil.compare --help` for its arguments; use the invocation recorded at the top of `docs/results/comparison.md`) into a scratch directory and `diff` its numbers against `docs/results/comparison.md`. Expected: no difference. Record the command and "no difference" in the results file, section C1.
- [ ] **Step 6: Commit** `core/node.c`, `core/include/coolherd.h`, `host/fw_ffi.py`, `host/tests/test_node_restore.py`, `docs/results/2026-12-plan3-bringup.md` by path: `feat(core): node_ack and node_restore_ack for the persisted acknowledged sequence`.

### Task 4: `fw/app/` scaffold and the outbound queue

**Files:**
- Create: `fw/app/outq.h`, `fw/app/outq.c`, `host/tests/test_fw_outq.py`
- Modify: `Makefile` (target `fwlib`: `build/libchfw.so` from `fw/app/*.c` with the existing `CFLAGS` plus `-Ifw/app`; `test` depends on `lib fwlib`), `host/tests/conftest.py` (`make -s lib fwlib`), `host/fw_ffi.py` (load `build/libchfw.so` as `fwlib`)

**Interfaces:**
- Produces:

```c
#define OUTQ_SLOTS 6u
typedef struct { char line[CH_OUT_MAX]; uint8_t topic, retain; } outq_item_t;
typedef struct { outq_item_t item[OUTQ_SLOTS]; uint8_t head, count; uint32_t dropped; } outq_t;
void outq_init(outq_t *q);
int  outq_push(outq_t *q, uint8_t topic, const char *line, uint8_t retain);  /* 0 ok; -1 full, NULL, empty or >= CH_OUT_MAX characters (counted in dropped) */
const outq_item_t *outq_peek(const outq_t *q);                               /* oldest, NULL when empty */
void outq_pop(outq_t *q);
```

- [ ] **Step 1: Write the failing tests:** six pushes succeed and come out in order with topic and retain intact; the seventh returns −1 and `dropped` is 1; a 223-character line is accepted and a 224-character one refused; pop on empty is harmless; after wrap-around (push 4, pop 4, push 6) order holds.
- [ ] **Step 2: Run** `.venv/bin/pytest -q host/tests/test_fw_outq.py`; expected FAIL (library missing).
- [ ] **Step 3: Implement** the Makefile target, the conftest line, the loader and `outq.c`.
- [ ] **Step 4: Run** `make test`; expected all pass.
- [ ] **Step 5: Commit** the six files by path: `feat(fw): application library scaffold and outbound queue`.

### Task 5: The AT layer (`fw/app/at.c`)

**Files:**
- Create: `fw/app/at.h`, `fw/app/at.c`, `host/tests/test_fw_at.py`, `host/tests/fake_module.py`

**Interfaces:**
- Consumes: "Commands proven" and the fixtures from Task 2; `CH_TOPIC_*`, `CH_LINE_MAX`, `CH_OUT_MAX` from `coolherd.h`.
- Produces:

```c
enum { AT_ST_PROBE = 0, AT_ST_RESET, AT_ST_WIFI, AT_ST_MQTT_CFG, AT_ST_CONNECTING, AT_ST_UP, AT_ST_BACKOFF };
typedef struct {
    void *ctx;
    int  (*write)(void *ctx, const char *bytes, uint16_t len);   /* 0 = all taken; must not block */
    void (*reset_pulse)(void *ctx);                              /* NULL when the reset pin is not confirmed */
    void (*on_up)(void *ctx);
    void (*on_down)(void *ctx);
    void (*on_line)(void *ctx, const char *payload);             /* one inbound <u>/ch/in payload, NUL-terminated */
    const char *user;                                            /* topic prefix <u> */
} at_io_t;
#define AT_BYTES 1024u
typedef struct { uint32_t w[AT_BYTES / 4u]; } at_t;              /* opaque */
uint32_t at_size(void);                                          /* sizeof the real state; <= AT_BYTES */
void     at_init(at_t *a, const at_io_t *io, uint32_t now_ms);
void     at_rx(at_t *a, const uint8_t *bytes, uint16_t len, uint32_t now_ms);
void     at_step(at_t *a, uint32_t now_ms);
int      at_is_up(const at_t *a);
int      at_can_send(const at_t *a);                             /* up, and no command awaiting its reply */
int      at_publish(at_t *a, uint8_t topic, const char *line, uint8_t retain);   /* 0 taken */
uint8_t  at_state(const at_t *a);
uint32_t at_rx_dropped(const at_t *a);                           /* inbound lines dropped as too long or malformed */
```

Fixed values (design 4.3, and calls made here): reply timeout 3000 ms; after a publish wait for the reply Task 2 recorded or 300 ms, whichever is first; connect poll every 1000 ms for at most 20 000 ms; address poll every 2000 ms for at most 30 000 ms; back-off 2 s doubling to 60 s, back to 2 s on reaching `AT_ST_UP`; three failed tries in a state go to `AT_ST_RESET`. `AT_ST_PROBE` is the boot state: `ATZ`, then `AT+NWMQCL=?`; if the module is already connected go straight to `AT_ST_UP` and call `on_up`. While up, `AT+NWMQCL=?` is asked every 10 s when nothing else is being sent; any answer but connected calls `on_down`. Topic names: `tel`, `evt`, `log`, `stat`, `lwt` in `CH_TOPIC_*` order.

Inbound rule: a line beginning `+NWMQMSG:` is cut at its **last two** commas into payload, topic, length; the payload goes to `on_line` only if the topic is `<user>/ch/in`, the length field equals the payload length, and the payload is 1…159 characters. Anything else is counted in `at_rx_dropped`.

- [ ] **Step 1: Write `host/tests/fake_module.py`:** a `FakeModule(script)` where the script is a list of `(expected_command_bytes, reply_bytes, delay_ms)`; it is the `write` callback, checks each command against the script, and returns replies through `at_rx` at the scripted time, optionally split at a given byte offset. A loader builds scripts from the Task 2 fixtures.
- [ ] **Step 2: Write the failing tests** (`host/tests/test_fw_at.py`), each with a fake clock stepped in 100 ms:
  - `test_clean_bring_up_reaches_up_and_calls_on_up_once`
  - `test_module_already_connected_at_boot_skips_configuration` (design 4.3)
  - `test_every_reply_split_at_every_byte_still_parses` (parametrised over split offsets of each fixture reply)
  - `test_error_or_silence_at_each_step_backs_off_and_retries` (parametrised over steps; asserts the state returns to up and the first two back-off times are 2 s and 4 s)
  - `test_publish_formats_the_proven_command` (exact bytes for a 223-character `stat` line with retain, and a telemetry line without)
  - `test_publish_is_refused_when_not_up_or_while_a_reply_is_pending`
  - `test_inbound_sample_in_the_middle_of_a_reply_reaches_on_line_and_the_reply_still_counts`
  - `test_inbound_159_characters_passes_and_160_is_dropped_and_the_next_line_still_parses` (Review Focus 4; also an empty payload, a payload containing commas, a wrong length field, another topic)
  - `test_loss_of_the_session_calls_on_down_once_and_recovers` (Review Focus 3; the poll answers "not connected", the script then fails every step for 5 minutes and afterwards lets it reconnect; asserts `on_up` is called again and `at_can_send` is true)
  - `test_unsolicited_lines_are_ignored` (Review Focus 1; every unsolicited line seen in the Task 2 recordings, injected in every state)
  - `test_at_state_fits` (`at_size() <= 1024`)
- [ ] **Step 3: Run** the file; expected FAIL (symbols missing).
- [ ] **Step 4: Implement `at.c`.** A byte-wise line splitter into one buffer of 384 bytes (longest inbound line: `+NWMQMSG:` + 159 + topic + length), a table-driven command sequence per state built only from "Commands proven", and the timers above. No command literal may appear in `at.c` that is not in that table; a comment beside each gives the results-file row.
- [ ] **Step 5: Run** `make test`; expected all pass.
- [ ] **Step 6: Commit** the four files by path: `feat(fw): non-blocking DA16600 AT layer with scripted-module tests`.

### Task 6: LED patterns and the switch

**Files:**
- Create: `fw/app/leds.h`, `fw/app/leds.c`, `fw/app/button.h`, `fw/app/button.c`, `host/tests/test_fw_leds.py`, `host/tests/test_fw_button.py`

**Interfaces:**
- Produces:

```c
typedef struct { uint32_t beat_ms, show_ms; uint8_t fan, fog, pattern, have_beat, showing, show_src; } leds_t;
void leds_init(leds_t *l);
void leds_set(leds_t *l, uint8_t fan, uint8_t fog, uint8_t pattern, uint32_t now_ms);   /* also starts the heartbeat */
void leds_show_source(leds_t *l, uint8_t src, uint32_t now_ms);                         /* CH_SRC_* for 2000 ms */
void leds_step(const leds_t *l, uint32_t now_ms, uint8_t *led1, uint8_t *led2);         /* 0 or 1 each */

typedef struct { uint32_t down_ms; uint8_t stable, last, armed, fired; } button_t;
void button_init(button_t *b);
int  button_step(button_t *b, uint8_t pressed_raw, uint32_t now_ms);   /* 1 exactly once per hold of >= 2000 ms */
```

Drawing rules, in this order of precedence (design 4.7): (1) for 2000 ms after `leds_show_source`: REAL = LED1 only, SIM = LED2 only, DEMO = both; (2) `CH_PAT_FAILSAFE`: both follow the fast phase; (3) otherwise LED1 = fast phase if `CH_PAT_ALERT` and fan, else fan, inverted during the 100 ms after `leds_set`; LED2 = 1 if fog, else slow phase if `CH_PAT_FOG_REFUSED`, else 0. Fast phase = `(now_ms / 100) % 2 == 0`; slow phase = `(now_ms / 500) % 2 == 0`.

Button rules: a state change needs two equal consecutive samples (the step is called every 100 ms); the button is armed only after it has been seen released once since `button_init`, so a switch held at power-on never fires (Review Focus 5); one fire per hold.

- [ ] **Step 1: Write the failing tests:** one test per row of the precedence list with exact `(led1, led2)` sequences over 1200 ms; heartbeat inversion lasts exactly one 100 ms step; show-source ends at 2000 ms. Button: 100 ms press → 0; 1900 ms → 0; 2000 ms → one 1; 10 s hold → one 1; bounce (alternating raw samples for 300 ms, then held) → one 1, timed from the first stable sample; held from `button_init` for 5 s → 0, then released and held 2 s → 1.
- [ ] **Step 2: Run** both files; expected FAIL.
- [ ] **Step 3: Implement** both modules.
- [ ] **Step 4: Run** `make test`; expected all pass.
- [ ] **Step 5: Commit** the six files by path: `feat(fw): LED patterns and S1 hold detection`.

### Task 7: The state block (`fw/app/stateblk.c`)

**Files:**
- Create: `fw/app/stateblk.h`, `fw/app/stateblk.c`, `host/tests/test_fw_stateblk.py`

**Interfaces:**
- Consumes: `ch_store_t` (`coolherd.h`); in tests `host.node_ffi.make_store` and `host.link.flash.Flash` (imported, not edited).
- Produces:

```c
#define SB_WORDS   16u
#define SB_MAGIC   0xC57Au
#define SB_VERSION 1u
typedef struct { uint32_t generation, boot_count, wdt_count, ack; } sb_data_t;
uint32_t sb_crc32(const uint32_t *words, uint8_t n);          /* CRC-32, reflected polynomial 0xEDB88320, initial and final XOR 0xFFFFFFFF, over the words' little-endian bytes */
void sb_pack(const sb_data_t *d, uint32_t out[SB_WORDS]);     /* layout of design 4.6; words 5..14 are 0 */
int  sb_unpack(const uint32_t in[SB_WORDS], sb_data_t *out);  /* 0 ok; -1 bad magic, version or CRC */
int  sb_load(const ch_store_t *st, sb_data_t *out);           /* 0 ok, -1 no valid copy. Reads a block only if all 16 words are non-blank */
int  sb_save(const ch_store_t *st, sb_data_t *d);             /* sets d->generation to newest + 1, writes the block not holding the newest valid copy (block 0 when none). Erases it first if any word is non-blank. Programs words 0..15 in order, each after a blank check. 0 ok */
```

- [ ] **Step 1: Write the failing tests:** `sb_crc32` over three words equals Python's `zlib.crc32` of the same 12 little-endian bytes; pack/unpack round trip; one flipped bit anywhere in the 16 words makes `sb_unpack` fail; on an empty flash `sb_load` is −1; save, save, save alternates blocks 0, 1, 0 and `sb_load` returns the latest; **a power cut after each of the 0…16 programmed words of a save** (a store wrapper whose `prog_word` returns −1 from the k-th call on) leaves `sb_load` returning the previous copy, and the next full save succeeds (Review Focus 2); the same with the cut between erase and the first word; `flash.errors == []` and `flash.blank_reads == 0` after every test; blocks 2…63 are never touched.
- [ ] **Step 2: Run** the file; expected FAIL.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run** `make test`; expected all pass.
- [ ] **Step 5: Commit** the three files by path: `feat(fw): two-copy state block with CRC`.

### Task 8: The FSP project and `make fw` (checks B1, B2)

**Files:**
- Create: `fw/e2/` (generated), `fw/Makefile`, `fw/local.mk.example`, `fw/port/port.h`, `fw/port/main_loop.c` (empty loop for now), `tools/fw/srec_ranges.py`
- Modify: `Makefile` (target `fw` → `$(MAKE) -C fw`), `.gitignore` (`fw/local.mk`, `fw/secrets.h`, e² studio's build output directory)

**Interfaces:**
- Produces: `build/fw/coolherd.elf`, `build/fw/coolherd.map`, `build/fw/coolherd-code.srec` (code flash only), `build/fw/coolherd-ofs0.srec` (the OFS0 word only; built with `WDT=1`), `build/fw/size.txt`. `make fw FWNAME=ra6e2-p1` sets `-DCH_FW_NAME='"ra6e2-p1"'`; `make fw` alone names it `ra6e2-0.3`; `make fw WDT=1` names it `ra6e2-0.3w` and also produces the OFS0 file. `tools/fw/srec_ranges.py <file>` prints the address ranges an S-record file writes and exits non-zero on a malformed record or checksum.

- [ ] **Step 1 (person, about 15 minutes): generate the project.** Write the click list into `fw/e2/README.md` first, then ask the person to follow it in e² studio 2026-10.1: new RA C project, FSP 6.6.0, board "BGK-RA6E2" (device R7FA6E2BB3CFM), GCC, "No RTOS", template "Bare Metal - Minimal", project location `fw/e2`. Stacks to add, with the properties to set:
  - UART on SCI9 (`r_sci_uart`): 115200 8N1, pins P109/P110 as the board pack has them, receive, transmit and error interrupts enabled, callback `uart_callback`, instance `g_uart_wifi`.
  - HS400x sensor (`rm_hs400x`) on `rm_comms_i2c` over the I2C driver the configurator offers for the board's P100/P101 setting (the board pack configures SCI0 simple I2C); address 0x54; callback names as generated.
  - Flash (`r_flash_hp`): data flash programming enabled, code flash programming disabled, background operation disabled; instance `g_flash`.
  - Timer for the 100 ms tick (AGT or GPT, periodic, 100 ms, overflow interrupt, callback `tick_callback`); instance `g_tick_timer`.
  - Watchdog (`r_iwdt`), instance `g_iwdt`. On the BSP tab, OFS0: IWDT start mode auto-start, timeout 2048, divisor 256, reset output, the stop control left at its default (design 4.8). **These values enter only the OFS0 file, which is not flashed before Task 14.**
  - BSP clocks: HOCO frequency **equal to the value decoded in Task 1 Step 3**; main stack 0x1000; heap 0 unless a driver's description requires one.
  - Pins: P104 and P112 outputs low; P304 input; P005 output high.
  Then "Generate Project Content" and build once inside e² studio to see that it links.
- [ ] **Step 2: Check what was generated.** PASS (B1): `fw/e2/ra_gen/hal_data.c` names `g_uart_wifi`, `g_flash`, `g_tick_timer`, `g_iwdt` and the sensor instances; `fw/e2/ra_cfg/fsp_cfg/bsp/bsp_mcu_ofs_cfg.h` exists; `fw/e2/script/` holds `fsp.ld` and `memory_regions.ld`. Record the FSP version from the generated sources.
- [ ] **Step 3: Write `fw/Makefile`:** compiles `fw/e2/ra/**/*.c`, `fw/e2/ra_gen/*.c`, `fw/port/*.c`, `fw/app/*.c` and `core/*.c` with the target flags and defines of the e² studio build (copy them from the build log of Step 1; do not invent any) plus `-std=c11 -O2 -ffunction-sections -fdata-sections -Wall -Wextra -Wdouble-promotion -ffp-contract=off -Icore/include -Ifw/app -Ifw/port`; links with the generated scripts, `--gc-sections`, the C library option the e² studio link line shows, `-lm`, and `-Wl,-Map`. `-ffp-contract=off` matches the PC build so the float results stay as close as they can. The e² studio template's own `src/hal_entry.c` is not compiled; `fw/port/main_loop.c` provides `hal_entry`.
- [ ] **Step 4: Make the two S-record files.** List the ELF's sections (`arm-none-eabi-objdump -h`) and find the option-setting sections by their addresses (`0x0100A100` …). `coolherd-code.srec` = `objcopy -O srec` with every section at or above `0x01000000` removed; `coolherd-ofs0.srec` = only the section at `0x0100A100`. Check both with `srec_ranges.py`: the code file's ranges must lie inside `0x00000000–0x0003FFFF`, the OFS0 file must be exactly `0x0100A100–0x0100A103`. The build fails if either check fails.
- [ ] **Step 5: `fw/port/main_loop.c`:** `void hal_entry(void)` with an empty `for (;;)` and a `volatile uint32_t g_ticks`. Run `make fw`. PASS (B2): it links with the installed `arm-none-eabi-gcc`. If it does not, cross-check with `~/.local/share/renesas/e2_studio/eclipse/e2studio-cli` `project build` (ask before the first run: it creates an Eclipse workspace) and compare flags.
- [ ] **Step 6: Size report.** `build/fw/size.txt` from the `.map`: code and constants against 256 KB; `.data` + `.bss` + stack + heap against 40 KB; the ten largest symbols. Copy it into the results file, section B2, beside the spec's estimates (65–90 KB and 21–27 KB), labelled "from the .map file of an empty loop".
- [ ] **Step 7: Commit** `fw/e2/` (that directory, by path; check with `git status --short fw/e2` that it holds only project and generated files), `fw/Makefile`, `fw/local.mk.example`, `fw/port/port.h`, `fw/port/main_loop.c`, `tools/fw/srec_ranges.py`, `Makefile`, `.gitignore`, the results file: `feat(fw): FSP bare-metal project and make fw`.

### Task 9: First flash — LEDs and the 100 ms tick (check F1)

**Files:**
- Create: `tools/fw/flash.sh`, `tools/fw/read_sym.py`, `fw/port/tick.c`, `fw/port/board_io.c`
- Modify: `fw/port/main_loop.c`, `fw/port/port.h`

**Interfaces:**
- Produces (`port.h`):

```c
void     tick_init(void);
uint32_t tick_now_ms(void);            /* multiples of 100 */
int      tick_take(void);              /* 1 once per elapsed 100 ms, else 0 */
void     bio_init(void);
void     bio_leds(uint8_t led1, uint8_t led2);
uint8_t  bio_s1_pressed(void);         /* 1 while P304 is low */
void     bio_module_reset(void);       /* P005 low, 20 ms, high; only if Task 2 M1 passed */
uint8_t  bio_reset_cause(void);        /* CH_RESET_WDT if RSTSR1.IWDTRF was set, else CH_RESET_POWER; clears the flag */
void     bio_wdt_refresh(void);        /* R_IWDT_Refresh if R_IWDT_Open succeeded, else nothing */
uint8_t  bio_wdt_running(void);
```

- `tools/fw/flash.sh <srec> [--allow-ofs0]`: prints the file, size, SHA-256 and the ranges from `srec_ranges.py`; refuses any range outside code flash unless `--allow-ofs0` is given, and then allows exactly `0x0100A100–0x0100A103` and prints that word beside the board's current OFS0 and the other option words read live; then prints `Type yes to write this to the board:` and reads from the terminal (`/dev/tty`), so no script or agent can answer it. On yes: `JLinkExe` with `loadfile <srec>`, `r`, `g`; then reads the written ranges back with `savebin` and compares them with the file. Exit 0 only when the comparison matches.
- `tools/fw/read_sym.py <symbol> [count]`: finds the symbol's address in `build/fw/coolherd.elf` with `arm-none-eabi-nm` and reads it with `mem32` through `JLinkExe`, letting the target run again afterwards.

- [ ] **Step 1: Implement** `tick.c` (the timer's callback adds 100 to a `volatile uint32_t` and sets a flag), `board_io.c` (FSP pin calls on the pins of Task 8, `R_BSP_SoftwareDelay` for the 20 ms, `R_SYSTEM->RSTSR1` for the cause), and a probe `hal_entry`: init, then on each tick `g_ticks++` and `bio_leds((g_ticks / 5) & 1, !((g_ticks / 5) & 1))`.
- [ ] **Step 2: Build** `make fw FWNAME=ra6e2-p1`; expected: links, `srec_ranges.py` prints only code-flash ranges.
- [ ] **Step 3 (YES-GATE): flash.** Tell the person this overwrites the factory firmware (which is in LOCKUP and backed up in Task 1) and writes no option word. They run `tools/fw/flash.sh build/fw/coolherd-code.srec` in their own terminal and type yes. PASS: exit 0, read-back equal.
- [ ] **Step 4: Observe.** The person confirms LED1 and LED2 alternate about once a second. Then: `read_sym.py g_ticks`, wait 600 s by the PC's monotonic clock, read again. PASS (F1): the difference is 6000 ± 60. FAIL: record the number and stop; the clock setup (HOCO value, Task 1 Step 3) is the first suspect and a second attempt needs the person.
- [ ] **Step 5: Record** F1 in the results file and **commit** the six files and the results file by path: `feat(fw): tick, board pins and the gated flash tool`.

### Task 10: The sensor through the FSP driver (check H1)

**Files:**
- Create: `fw/port/sensor.c`
- Modify: `fw/port/main_loop.c`, `fw/port/port.h`

**Interfaces:**
- Produces: `void sensor_init(void); void sensor_step(uint32_t now_ms); int sensor_read(int16_t *t_c, uint16_t *rh_c);` — `sensor_read` returns 0 with °C × 100 and % × 100, or −1 (design 4.4: last good reading older than 6000 ms, a driver error, or a value outside −1000…6000 or 0…10000). `sensor_step` starts a reading every 2000 ms and collects it on later calls; it never waits.

- [ ] **Step 1: Implement** with the call sequence in the `rm_hs400x` module description (open; `measurementStart`; on the callback, `read`; repeat the read while the event is "measurement not complete"; `dataCalculate`), converting `integer_part` and `decimal_part` to hundredths in integers. Probe `hal_entry`: as Task 9 plus `sensor_step` each tick, the latest values in `volatile int32_t g_t_c, g_rh_c, g_sensor_ok` and the longest loop pass in `volatile uint32_t g_pass_max_us` (from the tick timer's counter).
- [ ] **Step 2 (YES-GATE): build `FWNAME=ra6e2-p2` and flash** as in Task 9.
- [ ] **Step 3: Compare.** Read `g_t_c`, `g_rh_c`, `g_sensor_ok` with `read_sym.py`. Then, within the same minute, run the bit-banged reader `tools/board_tests/hs4001/run.sh` (it runs from RAM and stops our firmware; power-cycle afterwards). PASS (H1): `g_sensor_ok` is 1 and the two readings agree within 100 (1 °C) and 500 (5 % RH). Then the person unplugs the HS4001 Pmod once: PASS when `g_sensor_ok` becomes 0 within 6 s and 1 again within 6 s of plugging back. Record `g_pass_max_us`; if it exceeds 100 000 the driver blocks longer than a tick: record it and stop for a decision.
- [ ] **Step 4: If the driver does not answer at all,** stop and report which I2C driver the project used and the pin function settings found in `fw/e2/ra_gen/pin_data.c`; the alternatives in the design (the other I2C peripheral, then the bit-banged reader) are the person's choice.
- [ ] **Step 5: Record** H1 and **commit** `fw/port/sensor.c`, `fw/port/main_loop.c`, `fw/port/port.h` and the results file by path: `feat(fw): HS4001 through rm_hs400x, cached every 2 s`.

### Task 11: The node on the board (checks N1, N2)

**Files:**
- Create: `fw/port/uart.c`, `tools/fw/compare_hil.py`
- Modify: `fw/port/main_loop.c`, `fw/port/port.h`, `fw/Makefile` (`CH_MQTT_USER` from `fw/local.mk`, default `coolherd`)

**Interfaces:**
- Consumes: everything from Tasks 3–7, 9, 10.
- Produces: `void uart_init(void); uint16_t uart_read(uint8_t *buf, uint16_t cap); int uart_write(const char *bytes, uint16_t len); uint32_t uart_errors(void);` — receive is a 512-byte ring filled in `uart_callback`; `uart_write` copies into a 320-byte transmit buffer, starts the driver's write, and returns −1 while a previous write is still going.
- `tools/fw/compare_hil.py --trace <twin csv> --weather <csv> --shed demo --ctl <name> --days <d> --seed <n>`: runs `host.sil.run.run` with the same arguments the twin used (the pattern of `host/tests/test_twin.py::test_the_mqtt_loop_gives_exactly_the_sil_rows`), reads the trace with `host.sil.run.read_csv`, and prints: rows compared; the first row where zone, fan, fog or reason differ (exit 1 if any); for every other column the number of differing rows and the largest difference. It imports from `host/` and edits nothing there.

The loop is the design's 4.2, with no flash yet: the `ch_store_t` given to the node is a stub whose `is_blank` returns 1 and whose `prog_word` and `erase_block` return −1 (the ring then stores nothing and `lo`, `hi` stay 0). `publish` callback: `at_is_up() ? outq_push(...) : -1`. `hang` callback: sets `g_hung`; from then the loop sends what is queued, calls neither `node_tick` nor `node_on_line`, leaves the LEDs as they are and stops calling `bio_wdt_refresh`. Boot counters are `(1, 0)` until Task 13. S1 is not wired in until Task 13.

- [ ] **Step 1: Implement** `uart.c` and the full `hal_entry`.
- [ ] **Step 2: Build** `make fw FWNAME=ra6e2-p3`. Record the size report beside the empty-loop one (section B2, "with node and AT layer").
- [ ] **Step 3 (YES-GATE): flash.** In the gate, list the session commands this image sends to the module by itself at every boot (from "Commands proven": the probe queries, the reset pulse if confirmed, and whichever of last-will, subscribe and connect Task 2 Step 7 found necessary). The person's yes covers those commands for this and later images.
- [ ] **Step 4 (N1): online.** With `make broker` running on the hotspot: `mosquitto_sub -v -t "$COOLHERD_MQTT_USER/ch/#"` for 10 minutes into `build/n1.log`. PASS: a `stat` line with `fw=ra6e2-p3;src=R`; `online` on `lwt`; `BOOT` on `evt`; telemetry lines whose `n` increases by 1, 60 ± 1 of them in 600 s, with `T` and `H` near the room values of Task 10; every payload matches `^[A-Za-z0-9=;:._-]+$`. Then `make dashboard`: the person confirms the banner reads `REAL SENSOR · REAL CONTROLLER`.
- [ ] **Step 5: Compare with the emulator.** Send the same six command lines to the board and to `make emu` (`C;thr=70:76:82`, `C;delta=15`, `C;ctl=thi`, `C;src=sim`, `C;bogus=1`, `C;src=real`) and compare the `stat` lines field by field apart from `fw`, `boot`, `eps`, `mu`. PASS: equal.
- [ ] **Step 6 (N2): lock-step.** `.venv/bin/python -m host.link.twin --weather host/tests/fixtures/wx_small.csv --shed demo --ctl coolherd --days 0.0834 --seed 1 --speed 0 --out results/hil_n2.csv` (2/24 of a day, the 720 samples of the Plan 2 test), then `tools/fw/compare_hil.py` on it. PASS: the trace's first line is `# HIL: controller on RA6E2, shed simulated`; `compare_hil.py` exits 0; the twin's round-trip median, 95th percentile, maximum and resend count are copied into the results file, labelled "timed on the PC, board in the loop". A decision difference is a FAIL: record the first differing row and stop; do not adjust anything to make it pass.
- [ ] **Step 7: Repeat Step 6 for `--ctl timer`, `thermo`, `thi`.**
- [ ] **Step 8: Link loss (Review Focus 3).** The person turns the hotspot off for 5 minutes during REAL operation and on again. PASS: the LEDs keep their state and heartbeat throughout; within 2 minutes of the hotspot returning, `online`, `stat` and telemetry are back with `n` having advanced by about 30 across the gap (the node kept sampling), without anyone touching the board. Record the times.
- [ ] **Step 9: Record** N1, N2 and the link-loss result; **commit** `fw/port/uart.c`, `fw/port/main_loop.c`, `fw/port/port.h`, `fw/Makefile`, `tools/fw/compare_hil.py` and the results file by path: `feat(fw): node on the board over DA16600 MQTT`.

### Task 12: Data flash and the log ring (checks F2, F3)

**Files:**
- Create: `fw/port/store.c`
- Modify: `fw/port/main_loop.c`, `fw/port/port.h`

**Interfaces:**
- Produces: `int store_init(ch_store_t *out);` (0 ok) filling the four callbacks; block `b`, word `w` at `0x08000000 + 64·b + 4·w`; `is_blank` → `R_FLASH_HP_BlankCheck` over 4 bytes (1 blank, 0 programmed, −1 error); `read_word` → a direct 32-bit read; `prog_word` → `R_FLASH_HP_Write` of 4 bytes then read-back compare; `erase_block` → `R_FLASH_HP_Erase` of 1 block; out-of-range block or word → −1. Also `uint32_t store_longest_us(void)` (the longest single flash call).

- [ ] **Step 1: Implement `store.c`** and a probe `hal_entry` (name `ra6e2-p4`) that does nothing on its own; it runs one data-flash step each time the host sets `volatile uint32_t g_probe_cmd` (1 blank-check block 63 word 0; 2 program `0xC0FFEE01` there; 3 read it; 4 erase block 63; 5 blank-check all 16 words of block 63; 6 blank-check all 1024 words and store the count of blank ones) and writes the result to `g_probe_res`.
- [ ] **Step 2 (YES-GATE, code flash): flash the probe.**
- [ ] **Step 3 (YES-GATE, data flash): F2.** First run command 6 and save the blank count (the state of the whole 4 KB before we write anything). Then with the person's yes, in order: 1 → expect blank; 2 → ok; 1 → programmed; 3 → `0xC0FFEE01`; 4 → ok; 5 → all 16 blank. PASS when each step is as expected. FAIL: stop; the log would be RAM-only and that is a decision for the person. Record `store_longest_us` for program and erase.
- [ ] **Step 4: Wire the real store** into the full `hal_entry` (replacing Task 11's stub); build `FWNAME=ra6e2-p5`. **(YES-GATE)** flash. From this image on, the firmware writes data flash by itself in REAL (one word per 15 minutes) and in SIM with `persist=1`; say so in the gate.
- [ ] **Step 5 (F3): ring and logger.** Start `.venv/bin/python -m host.link.logger --out results/log/coolherd` and a persisted twin run long enough for 200 slots: `--days 2.09 --persist --speed 0` on `data/weather/chennai_2022-05-01.csv`. Then `logger … --verify --slots <first> <last>` with the slot numbers of the run. PASS: no missing block sequence; no missing slot; `uart_errors` is 0; the logger's CSV first line is `# HIL: controller on RA6E2, shed simulated`. Record the twin's resend count and `store_longest_us`; if a single flash call is longer than the twin's 2 s resend time, record that as the cause of any resend.
- [ ] **Step 6: Reset mid-run (Review Focus 2).** Repeat a 30-slot persisted run and have the person press the board's reset or unplug it once in the middle. PASS: after the reboot `stat` shows `hi` at or one below the last block the logger saw; the logger's `--verify` reports at most the slots between the reset and the restart as missing; no block has different content from before.
- [ ] **Step 7: Record** F2, F3; **commit** `fw/port/store.c`, `fw/port/main_loop.c`, `fw/port/port.h` and the results file by path: `feat(fw): data-flash store and the log ring on the board`.

### Task 13: State block and S1 on the board (checks S1, U1)

**Files:**
- Modify: `fw/port/main_loop.c`

**Interfaces:**
- Consumes: `sb_load`, `sb_save`, `node_ack`, `node_restore_ack`, `button_step`, `leds_show_source`, `bio_reset_cause`.

Boot sequence (design 4.2, 4.6): `sb_load`; `boot_count + 1`; `wdt_count + 1` if `bio_reset_cause()` is `CH_RESET_WDT`; `sb_save` at once; `node_init` with those counters and the cause; `node_restore_ack` with the loaded `ack`. In the loop, every tick: if `node_ack()` differs from the saved value and at least 60 000 ms have passed since the last save, `sb_save`. S1: on `button_step` returning 1, pass `C;src=sim` to `node_on_line` if the current source is REAL, else `C;src=real`, and call `leds_show_source`. The port learns the current source from the `src=` field of each `stat` line the node hands to `publish`, so a SIM timeout corrects it.

- [ ] **Step 1: Implement;** build `make fw` (name `ra6e2-0.3`). **(YES-GATE)** flash; the gate says the image writes data-flash blocks 0 and 1 on every boot.
- [ ] **Step 2 (S1): counters.** Read `boot` from `stat`; the person power-cycles three times and presses reset twice. PASS: `boot` is up by exactly 5 and `wdt` unchanged.
- [ ] **Step 3 (S1): acknowledged sequence.** With the logger running, let a sync finish (`SYNC_DONE`), wait 70 s, reset the board. PASS: the new `stat` shows the same `ack` as before the reset and the logger receives no block it already had. Then reset within 60 s of an acknowledgement: PASS: `ack` may be the older value and the repeated blocks are accepted silently by the logger.
- [ ] **Step 4 (U1): the switch.** The person holds S1 for 2 s. PASS: `stat` shows `src=S`, LED2 alone lights for 2 s; 30 s later the node's own `SIM_TIMEOUT` returns it to `src=R`; a second hold then gives `src=S` again. Holding S1 while plugging the board in changes nothing.
- [ ] **Step 5: Run `make test`** (the PC suite must still pass) and repeat Task 11 Step 6 once with this image as a regression.
- [ ] **Step 6: Record** S1, U1 and **commit** `fw/port/main_loop.c` and the results file by path: `feat(fw): persisted counters and acknowledged sequence, S1 source change`.

### Task 14: The watchdog (checks W1, W2, M8)

**Files:**
- Modify: `fw/port/board_io.c` (only if the handling of `R_IWDT_Open` needs it), results file

- [ ] **Step 1: Read first.** From the FSP sources in `fw/e2/ra/` and the RA6E2 hardware manual the person has, establish and write into the results file, with file and line or manual section: whether the IWDT counter stops while the core is halted by the debugger (the design's TO CONFIRM); what the IWDT stop control does in sleep; whether `R_IWDT_Open` decides "auto-start" from the compile-time option macro or from the register. If any of the three cannot be established, stop and ask before Step 2.
- [ ] **Step 2 (W1, YES-GATE): prove OFS0 can be rewritten.** Build a one-word S-record holding the value OFS0 has now (from Task 1), flash it with `tools/fw/flash.sh <file> --allow-ofs0`, read OFS0 back. PASS: J-Link reports success, the word is unchanged, the other four option words are unchanged, and `ra6e2-0.3` still boots. FAIL: stop here for good: the watchdog is not enabled, and the results file says the IWDT could not be configured safely on this board.
- [ ] **Step 3: Build** `make fw WDT=1`. Show the person the OFS0 word in `coolherd-ofs0.srec` beside the board's, with the differing bits named from the linker module description (start mode, timeout, divisor, reset, stop control). Only IWDT fields may differ; if any other bit differs, stop.
- [ ] **Step 4 (W2, YES-GATE): enable.** State the consequences before the yes (design 4.8): the IWDT runs from every reset from now on; the RAM test programs under `tools/board_tests/` do not refresh it; turning it off means flashing the Step 2 file again. Then the person flashes `coolherd-code.srec` (name `ra6e2-0.3w`) and `coolherd-ofs0.srec --allow-ofs0`, and power-cycles the board with the debugger not attached.
- [ ] **Step 5 (W2): hang.** `stat` shows `fw=ra6e2-0.3w`. Publish `C;hang=1` to `<user>/ch/in` and note the PC time of the last telemetry line and of the next `BOOT`. PASS: 32–39 s between them; `BOOT` and `WDT_RESET` on `evt`; `wdt` in `stat` up by 1 and `boot` up by 1. Then leave it running for 15 minutes in REAL: PASS: no reset (`boot` unchanged), which shows the normal loop refreshes in time.
- [ ] **Step 6 (M8): the module across the MCU reset.** From the Step 5 broker output and `mosquitto_sub -v` on `lwt`: record whether `offline` appeared during the reset (the session dropped) or not (it survived), and which state the AT layer reported first after boot. Either outcome is a PASS for the firmware if it was back `online` within 60 s; record which one it was.
- [ ] **Step 7: Regression.** Run the Task 11 Step 6 lock-step once with the watchdog build, and one persisted run with `C;hang=1` sent by hand in the middle: PASS: after the reset the node is in REAL (the twin stops with its `SIM_TIMEOUT` error and an `# INCOMPLETE` trace, which is the designed behaviour) and the ring verifies.
- [ ] **Step 8: Record** W1, W2, M8 and **commit** the results file (and `board_io.c` if changed) by path: `feat(fw): IWDT enabled through OFS0, hang and reset proven`.

### Task 15: DEMO source (check D1) — only if every check above passed and the person says go

- [ ] **Step 1: Stop and ask.** The DEMO source needs `core/` to accept `C;src=demo` (which changes `host/tests/test_node_cmd.py` L20), a new sample callback in the node, and a dashboard banner for source D, which is a PC-side change. Write a one-page note `docs/2026-12-plan3-demo-note.md` with the scenario table and those three changes, and wait for the person's approval. Without it, record D1 as "cut" in the results file.

### Task 16: Write-up and final checks

**Files:**
- Create: `fw/README.md`
- Modify: `docs/results/2026-12-plan3-bringup.md`

- [ ] **Step 1: `fw/README.md`:** how to build (`make fw`, `WDT=1`, `FWNAME=`), how to flash (the person runs `tools/fw/flash.sh`), what each build writes to the board, how to turn the watchdog off again, where the backup is, and the "what the report must say" list: a superloop instead of the spec's FreeRTOS tasks; our own AT layer; the state block holds counters and the acknowledged sequence only, so the daily profile and THI-hours restart after a reset; fast blink is 5 Hz and the heartbeat 100 ms; whichever of retain, last-will retain and session survival turned out not to work.
- [ ] **Step 2: Results summary** at the top of the results file: one table row per check B0…D1 with PASS, FAIL or CUT, and the final flash and RAM figures from the `.map` of `ra6e2-0.3w`, labelled as such.
- [ ] **Step 3: Verify the done-means list (design section 8).** `make test` passes; `make fw` and `make fw WDT=1` build; `git diff --stat 5465858 -- host/link host/sil host/twin dashboard` prints nothing; `git diff 5465858 -- core` shows only the two functions of Task 3 (plus any separately landed `fogctl.c` work by another session, which is not ours); `git status --short` shows nothing of ours unstaged.
- [ ] **Step 4: Commit** `fw/README.md` and the results file by path: `docs(fw): build, flash and bring-up record for Plan 3`.

---

## What this plan leaves for the next ones

- **Plan 4:** HIL headline runs and the full HIL-versus-SIL comparison with `tools/fw/compare_hil.py`, the 24-hour offline test with `logger --verify --slots`, the BLE build, video and report.
- **Separate PC-only work, before Plan 4's HIL firmware is built:** the `fogctl.c` fault-recovery fix, as one labelled commit with the SIL comparison re-run.
- **Later, with its own design:** restoring the daily profile and the THI-hours after a reset.

## Self-review notes

- **Design coverage.** 4.1 parts: Tasks 4–13. 4.2 loop and hang: Task 11. 4.3 AT layer and queue: Tasks 2, 4, 5, 11. 4.4 sensor: Task 10. 4.5 storage: Task 12. 4.6 state block and the two node calls: Tasks 3, 7, 13. 4.7 LEDs and switch: Tasks 6, 13. 4.8 watchdog: Task 14. 4.9 DEMO: Task 15. 4.10 names: Global Constraints and Task 8. 4.11 USB bridge: not planned; it is the person's decision if Task 2 Step 4 fails. Section 5 board protection: Tasks 1, 8 (two S-record files and the range check), 9 (`flash.sh`), 14. Section 7 checks: B0 Task 1; B1, B2 Task 8; M1–M7 Task 2; F1 Task 9; H1 Task 10; N1, N2 Task 11; F2, F3 Task 12; S1, U1 Task 13; W1, W2, M8 Task 14; D1 Task 15.
- **Order differs from the design's table in one place:** the design lists B1 and B2 before the M checks; here the M checks (Task 2) come before the project (Task 8), because they need neither a build nor a flash and are the largest unknown, and the PC-only Tasks 3–7 sit between so that work continues while the board is busy or away.
- **Added beyond the design:** the HOCO frequency lives in OFS1_SEC, which the first images do not write, so the project's HOCO setting must equal the board's (Task 1 Step 3, Task 8 Step 1); the design's section 5 says so too.
- **Decided here, not in the design:** the function signatures of `fw/app/` and `fw/port/`; AT timeouts and back-off; the stub store of Task 11; the probe images `ra6e2-p1`…`p5`; how the port learns the current source for S1.
- **Depends on evidence gathered during the plan, by design:** the exact AT command table (Task 2 feeds Task 5), the retain syntax (the person reads UM-WI-003), compiler flags (copied from the e² studio build log), the three watchdog facts of Task 14 Step 1.
- **Not covered by automated tests:** everything in `fw/port/`; it is covered by the board checks. Expected values in the PC tests were worked out from the rules and not run; if a test disagrees with a rule in the same task, stop and ask rather than bending either.
