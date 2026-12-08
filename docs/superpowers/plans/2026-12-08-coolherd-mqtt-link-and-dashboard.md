# CoolHerd MQTT Link, Board Node, Logger and Dashboard — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Run the whole CoolHerd loop over real MQTT on a PC, with a board emulator standing in for the RA6E2, so that the Plan 3 firmware replaces the emulator and nothing on the PC changes.

**Architecture:** Everything the board does that is not hardware access becomes portable C in `core/` (`ring.c` for the flash log ring, `node.c` for commands, sources, timeouts and log sync), driven by five calls and a callback table. The Python emulator is a thin MQTT wrapper around that C; the twin reuses `host/sil/run.py` with the controller step replaced by an MQTT round trip; the logger and a static dashboard page are ordinary MQTT clients.

**Tech Stack:** C11 (same flags as Plan 1), Python 3.12 in `.venv`, `pytest`, `paho-mqtt` 2.x, Mosquitto 2.0 (already installed), Node 22 for `node --test`, one vendored `mqtt.js` browser bundle. No other dependency.

**Spec:** `docs/2026-12-08-coolherd-plan2-mqtt-design.md` ("the design"; its sections are written D4.2 and so on). Parent spec: `docs/2026-12-04-coolherd-kit-only-design.md` ("the spec"; sections 3.1, 3.3, 5, 7). Read the design in full and spec section 3.3 before starting.

**This is plan 2 of 4.** Plan 1 (`2026-12-04-coolherd-pc-core-and-twin.md`) is done. This plan needs no board.

## Global Constraints

- Everything in Plan 1's Global Constraints still holds for `core/`: only `<stdint.h>`, `<stddef.h>`, `<math.h>`, `<string.h>` and its own headers; no `malloc`; no `printf` family; single precision; integers across the boundary; compile flags exactly `-std=c11 -O2 -fPIC -ffp-contract=off -Wall -Wextra -Werror -Wdouble-promotion -Wfloat-conversion`.
- `core/node.c` and `core/ring.c` never read a clock and never block. Time enters only as the `now_ms` argument (`uint32_t`, wraps after 49.7 days; every comparison uses an unsigned difference). Callers never pass a `now_ms` earlier than the previous one, wrap excepted; the tests keep to that.
- Flash rules for `ring.c`: a word is programmed once and only after a blank check; a block is erased whole; a blank word is never read. The Python flash model records every violation and the tests require none.
- Payloads carry no commas and no quotes. Every outbound line matches `^[A-Za-z0-9=;:._-]+$` and fits `CH_OUT_MAX` (224) bytes with its terminator. Inbound lines are at most 159 characters.
- Topics are `<u>/ch/in`, `/tel`, `/evt`, `/log`, `/stat`, `/lwt`, where `<u>` is the MQTT user name. QoS 0 everywhere.
- Labels, verbatim: `SIL: same C source on PC, shed simulated`; `HIL: controller on RA6E2, shed simulated`; `REAL SENSOR: HS4001 on RA6E2, no shed attached`; `EMULATOR: no sensor, value from the command line`. The word "measured" appears in no output file, panel or figure.
- The label is chosen only from the `fw` field of `stat`: `emu-` or `ra6e2-`. An unknown prefix is an error, never a default.
- No invented data, no change to the shed model, and `host/twin/` still never imports the controller.
- The controller's decisions are not changed in this plan. The only edits to `core/ctl.c` are the held zone in fault telemetry and `ctl_time_sync_reset` (Task 2). The fault-recovery behaviour of `fogctl.c` is pinned by a test and left as it is.
- Tests never use the system Mosquitto service and never touch `/etc/mosquitto`. Broker tests start a private broker on free ports bound to 127.0.0.1.
- No password, user name or host is committed. Settings come from the environment: `COOLHERD_MQTT_HOST` (default `127.0.0.1`), `COOLHERD_MQTT_PORT` (default `1883`), `COOLHERD_MQTT_USER`, `COOLHERD_MQTT_PASS`.
- The dashboard loads nothing from the network except the page's own files and the broker connection, and writes received text to the page with `textContent` only.
- Tamil and Hindi texts are drafts. `strings.json` marks both languages `"reviewed": false` and no task changes that.
- **Shared working tree.** Other sessions work in this checkout. Never `git add -A`, `git add .` or `git commit -a`; stage only the files the task names, by path. Never stash, checkout, switch or rebase. Each commit step below lists its paths.
- Installing a package and downloading a file each need the user's yes at the time (Tasks 7 and 12 say where). No task runs `sudo`.

## Review Focus

Failure modes the design implies but that would otherwise go untested. Each has a test in the task that owns the code.

1. **A message is lost or repeated.** A sample or a telemetry line dropped by the network, or a sample delivered twice. Expected: the controller is stepped exactly once per sample and the MQTT rows still equal the SIL rows. (Tasks 4, 9)
2. **The board resets in the middle of things.** A power cut with a block open, a block header half written, a restart during log sync. Expected: the ring scan recovers, sequence numbers carry on, no flash rule is broken, the logger ends with no gap and no conflict. (Tasks 3, 6, 8, 10)
3. **Anything can arrive on `<u>/ch/in`.** The twin, the logger, the dashboard and any other client on the broker share it: descending thresholds, a huge Δ, `src=demo`, an acknowledgement far out of range, garbage. Expected: rejected whole, counted in `rej`, no state changed, no crash. (Tasks 4, 5, 6, 10)
4. **The millisecond clock wraps and the device clock jumps.** `now_ms` passing 2³² during a REAL run or a SIM timeout, and `C;time=` moving the clock. Expected: the 10 s tick and the 30 s timeout still fire on time; a time jump closes the log slot and nothing else breaks. (Tasks 4, 6)
5. **The broker or the board is not there.** No broker, a wrong password, no `stat` from the board, the board leaving SIM in mid-run. Expected: a clear error within seconds, never a hang, and a trace file whose first line says it is incomplete. (Tasks 7, 9)

---

## File Structure

```
core/include/coolherd.h          + CH_OUT_MAX, stat, ring and node declarations (the public contract)
core/proto.c                     tel gains g= and ev=; evt with day=; stat formatter; reset/sync/hang accept only 1
core/ctl.c                       held zone in a fault; ctl_time_sync_reset
core/ring.c                      new: 62-block log ring over a storage interface
core/node.c                      new: commands, sources, timeouts, device clock, log sync
host/coolherd_ffi.py             + Stat, OUT_MAX, new prototypes, Controller.time_sync_reset
host/node_ffi.py                 new: ctypes for ring.c and node.c; Ring and Node classes
host/link/__init__.py            new, empty
host/link/lines.py               new: parse key=value lines, Tel, log lines, event names
host/link/labels.py              new: the four labels and label_for(fw, src)
host/link/flash.py               new: data-flash model with blank map and violation list
host/link/broker.py              new: write a Mosquitto configuration, start and stop a private broker
host/link/mqtt.py                new: Settings, topic(), Link (paho wrapper with a message queue)
host/link/emu.py                 new: board emulator
host/link/twin.py                new: lock-step twin over MQTT
host/link/logger.py              new: BlockStore, Logger, CSV, verify
host/link/README.md              new: how to run broker, emulator, twin, logger, dashboard
host/sil/run.py                  + stepper argument, + label argument of write_csv
dashboard/package.json           new: {"type": "module", "private": true}
dashboard/proto.js               new: pure functions
dashboard/strings.json           new: en, ta, hi texts
dashboard/index.html, app.js, style.css   new: the page
dashboard/vendor/mqtt.min.js, README.md   new: vendored client with version and SHA-256
dashboard/test/proto.test.mjs    new: node --test
host/tests/util.py               + kv, lines, last, codes, S, tel_line
host/tests/conftest.py           + broker and emu fixtures
host/tests/test_proto.py, test_abi.py, test_ctl.py, test_run.py     modified
host/tests/test_lines.py, test_ring.py, test_node.py, test_node_cmd.py, test_node_sync.py,
  test_broker.py, test_emu.py, test_twin.py, test_logger.py, test_strings.py,
  test_dashboard_files.py        new
Makefile                         test also runs node --test; + broker, emu, dashboard targets
requirements.txt                 new: pytest, matplotlib, paho-mqtt>=2.1,<3
docs/2026-12-04-coolherd-kit-only-design.md   dated amendment note in section 3.3 (Task 1)
```

---

### Task 1: Line formats — telemetry amendment, advisory day, status line

**Files:**
- Create: `host/link/__init__.py`, `host/link/lines.py`, `host/tests/test_lines.py`
- Modify: `core/include/coolherd.h`, `core/proto.c`, `host/coolherd_ffi.py`, `host/tests/test_proto.py`, `host/tests/test_abi.py`, `docs/2026-12-04-coolherd-kit-only-design.md`

**Interfaces:**
- Produces (C, public, in `coolherd.h`):

```c
#define CH_OUT_MAX 224u                 /* every outbound line fits, terminator included */
#define CH_FW_MAX  23u                  /* characters in a firmware name */
typedef struct {
    const char *fw;                     /* [A-Za-z0-9._-], 1..CH_FW_MAX characters */
    uint32_t boot, wdt, rej, lo, hi, ack;
    int16_t  thr_d[3], delta_d;
    uint16_t eps_c, mu_c;
    char     src, ctl;                  /* 'S'|'R'|'D' and 'C'|'T'|'H'|'I' */
    uint8_t  learn, persist, ts;
} ch_stat_t;
int proto_format_stat(char *buf, uint16_t cap, const ch_stat_t *s);
int proto_format_evt_day(char *buf, uint16_t cap, uint32_t t, char src, const char *code,
                         int16_t thi_d, int16_t gain_d, uint32_t day);
uint16_t proto_stat_size(void);         /* sizeof(ch_stat_t) */
```

- Changes: `proto_format_tel` appends `;g=<gain_d>;ev=<events>` after `flt`. `proto_parse` accepts only `1` for `reset`, `sync` and `hang`.
- Produces (Python, `host/coolherd_ffi.py`): `OUT_MAX = 224`, `class Stat(ctypes.Structure)` mirroring `ch_stat_t` field for field, prototypes for the three new functions.
- Produces (Python, `host/link/lines.py`):

```python
LINE_RE = re.compile(r"^[A-Za-z0-9=;:._-]+$")
EVENT_BITS = ("ZONE", "FOG_BLOCKED", "HEAT_SEVERE", "SENSOR_FAULT", "FAILSAFE_ON",
              "NIGHT_NO_RECOVERY", "YIELD_ADVISORY")            # bit i of the mask
NODE_EVENTS = ("BOOT", "WDT_RESET", "SIM_TIMEOUT", "SYNC_DONE")
CTL_CHAR = {0: "C", 1: "T", 2: "H", 3: "I"}
CTL_NAME = {0: "coolherd", 1: "timer", 2: "thermo", 3: "thi"}
def parse_kv(line: str) -> dict[str, str]: ...                  # ValueError: bad character, empty field, no '=', repeated key
def events_to_codes(mask: int) -> list[str]: ...
@dataclass(frozen=True)
class Tel:
    n: int; t: int; src: str; ctl: str; t_c: int; rh_c: int; thi_d: int; tw_c: int; thp_d: int; fc_d: int
    zone: int; fan: int; fog: int; why: int; eps_c: int; mu_c: int; fault: int; gain_d: int; events: int
def parse_tel(line: str) -> Tel: ...                            # ValueError if a key is missing or not an integer
def parse_log(line: str) -> tuple[int, int, list[int]]: ...     # (seq, hdr, 14 words); ValueError unless rec is 112 hex digits
```

Rules:
- Status line, exactly: `fw=…;src=…;ctl=…;thr=a:b:c;delta=…;learn=…;persist=…;ts=…;eps=…;mu=…;boot=…;wdt=…;rej=…;lo=…;hi=…;ack=…`. `thr` prints `thr_d / 10`. A null or empty `fw`, one longer than `CH_FW_MAX`, or one with a character outside `[A-Za-z0-9._-]` returns −1.
- `proto_format_evt_day` writes the `proto_format_evt` line followed by `;day=<day>`.

- [ ] **Step 1: Write the failing tests.** In `host/tests/test_proto.py`, change the expected line of `test_telemetry_line_matches_the_spec_example` to end `…;flt=0;g=8;ev=2`, building `o` with `gain_d=8, events=2` as well; add `"C;reset=0", "C;sync=0", "C;hang=0"` to `BAD`; and add:

```python
import re
OK = re.compile(rb"^[A-Za-z0-9=;:._-]+$")

def test_status_line_matches_the_design_example():
    s = ch.Stat(fw=b"emu-0.2", boot=3, wdt=0, rej=0, lo=981, hi=1042, ack=1040, thr_d=(ctypes.c_int16 * 3)(720, 780, 840),
                delta_d=10, eps_c=50, mu_c=100, src=b"S", ctl=b"C", learn=1, persist=0, ts=1)
    buf = ctypes.create_string_buffer(ch.OUT_MAX)
    n = ch.lib.proto_format_stat(buf, ch.OUT_MAX, ctypes.byref(s))
    want = (b"fw=emu-0.2;src=S;ctl=C;thr=72:78:84;delta=10;learn=1;persist=0;ts=1;eps=50;mu=100;"
            b"boot=3;wdt=0;rej=0;lo=981;hi=1042;ack=1040")
    assert buf.value == want and n == len(want)

@pytest.mark.parametrize("fw", [b"", b"a" * 24, b"emu 0.2", b"emu;0.2", b"emu,0.2"])
def test_status_line_rejects_a_bad_firmware_name(fw):
    s = ch.Stat(fw=fw, src=b"S", ctl=b"C"); buf = ctypes.create_string_buffer(ch.OUT_MAX)
    assert ch.lib.proto_format_stat(buf, ch.OUT_MAX, ctypes.byref(s)) == -1

def test_advisory_event_carries_the_day():
    buf = ctypes.create_string_buffer(ch.OUT_MAX)
    ch.lib.proto_format_evt_day(buf, ch.OUT_MAX, 1651386600, b"S", b"YIELD_ADVISORY", 905, 0, 19117)
    assert buf.value == b"t=1651386600;src=S;code=YIELD_ADVISORY;thi=905;gain=0;day=19117"

def test_worst_case_lines_fit_and_use_only_safe_characters():      # spec risk 4
    buf = ctypes.create_string_buffer(ch.OUT_MAX); U = 0xFFFFFFFF
    s = ch.Sample(n=U, t=U, t_c=-32768, rh_c=65535, valid=1)
    o = ch.Out(thi_d=-32768, tw_c=-32768, thp_d=-32768, fc_d=-32768, gain_d=-32768, eps_c=65535, mu_c=65535,
               events=65535, zone=255, fan=255, fog=255, why=255, fault=255)
    assert ch.lib.proto_format_tel(buf, ch.OUT_MAX, ctypes.byref(s), ctypes.byref(o), b"S", b"C") == 171
    assert OK.match(buf.value)
    rec = (ctypes.c_uint32 * 14)(*[U] * 14)
    assert ch.lib.proto_format_log(buf, ch.OUT_MAX, U, U, rec, 14) == 144 and OK.match(buf.value)
    st = ch.Stat(fw=b"a" * 23, boot=U, wdt=U, rej=U, lo=U, hi=U, ack=U, thr_d=(ctypes.c_int16 * 3)(32760, 32760, 32760),
                 delta_d=32767, eps_c=65535, mu_c=65535, src=b"S", ctl=b"C", learn=1, persist=1, ts=1)
    n = ch.lib.proto_format_stat(buf, ch.OUT_MAX, ctypes.byref(st))
    assert 0 < n < ch.OUT_MAX and OK.match(buf.value)
    assert 0 < ch.lib.proto_format_evt_day(buf, ch.OUT_MAX, U, b"S", b"NIGHT_NO_RECOVERY", -32768, -32768, U) < ch.OUT_MAX
```

In `host/tests/test_abi.py` add `assert ch.lib.proto_stat_size() == ctypes.sizeof(ch.Stat)`. In `host/tests/test_lines.py`:

```python
import pytest
from host.link import lines

SPEC = ("n=4320;t=1651386600;src=S;ctl=C;T=3300;H=8000;thi=877;tw=3001;thp=869;fc=881;"
        "z=3;fan=1;fog=0;why=2;eps=61;mu=140;flt=0;g=8;ev=2")

def test_parse_tel():
    t = lines.parse_tel(SPEC)
    assert (t.n, t.t, t.src, t.ctl, t.t_c, t.rh_c, t.thi_d, t.tw_c, t.thp_d, t.fc_d) == \
           (4320, 1651386600, "S", "C", 3300, 8000, 877, 3001, 869, 881)
    assert (t.zone, t.fan, t.fog, t.why, t.eps_c, t.mu_c, t.fault, t.gain_d, t.events) == (3, 1, 0, 2, 61, 140, 0, 8, 2)
    assert lines.events_to_codes(t.events) == ["FOG_BLOCKED"] and lines.events_to_codes(0b1000001) == ["ZONE", "YIELD_ADVISORY"]

@pytest.mark.parametrize("bad", ["", "n=1;;t=2", "n", "n=1;n=2", 'n="1"', "n=1,t=2", SPEC.replace(";ev=2", ""), SPEC.replace("T=3300", "T=x")])
def test_bad_telemetry_is_refused(bad):
    with pytest.raises(ValueError): lines.parse_tel(bad)

def test_parse_log():
    assert lines.parse_log("seq=1042;hdr=CC1BFF7A;rec=" + "1FD09997" * 14) == (1042, 0xCC1BFF7A, [0x1FD09997] * 14)
    for bad in ["seq=1;hdr=CC1BFF7A;rec=" + "1" * 111, "seq=1;hdr=CC1BFF7A;rec=" + "G" * 112, "seq=1;rec=" + "0" * 112]:
        with pytest.raises(ValueError): lines.parse_log(bad)
```

- [ ] **Step 2: Run.** `.venv/bin/pytest host/tests/test_proto.py host/tests/test_lines.py host/tests/test_abi.py -q` — expected: FAIL (`Stat` missing, telemetry line differs, module missing).
- [ ] **Step 3: Implement** the C changes, the ctypes additions and `host/link/lines.py`.
- [ ] **Step 4: Amend the spec.** In `docs/2026-12-04-coolherd-kit-only-design.md`, directly after the code block that lists the MQTT topics in section 3.3, add this paragraph and change nothing else:

> **Amendment, 8 December 2026 (Plan 2).** The telemetry line ends with two more fields, `;g=<predicted gain, tenths>;ev=<event bit mask>`, so one message per step carries everything the twin needs. The `YIELD_ADVISORY` event line ends with `;day=<local day index>`. The `stat` line is defined in `docs/2026-12-08-coolherd-plan2-mqtt-design.md`, section 4.3. Worst-case outbound line: 200 characters (`stat`); telemetry 171.

- [ ] **Step 5: Run.** `make test` — expected: all passed.
- [ ] **Step 6: Commit.**

```bash
git add core/include/coolherd.h core/proto.c host/coolherd_ffi.py host/link/__init__.py host/link/lines.py \
        host/tests/test_proto.py host/tests/test_abi.py host/tests/test_lines.py docs/2026-12-04-coolherd-kit-only-design.md
git commit -m "feat(core): telemetry g/ev fields, advisory day, status line"
```

---

### Task 2: Controller — held zone in a fault, first-sync reset, fault behaviour pinned

**Files:**
- Modify: `core/include/coolherd.h`, `core/ctl.c`, `host/coolherd_ffi.py`, `host/tests/test_ctl.py`

**Interfaces:**
- Produces (C, public): `void ctl_time_sync_reset(ch_state_t *st);` — clears the forecast (window and daily profile, `fc_init`), the welfare counters (`wel_init`), the log slot being accumulated (`log_init`) and the "previous sample" time, and keeps the configuration, ε, μ, the fog cycle, the zone, the pre-cooling flag and the thermostat state.
- Produces (Python): `Controller.time_sync_reset()`.
- Changes: on an invalid sample `ctl_step` reports `zone` as the zone held before the fault. Nothing else in the fail-safe output changes.

- [ ] **Step 1: Write the failing tests** (append to `host/tests/test_ctl.py`)

```python
def test_zone_is_held_during_a_sensor_fault():
    outs = feed(ch.Controller(), at(13), [(4000, 2000)] * 3 + [(4000, 2000, False)] * 2 + [(4000, 2000)])
    assert [o.zone for o in outs] == [2] * 6
    assert [(o.fan, o.fog, o.why, o.fault) for o in outs[3:5]] == [(1, 0, ch.WHY_FAILSAFE, 1)] * 2

def test_first_sync_reset_keeps_learning_zone_and_pulse_and_clears_clocked_state():
    cfg = ch.config_default(); cfg.severe_thih_d = 1              # any hot spell counts as a severe day
    c = ch.Controller(cfg)
    before = hold(c, 0, 4000, 2000, 40)[-1]                       # boot-relative time; pulse cycle at k = 9
    c.time_sync_reset()
    o = c.step(40, at(13), 4000, 2000)
    assert o.events & ch.EVT_YIELD_ADVISORY == 0                  # no advisory for the unsynced "day"
    assert (o.zone, o.eps_c, o.mu_c) == (before.zone, before.eps_c, before.mu_c)
    assert (o.fog, o.why) == (0, ch.WHY_OFF_PHASE)                # the cycle carried on: k = 10, not a new pulse
    assert o.thih_today_d <= 1 and o.log_ready == 0               # counters restarted; the partial slot is dropped

def test_without_the_reset_the_same_jump_raises_a_bogus_advisory():
    cfg = ch.config_default(); cfg.severe_thih_d = 1
    c = ch.Controller(cfg); hold(c, 0, 4000, 2000, 40)
    o = c.step(40, at(13), 4000, 2000)
    assert o.events & ch.EVT_YIELD_ADVISORY and o.advisory_day == 3

# Known limitation, pinned on purpose (design section 2 and open question 3). A sensor fault cancels the fog
# cycle, so the next good sample starts a new pulse at once and the 24-sample off phase is skipped.
# Do not "fix" these numbers here: changing fogctl.c is a separate, labelled decision.
def test_known_limitation_fault_recovery_restarts_the_fog_cycle():
    def fog_on(bad_every):
        c = ch.Controller()
        return sum(c.step(k, at(13) + 10 * k, 4000, 2000, bad_every == 0 or k % bad_every != bad_every - 1).fog
                   for k in range(120))
    assert fog_on(0) == 24 and fog_on(8) == 90

def test_known_limitation_the_fan_follows_every_fault_in_cool_air():
    c = ch.Controller()
    assert [c.step(k, at(13) + 10 * k, 2200, 5000, k % 2 == 0).fan for k in range(8)] == [0, 1] * 4
```

- [ ] **Step 2: Run.** `.venv/bin/pytest host/tests/test_ctl.py -q` — expected: the first two tests FAIL; the other three already pass, because they describe today's behaviour.
- [ ] **Step 3: Implement** the two changes in `core/ctl.c`, the prototype and the Python method.
- [ ] **Step 4: Run.** `make test` — expected: all passed.
- [ ] **Step 5: Commit.**

```bash
git add core/include/coolherd.h core/ctl.c host/coolherd_ffi.py host/tests/test_ctl.py
git commit -m "feat(core): hold zone in fault telemetry, first-sync reset; pin fault recovery behaviour"
```

---

### Task 3: Flash model and log ring

**Files:**
- Create: `core/ring.c`, `host/link/flash.py`, `host/node_ffi.py`, `host/tests/test_ring.py`
- Modify: `core/include/coolherd.h`

**Interfaces:**
- Produces (C, public):

```c
#define CH_STORE_BLOCKS   64u
#define CH_BLOCK_WORDS    16u            /* 2 header words + 14 records */
#define CH_BLOCK_RECS     14u
#define CH_RING_FIRST     2u             /* blocks 0 and 1 are the state block, Plan 3 */
#define CH_RING_BLOCKS    62u
typedef struct {
    void *ctx;
    int (*is_blank)(void *ctx, uint8_t block, uint8_t word);                  /* 1 blank, 0 programmed, <0 error */
    int (*read_word)(void *ctx, uint8_t block, uint8_t word, uint32_t *out);  /* 0 ok */
    int (*prog_word)(void *ctx, uint8_t block, uint8_t word, uint32_t v);     /* 0 ok */
    int (*erase_block)(void *ctx, uint8_t block);                             /* 0 ok */
} ch_store_t;
typedef struct {
    const ch_store_t *st;
    uint32_t top;         /* highest sequence ever started, 0 = none */
    uint32_t lo, hi;      /* oldest and newest CLOSED sequence that can be read, 0 = none */
    uint32_t last_slot;
    uint8_t  open, count, synced, sim;
} ch_ring_t;
void ring_init(ch_ring_t *r, const ch_store_t *st);     /* scan; every block found counts as closed */
int  ring_append(ch_ring_t *r, uint32_t slot, uint32_t record, uint8_t synced, uint8_t sim);   /* 0 ok */
void ring_close(ch_ring_t *r);                          /* closes the open block if it holds a record */
int  ring_read(const ch_ring_t *r, uint32_t seq, uint32_t *hdr, uint32_t rec[CH_BLOCK_RECS]);  /* 0 ok */
```

- Produces (Python, `host/link/flash.py`): `class Flash(path: str | None = None)` with `is_blank(block, word) -> bool`, `read(block, word) -> int`, `prog(block, word, value) -> bool`, `erase(block) -> None`, `errors: list[str]`, `blank_reads: int`. With a path, the content and the blank map are loaded at construction and saved after every `prog` and `erase`.
- Produces (Python, `host/node_ffi.py`): `class Ring(flash)` with `append(slot, rec, synced, sim) -> int`, `close()`, `lo`, `hi`, `read(seq) -> tuple[int, list[int]] | None`. It builds a `ch_store_t` whose callbacks call the `Flash` object.

Rules (spec 3.3 "Compact flash log", D4.5):
- Sequence numbers start at 1. Sequence `s` lives in block `CH_RING_FIRST + (s − 1) % CH_RING_BLOCKS`.
- Starting a block: if its word 0 is not blank, erase it; program word 0 with `loghdr_pack(slot, synced, sim)`, then word 1 with the sequence. A block is valid in the scan only if words 0 and 1 are both programmed, the top nibble of word 0 is `0xC`, and the sequence maps to that block index.
- `ring_append` starts a new block when none is open, when the open one has 14 records, when `slot` is not `last_slot + 1`, or when `synced` or `sim` differs from the open block's. Starting a block closes the previous one.
- `hi` is the newest closed sequence; `lo` is the oldest valid closed sequence above `top − 62`. `ring_read` fills blank record positions with `0xFFFFFFFF` (found by blank check, not by reading) and fails for a sequence outside `lo…hi`.
- `Flash.read` of a blank word returns `0x5A5A5A5A` and increments `blank_reads`. `Flash.prog` on a programmed word appends to `errors`, returns False and leaves the word unchanged.

- [ ] **Step 1: Write the failing tests** in `host/tests/test_ring.py`

```python
from host import coolherd_ffi as ch
from host.link.flash import Flash
from host.node_ffi import Ring

BLANK = 0xFFFFFFFF
def rec(i): return ch.lib.logrec_pack(80.0, 81.0, 50.0, 15, i % 8, 0)

def test_flash_model_enforces_the_rules(tmp_path):
    f = Flash(str(tmp_path / "f.bin"))
    assert f.is_blank(5, 0) and f.prog(5, 0, 7) and not f.is_blank(5, 0) and f.read(5, 0) == 7
    assert not f.prog(5, 0, 9) and f.read(5, 0) == 7 and len(f.errors) == 1
    assert f.read(5, 1) == 0x5A5A5A5A and f.blank_reads == 1
    g = Flash(str(tmp_path / "f.bin"))
    assert g.read(5, 0) == 7 and g.is_blank(5, 1)
    g.erase(5); assert g.is_blank(5, 0)

def test_first_block_has_sequence_1_and_the_documented_header():
    f = Flash(); r = Ring(f)
    for i in range(3): assert r.append(1834874 + i, rec(i), 1, 1) == 0
    assert (r.lo, r.hi) == (0, 0)                              # an open block is not offered
    r.close()
    assert (r.lo, r.hi) == (1, 1)
    hdr, words = r.read(1)
    assert hdr == 0xCC1BFF7A and words == [rec(0), rec(1), rec(2)] + [BLANK] * 11 and f.errors == []

def test_a_block_closes_when_full_on_a_slot_gap_and_on_a_flag_change():
    f = Flash(); r = Ring(f)
    for i in range(15): r.append(100 + i, rec(i), 1, 0)        # 14 fill block 1, the 15th opens block 2
    assert r.hi == 1
    r.append(200, rec(0), 1, 0)                                # slot gap -> block 3
    assert r.hi == 2 and r.read(2)[0] == ch.lib.loghdr_pack(114, 1, 0)
    r.append(201, rec(1), 1, 1)                                # source changed -> block 4
    r.append(202, rec(2), 0, 1)                                # sync flag changed -> block 5
    assert r.hi == 4
    r.close(); r.close()                                       # the second close finds nothing open
    assert r.hi == 5 and f.errors == []

def test_the_ring_keeps_the_newest_62_blocks():
    f = Flash(); r = Ring(f)
    for b in range(70):
        r.append(1000 * b, rec(b), 1, 0); r.close()
    assert (r.lo, r.hi) == (9, 70) and r.read(8) is None
    assert r.read(9)[0] == ch.lib.loghdr_pack(8000, 1, 0) and f.errors == []

def test_a_reboot_continues_after_the_highest_sequence_and_never_reopens_a_block():   # Review Focus 2
    f = Flash(); r = Ring(f)
    for i in range(3): r.append(100 + i, rec(i), 1, 0)          # block 1 left open: power cut
    r2 = Ring(f)
    assert (r2.lo, r2.hi) == (1, 1)
    r2.append(103, rec(3), 1, 0); r2.close()                    # the next slot, and still a new block
    assert r2.hi == 2 and r2.read(1)[1][:4] == [rec(0), rec(1), rec(2), BLANK] and f.errors == []

def test_a_torn_header_is_ignored_and_its_block_reused():       # Review Focus 2
    f = Flash(); r = Ring(f)
    r.append(100, rec(0), 1, 0); r.close()
    f.prog(3, 0, ch.lib.loghdr_pack(101, 1, 0))                 # sequence 2's block: word 0 written, word 1 not
    r2 = Ring(f)
    assert r2.hi == 1
    r2.append(101, rec(1), 1, 0); r2.close()
    assert r2.hi == 2 and r2.read(2)[1][0] == rec(1) and f.errors == []

def test_blank_cells_are_never_read():
    f = Flash(); r = Ring(f)
    r.append(100, rec(0), 1, 0); r.close(); r.read(1); Ring(f).read(1)
    assert f.blank_reads == 0
```

- [ ] **Step 2: Run.** `.venv/bin/pytest host/tests/test_ring.py -q` — expected: FAIL, modules missing.
- [ ] **Step 3: Implement** `host/link/flash.py`, `core/ring.c`, the declarations, and the `Ring` class in `host/node_ffi.py` (keep the callback objects referenced from the instance so they are not collected).
- [ ] **Step 4: Run.** `make test` — expected: all passed.
- [ ] **Step 5: Commit.**

```bash
git add core/include/coolherd.h core/ring.c host/link/flash.py host/node_ffi.py host/tests/test_ring.py
git commit -m "feat(core): log ring with flash semantics and a flash model"
```

---

### Task 4: Node — boot, sources, samples, telemetry, timeouts

**Files:**
- Create: `core/node.c`, `host/tests/test_node.py`
- Modify: `core/include/coolherd.h`, `host/node_ffi.py`, `host/tests/util.py`

**Interfaces:**
- Consumes: `ch_ring_t`, `ch_store_t` (Task 3); `ch_stat_t`, `proto_format_*` (Task 1); `ctl_*`.
- Produces (C, public):

```c
enum { CH_TOPIC_TEL = 0, CH_TOPIC_EVT = 1, CH_TOPIC_LOG = 2, CH_TOPIC_STAT = 3, CH_TOPIC_LWT = 4 };
enum { CH_RESET_POWER = 0, CH_RESET_WDT = 1 };
enum { CH_PAT_FOG_REFUSED = 1 << 0, CH_PAT_ALERT = 1 << 1, CH_PAT_FAILSAFE = 1 << 2 };
#define CH_REAL_PERIOD_MS  10000u
#define CH_SIM_TIMEOUT_MS  30000u
typedef struct { uint32_t boot_count, wdt_count; uint8_t reset_cause; } ch_boot_t;
typedef struct {
    void *ctx;
    int  (*publish)(void *ctx, uint8_t topic, const char *line, uint8_t retain);   /* 0 queued; must not block */
    int  (*read_real)(void *ctx, int16_t *t_c, uint16_t *rh_c);                     /* 0 ok */
    void (*set_outputs)(void *ctx, uint8_t fan, uint8_t fog, uint8_t pattern);
    void (*hang)(void *ctx);
    ch_store_t store;
    const char *fw;
} ch_node_io_t;
#define CH_NODE_BYTES 1024u
typedef struct { uint64_t w[CH_NODE_BYTES / 8u]; } ch_node_t;      /* opaque storage */
uint32_t node_size(void);                                          /* sizeof(ch_node_t) */
void node_init(ch_node_t *nd, const ch_node_io_t *io, const ch_boot_t *boot, uint32_t now_ms);
void node_on_connect(ch_node_t *nd, uint32_t now_ms);
void node_on_disconnect(ch_node_t *nd);
void node_on_line(ch_node_t *nd, const char *line, uint32_t now_ms);
void node_tick(ch_node_t *nd, uint32_t now_ms);
```

  `io` must outlive the node. `node.c` holds a `_Static_assert` that its real state fits `ch_node_t`. The node is not re-entrant: all five calls come from one thread or task.
- Produces (Python, `host/node_ffi.py`):

```python
TOPICS = ("tel", "evt", "log", "stat", "lwt")
PAT_FOG_REFUSED, PAT_ALERT, PAT_FAILSAFE = 1, 2, 4
RESET_POWER, RESET_WDT = 0, 1
class Node:
    def __init__(self, flash=None, fw="emu-0.2", real=None, boot=(1, 0, RESET_POWER), now_ms=0): ...
    flash: Flash                            # the one given, or a fresh Flash()
    pub: list[tuple[str, str, bool]]        # (topic name, line, retain), in publish order
    outputs: tuple[int, int, int]           # last (fan, fog, pattern)
    hung: bool
    fail_publish: bool                      # True: publish reports "queue full" and records nothing
    on_publish: "Callable[[str, str, bool], None] | None"
    def connect(self, now_ms): ...
    def disconnect(self): ...
    def line(self, text: str, now_ms): ...
    def tick(self, now_ms): ...
```

  `boot` is `(boot_count, wdt_count, reset_cause)`. `real` is `None` (no sensor: `read_real` fails), a `(t_c, rh_c)` tuple, or a callable returning one of those.
- Produces (tests, `host/tests/util.py`): `kv = host.link.lines.parse_kv`; `lines(node, topic) -> list[str]`; `last(node, topic) -> str`; `codes(node) -> list[str]` (the `code` of every `evt` line); `S(k, t_c=4000, rh_c=2000, t0=at(13)) -> str` giving `f"S;{k};{t0 + 10 * k};{t_c};{rh_c}"`; `tel_line(ctl, n, t, t_c, rh_c, src=b"S", ctl_ch=b"C", valid=True) -> str`, which steps the given `Controller` and formats the result with `proto_format_tel`.

Rules (D4.2, D4.4). Of the command keys only `src` and `reset` act in this task; a `C;` line with any other key is rejected until Task 5.
- `node_init`: `ring_init`; configuration = `ctl_config_default`; source REAL; `ctl_init`; `set_outputs(1, 0, CH_PAT_FAILSAFE)`; publishes nothing.
- `node_on_connect`, in this order: `lwt` `online` retained; `stat` retained; then the boot events not yet sent, `BOOT` and, for a watchdog reset, `WDT_RESET`. `node_on_disconnect` only clears the connected flag.
- Device clock: seconds since `node_init`, advanced from `now_ms` differences so that a wrap of `now_ms` is harmless. Task 5 adds the synced clock.
- REAL: a sample is due on a tick when none has been taken since REAL was entered, or `CH_REAL_PERIOD_MS` have passed since the last. `n` counts from 0 since REAL was entered, `t` is the device clock, a failed `read_real` gives `valid = 0`. The controller is stepped with `learn = 0`.
- SIM: a sample whose `n` and `t` both equal the last processed sample's is a duplicate: the stored telemetry line is published again and nothing is stepped. Any other sample is processed. The controller is stepped with the commanded `learn`. An `S;` line that arrives while the source is not SIM is ignored and counted in `rej`.
- For every processed sample: one `evt` line per set bit of `out.events`, in bit order, each with the sample's `t`, `thi_d` and `gain_d` (`YIELD_ADVISORY` through `proto_format_evt_day` with `out.advisory_day`); then the telemetry line; then `set_outputs(fan, fog, pattern)` with `pattern = (why == 2 ? FOG_REFUSED : 0) | (alert ? ALERT : 0) | (fault ? FAILSAFE : 0)`. A `publish` that reports failure is not retried.
- Node events (`BOOT`, `WDT_RESET`, `SIM_TIMEOUT`, later `SYNC_DONE`) carry `thi=0;gain=0`, the current source letter, and as `t` the device clock in REAL or the last processed sample's `t` in SIM (the device clock if there is none yet).
- `C;src=…`: a change of source closes the ring's open block, runs `ctl_init`, restarts `n`, forgets the last sample and, on entering SIM, starts the timeout from `now_ms`. `C;reset=1` runs `ctl_init` with the current configuration and forgets the last sample.
- Every line whose first character is `C` is answered with one retained `stat`, whether it was applied, rejected or did not parse. Any line that does not parse, or is rejected, increments `rej`.
- SIM timeout: on a tick with `now_ms − (time of the last sample, or of entering SIM) ≥ CH_SIM_TIMEOUT_MS`, publish `SIM_TIMEOUT` (source letter `S`), switch to REAL as above, publish `stat`.
- `stat` fields: `eps` and `mu` from the last processed sample, or `eps0_c` and `mu0_c` after a reset; `lo`, `hi` from the ring; `ack` 0 until Task 6; `ts` 0 until Task 5; `boot`, `wdt` from `ch_boot_t`.

- [ ] **Step 1: Write the failing tests** in `host/tests/test_node.py`

```python
import pytest
from host import coolherd_ffi as ch
from host.node_ffi import Node, PAT_FOG_REFUSED, PAT_ALERT, PAT_FAILSAFE, RESET_WDT
from host.link.lines import parse_tel, events_to_codes
from host.tests.util import at, kv, lines, last, codes, S, tel_line

def sim(n, now=0): n.line("C;src=sim;reset=1", now)

def test_boot_is_real_and_fail_safe_and_announces_itself_on_connect():
    n = Node()
    assert n.outputs == (1, 0, PAT_FAILSAFE) and n.pub == []
    n.connect(0)
    assert n.pub[0] == ("lwt", "online", True) and n.pub[1][0] == "stat" and n.pub[1][2] is True
    st = kv(last(n, "stat"))
    assert (st["fw"], st["src"], st["ctl"], st["ts"], st["boot"], st["wdt"], st["rej"]) == ("emu-0.2", "R", "C", "0", "1", "0", "0")
    assert (st["thr"], st["delta"], st["learn"], st["persist"], st["lo"], st["hi"], st["ack"]) == ("72:78:84", "10", "1", "0", "0", "0", "0")
    assert codes(n) == ["BOOT"]

def test_a_watchdog_boot_says_so():
    n = Node(boot=(4, 1, RESET_WDT)); n.connect(0)
    assert codes(n) == ["BOOT", "WDT_RESET"] and (kv(last(n, "stat"))["boot"], kv(last(n, "stat"))["wdt"]) == ("4", "1")

def test_real_without_a_sensor_is_a_fault_every_10_s():
    n = Node(real=None); n.connect(0); n.tick(100)
    t = parse_tel(last(n, "tel"))
    assert (t.src, t.fault, t.fan, t.fog, t.why, t.n, t.t) == ("R", 1, 1, 0, 5, 0, 0)
    assert {"SENSOR_FAULT", "FAILSAFE_ON"} <= set(codes(n))
    for ms in range(200, 10100, 100): n.tick(ms)
    assert len(lines(n, "tel")) == 1
    n.tick(10100)
    t = parse_tel(last(n, "tel"))
    assert (t.n, t.t) == (1, 10) and n.outputs == (1, 0, PAT_FAILSAFE)

def test_real_never_learns_and_sim_does():
    r = Node(real=(4000, 2000)); r.connect(0)
    for k in range(40): r.tick(100 + 10000 * k)
    assert {parse_tel(l).eps_c for l in lines(r, "tel")} == {50}
    s = Node(); s.connect(0); sim(s)
    for k in range(40): s.line(S(k), 1 + k)
    assert parse_tel(last(s, "tel")).eps_c != 50

def test_sim_samples_give_exactly_the_controllers_lines():
    n = Node(); n.connect(0); sim(n)
    c = ch.Controller(); want = []
    for k in range(40):
        n.line(S(k), 50 + k); want.append(tel_line(c, k, at(13) + 10 * k, 4000, 2000))
    assert lines(n, "tel") == want

def test_events_come_before_their_telemetry_and_outputs_follow_it():
    n = Node(); n.connect(0); sim(n); mark = len(n.pub)
    for k, (t_c, rh_c) in enumerate([(2200, 5000), (4000, 2000), (3300, 9500), (3300, 9500), (2200, 5000)] * 20):
        n.line(S(k, t_c, rh_c), 1 + k)
        new, mark = n.pub[mark:], len(n.pub)
        assert new[-1][0] == "tel" and all(p[0] == "evt" for p in new[:-1])
        t = parse_tel(new[-1][1])
        assert [kv(p[1])["code"] for p in new[:-1]] == events_to_codes(t.events)
        want = (PAT_FOG_REFUSED if t.why == 2 else 0) | (PAT_ALERT if t.zone == 3 else 0) | (PAT_FAILSAFE if t.fault else 0)
        assert n.outputs == (t.fan, t.fog, want)

def test_a_repeated_sample_is_answered_from_memory_and_not_stepped_again():      # Review Focus 1
    n = Node(); n.connect(0); sim(n)
    n.line(S(0), 1); n.line(S(1), 2); first = last(n, "tel")
    n.line(S(1), 3)
    assert last(n, "tel") == first and len(lines(n, "tel")) == 3
    n.line(S(2), 4)
    c = ch.Controller(); c.step(0, at(13), 4000, 2000); c.step(1, at(13) + 10, 4000, 2000)
    assert last(n, "tel") == tel_line(c, 2, at(13) + 20, 4000, 2000)

def test_a_failed_publish_is_not_fatal_and_the_resend_recovers_it():             # Review Focus 1
    n = Node(); n.connect(0); sim(n)
    n.fail_publish = True; n.line(S(0), 1); n.fail_publish = False
    assert lines(n, "tel") == []
    n.line(S(0), 2)
    assert lines(n, "tel") == [tel_line(ch.Controller(), 0, at(13), 4000, 2000)]

def test_reset_forgets_the_last_sample():
    n = Node(); n.connect(0); sim(n); n.line(S(0), 1); n.line(S(1), 2)
    n.line("C;reset=1", 3); n.line(S(1), 4)
    assert last(n, "tel") == tel_line(ch.Controller(), 1, at(13) + 10, 4000, 2000)

def test_a_sample_outside_sim_is_ignored_and_counted():
    n = Node(); n.connect(0); n.line(S(0), 1)
    assert lines(n, "tel") == []
    n.line("C;reset=1", 2); assert kv(last(n, "stat"))["rej"] == "1"

def test_sim_timeout_falls_back_to_real():
    n = Node(); n.connect(0); sim(n, 1000)
    n.line(S(0), 20000)
    n.tick(49900); assert kv(last(n, "stat"))["src"] == "S"
    n.tick(50000)
    assert codes(n)[-1] == "SIM_TIMEOUT" and kv(lines(n, "evt")[-1])["src"] == "S" and kv(last(n, "stat"))["src"] == "R"
    n.tick(50100); assert (parse_tel(last(n, "tel")).src, parse_tel(last(n, "tel")).n) == ("R", 0)

def test_the_millisecond_clock_may_wrap():                                       # Review Focus 4
    base = 0xFFFFF000; M = 0xFFFFFFFF
    n = Node(real=None, now_ms=base); n.connect(base); n.tick((base + 100) & M)
    n.tick((base + 10000) & M); assert len(lines(n, "tel")) == 1
    n.tick((base + 10100) & M)
    assert (parse_tel(last(n, "tel")).n, parse_tel(last(n, "tel")).t) == (1, 10)
    sim(n, (base + 11000) & M)
    n.tick((base + 40900) & M); assert kv(last(n, "stat"))["src"] == "S"
    n.tick((base + 41000) & M); assert kv(last(n, "stat"))["src"] == "R"

@pytest.mark.parametrize("junk", ["", "hello", "S;1;2", "A;x", "Q;1", "S;" + "1" * 300])
def test_garbage_is_counted_and_otherwise_ignored(junk):                         # Review Focus 3
    n = Node(); n.connect(0); sim(n); before = len(n.pub)
    n.line(junk, 5)
    assert len(n.pub) == before
    n.line("C;reset=1", 6); assert kv(last(n, "stat"))["rej"] == "1"
```

- [ ] **Step 2: Run.** `.venv/bin/pytest host/tests/test_node.py -q` — expected: FAIL, `Node` missing.
- [ ] **Step 3: Implement** `core/node.c`, the declarations, the `Node` class and the test helpers.
- [ ] **Step 4: Run.** `make test` — expected: all passed.
- [ ] **Step 5: Commit.**

```bash
git add core/include/coolherd.h core/node.c host/node_ffi.py host/tests/util.py host/tests/test_node.py
git commit -m "feat(core): board node with sources, lock-step samples and timeouts"
```

---

### Task 5: Node — the full command set, validation, device time

**Files:**
- Create: `host/tests/test_node_cmd.py`
- Modify: `core/node.c`

**Interfaces:**
- Consumes: Task 4's node; `ctl_time_sync_reset` (Task 2).
- Produces: no new symbols. `node_on_line` now handles every key of `ch_cmd_t`.

Rules (D4.2 command table, D4.4):
- A `C;` line is validated completely before anything is applied. Rejected when: `src=demo`; any threshold outside 50…110; thresholds not strictly ascending; two neighbours less than 2 apart; `delta` above 100; `time` below 1 600 000 000. A rejected line changes nothing.
- Application order: `src`, `ctl`, `thr`, `delta`, `learn`, `persist`, `time`, `reset`, `sync` (Task 6), `fault`, `hang`. `stat` is published after everything has been applied and before `hang()` is called.
- `ctl`, `thr`, `delta`, `learn`, `persist` survive a source change, a SIM timeout and `reset=1`. `delta` sets `delta_d` only. A `ctl` change goes through `ctl_set_config` (which resets the controller) and forgets the last sample.
- `time=e`: the device clock becomes `e` at that `now_ms` and advances from there; `ts` becomes 1. If this is the first `time` since boot and the source is REAL, `ctl_time_sync_reset` is called. In SIM nothing is reset.
- `fault=sensor`: the next 6 processed samples, in any source, are stepped with `valid = 0`. `reset=1` clears the remaining count.
- `hang=1`: calls `io->hang`.

- [ ] **Step 1: Write the failing tests** in `host/tests/test_node_cmd.py`

```python
import pytest
from host import coolherd_ffi as ch
from host.node_ffi import Node
from host.link.lines import parse_tel
from host.tests.util import at, kv, lines, last, S, tel_line

def test_a_setup_line_is_applied_whole_and_answered_with_one_stat():
    n = Node(); n.connect(0); k = len(lines(n, "stat"))
    n.line("C;src=sim;ctl=thermo;thr=70:76:82;delta=25;learn=0;persist=1;reset=1", 10)
    st = kv(last(n, "stat"))
    assert len(lines(n, "stat")) == k + 1
    assert (st["src"], st["ctl"], st["thr"], st["delta"], st["learn"], st["persist"], st["rej"]) == ("S", "H", "70:76:82", "25", "0", "1", "0")

@pytest.mark.parametrize("line", ["C;thr=50:52:110;delta=0", "C;delta=100", "C;thr=72:74:76"])
def test_boundary_values_are_accepted(line):
    n = Node(); n.connect(0); n.line(line, 1)
    assert kv(last(n, "stat"))["rej"] == "0"

@pytest.mark.parametrize("line", ["C;thr=78:72:84", "C;thr=72:73:84", "C;thr=72:72:84", "C;thr=49:78:84", "C;thr=72:78:111",
                                  "C;delta=101", "C;src=demo", "C;time=1599999999", "C;ctl=timer;thr=72:73:84",
                                  "C;persist=1;delta=101", "C;bogus=1", "C;reset=0"])
def test_an_invalid_command_changes_nothing_and_is_counted(line):                 # Review Focus 3
    n = Node(); n.connect(0); before = kv(last(n, "stat")); k = len(lines(n, "stat"))
    n.line(line, 10)
    after = kv(last(n, "stat"))
    assert len(lines(n, "stat")) == k + 1 and after.pop("rej") == "1" and before.pop("rej") == "0" and after == before

def test_settings_survive_a_source_change_and_the_controller_state_does_not():
    n = Node(real=(4000, 2000)); n.connect(0)
    n.line("C;src=sim;thr=70:76:82;delta=25;reset=1", 0)
    for k in range(40): n.line(S(k), 1 + k)
    assert parse_tel(last(n, "tel")).eps_c != 50
    n.line("C;src=real", 100); n.tick(200)
    st = kv(last(n, "stat"))
    assert (st["src"], st["thr"], st["delta"], st["learn"]) == ("R", "70:76:82", "25", "1")
    assert (parse_tel(last(n, "tel")).eps_c, parse_tel(last(n, "tel")).n) == (50, 0)

def test_the_commanded_controller_and_gate_reach_the_core():
    n = Node(); n.connect(0); n.line("C;src=sim;ctl=thi;delta=40;reset=1", 0)
    cfg = ch.config_default(); cfg.ctl = ch.CTL_THI; cfg.delta_d = 40
    c = ch.Controller(cfg); want = []
    for k in range(40):
        n.line(S(k), 1 + k); want.append(tel_line(c, k, at(13) + 10 * k, 4000, 2000, ctl_ch=b"I"))
    assert lines(n, "tel") == want

def test_a_controller_change_forgets_the_last_sample():
    n = Node(); n.connect(0); n.line("C;src=sim;reset=1", 0); n.line(S(0), 1); n.line(S(1), 2)
    n.line("C;ctl=timer", 3); n.line(S(1), 4)
    cfg = ch.config_default(); cfg.ctl = ch.CTL_TIMER
    assert last(n, "tel") == tel_line(ch.Controller(cfg), 1, at(13) + 10, 4000, 2000, ctl_ch=b"T")

def test_time_sync_in_real_sets_the_clock():
    n = Node(real=(2500, 5000)); n.connect(0); n.tick(100)
    assert parse_tel(last(n, "tel")).t == 0
    n.line("C;time=1651390200", 5000)                       # at(13)
    assert kv(last(n, "stat"))["ts"] == "1"
    n.tick(10100); assert parse_tel(last(n, "tel")).t == 1651390205
    n.line("C;time=1651393800", 12000)                      # a later correction moves the clock again
    n.tick(20100); assert parse_tel(last(n, "tel")).t == 1651393808

def test_time_sync_during_sim_does_not_disturb_the_run():
    n = Node(); n.connect(0); n.line("C;src=sim;reset=1", 0); c = ch.Controller(); want = []
    for k in range(20):
        if k == 10: n.line("C;time=1651390200", 2 * k)
        n.line(S(k), 2 * k + 1); want.append(tel_line(c, k, at(13) + 10 * k, 4000, 2000))
    assert lines(n, "tel") == want and kv(last(n, "stat"))["ts"] == "1"

def test_fault_command_makes_six_samples_invalid_then_clears():
    n = Node(); n.connect(0); n.line("C;src=sim;reset=1", 0); n.line("C;fault=sensor", 1)
    for k in range(8): n.line(S(k), 2 + k)
    assert [parse_tel(l).fault for l in lines(n, "tel")] == [1] * 6 + [0] * 2

def test_hang_is_reported_after_the_stat():
    n = Node(); n.connect(0); k = len(lines(n, "stat"))
    n.line("C;hang=1", 5)
    assert n.hung and len(lines(n, "stat")) == k + 1
```

- [ ] **Step 2: Run.** `.venv/bin/pytest host/tests/test_node_cmd.py -q` — expected: FAIL (keys other than `src` and `reset` are still rejected).
- [ ] **Step 3: Implement** in `core/node.c`.
- [ ] **Step 4: Run.** `make test` — expected: all passed.
- [ ] **Step 5: Commit.**

```bash
git add core/node.c host/tests/test_node_cmd.py
git commit -m "feat(core): node command set with validation and device time"
```

---

### Task 6: Node — log storage, sync and acknowledgement

**Files:**
- Create: `host/tests/test_node_sync.py`
- Modify: `core/include/coolherd.h`, `core/node.c`

**Interfaces:**
- Consumes: Tasks 3, 4, 5.
- Produces (C, public): `#define CH_SYNC_WAIT_MS 5000u`, `#define CH_SYNC_REPEATS 3u`.

Rules (D4.5):
- When a processed sample has `log_ready`, the record is appended with `ring_append(log_slot, log_record, synced, sim)` if the source is REAL, or if it is SIM and `persist` is 1. `sim` is 1 in SIM. `synced` is 1 in SIM and `ts` in REAL.
- A sync pass is started by `node_on_connect`, by `C;sync=1` (after `ring_close`), by a block closing while connected, and by an `A;` that leaves the acknowledged sequence below `hi`. Starting a pass sets "next to send" to `ack + 1` and the repeat count to 0.
- On each tick while connected and a pass is active: if "next to send" ≤ `hi`, publish that block on `log` with 14 record words and advance (a failed publish is tried again on the next tick). When the last block has been sent, wait from that moment. If `CH_SYNC_WAIT_MS` pass with `ack < hi`: after fewer than `CH_SYNC_REPEATS` repeats, send again from `ack + 1`; otherwise end the pass silently.
- A pass ends with one `SYNC_DONE` event as soon as `ack == hi`: on the tick for a pass that has nothing to send, on the `A;` line otherwise.
- `A;s`: `ack` becomes `s` limited to `max(lo, 1) − 1 … hi` (0 when the ring is empty). It may go down. No `stat` is published for an `A;` line.
- The acknowledged sequence is in RAM only; after `node_init` it is 0.

- [ ] **Step 1: Write the failing tests** in `host/tests/test_node_sync.py`

```python
from host import coolherd_ffi as ch
from host.node_ffi import Node
from host.link.lines import parse_log
from host.tests.util import at, kv, lines, last, codes

SLOT0 = at(13) // 900                                   # 1834878; at(13) is a slot boundary
BLANK = 0xFFFFFFFF

def fill(n, count, now, step_s=900, first=0, base=at(13)):
    """One sample per slot: every sample closes the slot before it. step_s=1800 leaves a slot gap each time."""
    for i in range(count): n.line(f"S;{first + i};{base + step_s * i};3000;5000", now)

def ticks(n, start, stop, step=100):
    for ms in range(start, stop, step): n.tick(ms)

def seqs(n, since=0): return [parse_log(l)[0] for l in lines(n, "log")[since:]]

def persisted():
    n = Node(); n.connect(0); n.tick(50)                # the empty connect pass ends here
    n.line("C;src=sim;persist=1;reset=1", 60); fill(n, 20, 65); n.line("C;sync=1", 70)
    return n                                            # 19 records: block 1 full (14), block 2 with 5

def test_sim_records_are_stored_only_with_persist():
    n = Node(); n.connect(0); n.line("C;src=sim;reset=1", 1); fill(n, 20, 2); n.line("C;sync=1", 3)
    assert kv(last(n, "stat"))["hi"] == "0" and n.flash.errors == []
    m = persisted(); st = kv(last(m, "stat"))
    assert (st["lo"], st["hi"], st["ack"]) == ("1", "2", "0") and m.flash.errors == []

def test_sync_sends_unacknowledged_blocks_one_per_tick_and_finishes_on_the_ack():
    n = persisted(); ticks(n, 100, 400)
    got = [parse_log(l) for l in lines(n, "log")]
    assert [g[0] for g in got] == [1, 2]
    assert got[0][1] == ch.lib.loghdr_pack(SLOT0, 1, 1) and got[1][1] == ch.lib.loghdr_pack(SLOT0 + 14, 1, 1)
    assert BLANK not in got[0][2] and got[1][2][5:] == [BLANK] * 9 and BLANK not in got[1][2][:5]
    done = codes(n).count("SYNC_DONE")
    n.line("A;1", 500); assert codes(n).count("SYNC_DONE") == done
    n.line("A;2", 600); assert codes(n).count("SYNC_DONE") == done + 1
    n.line("C;learn=1", 700); assert kv(last(n, "stat"))["ack"] == "2"

def test_unacknowledged_blocks_are_resent_three_times_and_then_the_node_waits():
    n = persisted(); ticks(n, 100, 40000)
    assert seqs(n) == [1, 2] * 4
    n.line("A;1", 40000); ticks(n, 40100, 40500)         # an acknowledgement below hi starts a new pass
    assert seqs(n, 8) == [2]

def test_a_block_that_closes_while_connected_is_sent_without_being_asked():
    n = Node(); n.connect(0); n.tick(50); n.line("C;src=sim;persist=1;reset=1", 60)
    fill(n, 16, 65); ticks(n, 100, 300)
    assert seqs(n) == [1]

def test_nothing_is_sent_while_disconnected_and_everything_on_reconnect():
    n = Node(); n.connect(0); n.tick(50); n.disconnect()
    n.line("C;src=sim;persist=1;reset=1", 60); fill(n, 16, 65); ticks(n, 100, 1000)
    assert lines(n, "log") == []
    n.connect(1000); ticks(n, 1100, 1300)
    assert seqs(n) == [1]

def test_acknowledgements_are_clamped_and_may_go_down():                          # Review Focus 3
    n = Node(); n.connect(0); n.tick(50); n.line("C;src=sim;persist=1;reset=1", 60)
    fill(n, 71, 65, step_s=1800); n.line("C;sync=1", 70)  # 70 records, each in its own block
    st = kv(last(n, "stat")); assert (st["lo"], st["hi"]) == ("9", "70")
    n.line("A;999999", 80); n.line("C;learn=1", 81); assert kv(last(n, "stat"))["ack"] == "70"
    k = len(lines(n, "log"))
    n.line("A;0", 90); ticks(n, 100, 300)
    assert seqs(n, k)[:2] == [9, 10]
    n.line("C;learn=1", 400); assert kv(last(n, "stat"))["ack"] == "8" and n.flash.errors == []

def test_real_log_marks_unsynced_time_and_starts_a_new_block_at_the_first_sync():  # Review Focus 4
    n = Node(real=(3000, 5000)); n.connect(0)
    for k in range(200): n.tick(100 + 10000 * k)          # 2000 s since boot: slots 0 and 1 closed, slot 2 partial
    n.line("C;time=1651390200", 2_000_000)                # the partial unsynced slot is dropped
    for k in range(200, 400): n.tick(100 + 10000 * k)     # slots SLOT0 and SLOT0 + 1 closed
    k = len(lines(n, "log"))
    n.line("C;sync=1", 3_990_150); ticks(n, 3_990_200, 3_990_500)
    got = [parse_log(l) for l in lines(n, "log")[k:]]
    assert [(g[0], g[1]) for g in got] == [(1, ch.lib.loghdr_pack(0, 0, 0)), (2, ch.lib.loghdr_pack(SLOT0, 1, 0))]
    assert [sum(w != BLANK for w in g[2]) for g in got] == [2, 2] and n.flash.errors == []

def test_a_later_time_jump_closes_the_slot_instead_of_dropping_it():
    n = Node(real=(3000, 5000)); n.connect(0); n.line("C;time=1651390200", 0)
    for k in range(50): n.tick(100 + 10000 * k)           # part of slot SLOT0
    n.line("C;time=1651397400", 495_000)                  # two hours later: slot SLOT0 + 8
    for k in range(50, 60): n.tick(100 + 10000 * k)
    k = len(lines(n, "log"))
    n.line("C;sync=1", 590_150); ticks(n, 590_200, 590_500)
    got = [parse_log(l) for l in lines(n, "log")[k:]]
    assert [g[1] for g in got] == [ch.lib.loghdr_pack(SLOT0, 1, 0)] and sum(w != BLANK for w in got[0][2]) == 1

def test_a_power_cycle_offers_every_closed_block_again_and_carries_on():           # Review Focus 2
    a = persisted(); ticks(a, 100, 400); a.line("A;2", 500)
    b = Node(flash=a.flash, boot=(2, 0, 0)); b.connect(0); ticks(b, 100, 400)
    assert seqs(b) == [1, 2]
    b.line("C;src=sim;persist=1;reset=1", 500); fill(b, 3, 550, first=100, base=at(20)); b.line("C;sync=1", 600)
    st = kv(last(b, "stat")); assert (st["lo"], st["hi"], st["boot"]) == ("1", "3", "2") and b.flash.errors == []
```

- [ ] **Step 2: Run.** `.venv/bin/pytest host/tests/test_node_sync.py -q` — expected: FAIL (`hi` stays 0, no `log` lines).
- [ ] **Step 3: Implement** in `core/node.c`.
- [ ] **Step 4: Run.** `make test` — expected: all passed, including every test of Tasks 4 and 5 unchanged.
- [ ] **Step 5: Commit.**

```bash
git add core/include/coolherd.h core/node.c host/tests/test_node_sync.py
git commit -m "feat(core): node log storage, sync passes and acknowledgement"
```

---

### Task 7: Broker, MQTT link and labels

**Files:**
- Create: `requirements.txt`, `host/link/labels.py`, `host/link/broker.py`, `host/link/mqtt.py`, `host/tests/test_broker.py`
- Modify: `host/tests/conftest.py`

**Interfaces:**
- Produces (`host/link/labels.py`):

```python
SIL = "SIL: same C source on PC, shed simulated"
HIL = "HIL: controller on RA6E2, shed simulated"
REAL = "REAL SENSOR: HS4001 on RA6E2, no shed attached"
EMU_REAL = "EMULATOR: no sensor, value from the command line"
def label_for(fw: str, src: str) -> str: ...     # ("emu-…","S")->SIL, ("ra6e2-…","S")->HIL, ("ra6e2-…","R")->REAL, ("emu-…","R")->EMU_REAL; else ValueError
```

- Produces (`host/link/mqtt.py`):

```python
NAMES = ("in", "tel", "evt", "log", "stat", "lwt")
class LinkError(RuntimeError): ...
@dataclass(frozen=True)
class Settings:
    host: str; port: int; user: str; password: str; ws_port: int | None = None
def from_env() -> Settings: ...                  # LinkError naming the missing variable
def topic(user: str, name: str) -> str: ...      # f"{user}/ch/{name}"; ValueError for a name not in NAMES or a user that is empty or has / + # or whitespace
class Link:
    def __init__(self, settings: Settings, client_id: str, will: tuple[str, str] | None = None, transport: str = "tcp"): ...
    def start(self, subscribe: tuple[str, ...] = (), timeout: float = 5.0) -> None: ...
    def publish(self, name: str, line: str, retain: bool = False) -> None: ...
    def get(self, timeout: float) -> tuple[str, str] | None: ...     # next (name, line) received, in arrival order
    def stop(self) -> None: ...                  # clean disconnect: no last-will
    def abort(self) -> None: ...                 # closes the socket with no DISCONNECT: the broker publishes the last-will
```

  `will` is `(name, line)` and is registered retained. `transport="websockets"` connects to `settings.ws_port`. `start` raises `LinkError("broker refused the connection: <reason>")` when the broker answers with a failure code and `LinkError("no broker at <host>:<port>")` when nothing answers within `timeout`; it returns only when connected and subscribed. Received payloads that are not ASCII are dropped.
- Produces (`host/link/broker.py`):

```python
@dataclass
class Broker:
    dir: Path; settings: Settings; proc: subprocess.Popen
def write_config(dir: Path, port: int, ws_port: int, user: str, password: str, bind: str = "127.0.0.1") -> Path: ...
def start(dir: Path, port: int = 0, ws_port: int = 0, user: str = "coolherd", password: str | None = None,
          bind: str = "127.0.0.1") -> Broker: ...   # 0 picks a free port; None makes a random password; returns once the port accepts
def stop(b: Broker) -> None: ...
```

  CLI: `python -m host.link.broker --dir DIR [--bind ADDR] [--port N] [--ws-port N]`, user and password from the environment, runs until interrupted.
- Produces (fixture, `host/tests/conftest.py`): session-scoped `broker` yielding a `Broker` started in a temporary directory and stopped at the end. If the `mosquitto` binary is not found: `pytest.skip` when `COOLHERD_NO_BROKER=1`, otherwise `pytest.fail("mosquitto not found: install the mosquitto package, or set COOLHERD_NO_BROKER=1 to skip broker tests")`.

Rules (D4.10):
- The configuration file holds exactly these directives: `per_listener_settings false`, `allow_anonymous false`, `password_file <dir>/passwd`, `persistence false`, `log_dest stderr`, `listener <port> <bind>`, then `listener <ws_port> <bind>` followed by `protocol websockets`.
- The password file is made with `mosquitto_passwd -b -c`, mode 0600; the configuration file never contains the password.

- [ ] **Step 1: Install the client (needs the user's yes).** Create `requirements.txt` with three lines, `pytest`, `matplotlib`, `paho-mqtt>=2.1,<3`, then run `uv pip install --python .venv/bin/python -r requirements.txt`. Expected: `.venv/bin/python -c "import paho.mqtt.client as m; print(m.CallbackAPIVersion.VERSION2)"` prints the enum member. Use the version-2 callback API throughout and read the installed package's docstrings for the exact callback signatures.

- [ ] **Step 2: Write the failing tests** in `host/tests/test_broker.py`

```python
import dataclasses, socket, pytest
from host.link import broker as br, labels
from host.link.mqtt import Link, LinkError, Settings, topic, from_env

def test_labels():
    assert labels.label_for("emu-0.2", "S") == "SIL: same C source on PC, shed simulated"
    assert labels.label_for("ra6e2-1.0", "S") == "HIL: controller on RA6E2, shed simulated"
    assert labels.label_for("ra6e2-1.0", "R") == "REAL SENSOR: HS4001 on RA6E2, no shed attached"
    assert labels.label_for("emu-0.2", "R") == "EMULATOR: no sensor, value from the command line"
    for fw, src in [("fw-1", "S"), ("", "S"), ("emu-0.2", "D"), ("EMU-0.2", "S")]:
        with pytest.raises(ValueError): labels.label_for(fw, src)
    assert all("measured" not in t.lower() for t in (labels.SIL, labels.HIL, labels.REAL, labels.EMU_REAL))

def test_topics():
    assert topic("coolherd", "tel") == "coolherd/ch/tel"
    for user, name in [("a/b", "tel"), ("a+", "tel"), ("a#", "tel"), ("a b", "tel"), ("", "tel"), ("a", "bogus")]:
        with pytest.raises(ValueError): topic(user, name)

def test_settings_from_env_need_a_user_and_password(monkeypatch):
    for v in ("COOLHERD_MQTT_HOST", "COOLHERD_MQTT_PORT", "COOLHERD_MQTT_USER", "COOLHERD_MQTT_PASS"):
        monkeypatch.delenv(v, raising=False)
    with pytest.raises(LinkError, match="COOLHERD_MQTT_USER"): from_env()
    monkeypatch.setenv("COOLHERD_MQTT_USER", "u"); monkeypatch.setenv("COOLHERD_MQTT_PASS", "p")
    assert from_env() == Settings("127.0.0.1", 1883, "u", "p")

def test_config_file_has_auth_and_both_listeners_and_no_password(tmp_path):
    text = br.write_config(tmp_path, 1883, 9001, "u", "s3cret").read_text()
    for want in ["allow_anonymous false", "listener 1883 127.0.0.1", "listener 9001 127.0.0.1", "protocol websockets", "persistence false"]:
        assert want in text
    assert "s3cret" not in text and "s3cret" not in (tmp_path / "passwd").read_text()

def test_round_trip_and_arrival_order(broker):
    a = Link(broker.settings, "a"); a.start(subscribe=("tel", "evt"))
    b = Link(broker.settings, "b"); b.start()
    b.publish("evt", "code=ZONE"); b.publish("tel", "n=1"); b.publish("tel", "n=2")
    assert [a.get(2.0) for _ in range(3)] == [("evt", "code=ZONE"), ("tel", "n=1"), ("tel", "n=2")] and a.get(0.2) is None
    a.stop(); b.stop()

def test_websocket_listener_carries_the_same_messages(broker):
    a = Link(broker.settings, "ws", transport="websockets"); a.start(subscribe=("tel",))
    b = Link(broker.settings, "tcp"); b.start(); b.publish("tel", "n=7")
    assert a.get(2.0) == ("tel", "n=7"); a.stop(); b.stop()

def test_retained_status_and_last_will(broker):
    dev = Link(broker.settings, "dev", will=("lwt", "offline")); dev.start()
    dev.publish("lwt", "online", retain=True); dev.publish("stat", "fw=emu-0.2", retain=True)
    late = Link(broker.settings, "late"); late.start(subscribe=("lwt", "stat"))
    assert {late.get(2.0), late.get(2.0)} == {("lwt", "online"), ("stat", "fw=emu-0.2")}
    dev.abort()
    assert late.get(5.0) == ("lwt", "offline"); late.stop()

def test_a_wrong_password_or_a_missing_broker_is_a_clear_error_not_a_hang(broker):   # Review Focus 5
    bad = dataclasses.replace(broker.settings, password="wrong")
    with pytest.raises(LinkError, match="refused"): Link(bad, "x").start(timeout=3.0)
    s = socket.socket(); s.bind(("127.0.0.1", 0)); port = s.getsockname()[1]; s.close()
    with pytest.raises(LinkError, match="no broker"): Link(dataclasses.replace(broker.settings, port=port), "y").start(timeout=2.0)
```

- [ ] **Step 3: Run.** `.venv/bin/pytest host/tests/test_broker.py -q` — expected: FAIL, modules missing.
- [ ] **Step 4: Implement** the three modules and the fixture. The fixture's `Broker.settings` carries the WebSocket port.
- [ ] **Step 5: Run.** `make test` — expected: all passed. Then check with `ss -ltn | grep 1883` that the system service's listener is as before, and with `pgrep -a mosquitto` that no broker started by the tests is left running.
- [ ] **Step 6: Commit.**

```bash
git add requirements.txt host/link/labels.py host/link/broker.py host/link/mqtt.py host/tests/test_broker.py host/tests/conftest.py
git commit -m "feat(link): private broker, MQTT link wrapper, labels"
```

---

### Task 8: Board emulator

**Files:**
- Create: `host/link/emu.py`, `host/tests/test_emu.py`
- Modify: `host/tests/conftest.py`

**Interfaces:**
- Consumes: `Node` (Tasks 4–6), `Flash` (Task 3), `Link`, `Settings` (Task 7).
- Produces:

```python
FW = "emu-0.2"
def parse_real(text: str) -> tuple[int, int]: ...      # "25.0:50.0" -> (2500, 5000); ValueError outside -10..60 degC or 0..100 %
class Emulator:
    def __init__(self, settings: Settings, flash_path: str | None = None, real: tuple[int, int] | None = None,
                 wdt_s: float = 35.0, drop: "Callable[[str, str, str], bool] | None" = None): ...
    def start(self) -> None: ...                        # returns once connected and the first stat is published
    def stop(self) -> None: ...                         # clean stop
    def abort(self) -> None: ...                        # process death: socket closed, the last-will fires
    def inject(self, line: str) -> None: ...            # handled as if it had arrived on <u>/ch/in
    node: Node
```

  `drop(direction, name, line)` is called for every inbound line (`direction == "in"`, `name == "in"`) and every publish (`"out"`, with the topic name); returning True discards that message. CLI: `python -m host.link.emu [--flash FILE] [--real T:H] [--wdt-s N]`, settings from the environment.
- Produces (fixture): function-scoped `emu`, an `Emulator(broker.settings)` started before and stopped after the test.

Rules (D4.6):
- One worker thread owns the node: it takes received lines from the `Link`, calls `node.line`, and calls `node.tick` every 100 ms with `time.monotonic()` in milliseconds masked to 32 bits. No other thread touches the node; `inject` puts its line on the same queue.
- The `Link` is created with `will=("lwt", "offline")`. `node.on_publish` forwards to `Link.publish`.
- Boot and watchdog counters: with `flash_path`, kept in `flash_path + ".boot"` as two integers and the boot counter incremented at each start; without, they are 1 and 0.
- Hang: when `node.hung` becomes true the worker stops calling the node and discards received lines, with the connection left open. After `wdt_s` seconds it builds a new `Node` on the same flash with reset cause watchdog and both counters incremented, and calls `connect`. Nothing is published during the hang.

- [ ] **Step 1: Write the failing tests** in `host/tests/test_emu.py`

```python
import time, pytest
from host.link import emu as em
from host.link.lines import parse_kv, parse_tel
from host.link.mqtt import Link

def listen(broker, names):
    l = Link(broker.settings, "t-" + "-".join(names)); l.start(subscribe=names); return l

def collect(link, done, timeout=5.0):
    """Every message up to and including the first one for which done(message) is true."""
    got = []; end = time.monotonic() + timeout
    while time.monotonic() < end:
        m = link.get(0.2)
        if m:
            got.append(m)
            if done(m): return got
    raise AssertionError(f"no matching message; saw {got}")

def wait(link, done, timeout=5.0): return collect(link, done, timeout)[-1]

def drain(link, quiet=0.4):
    while link.get(quiet): pass

def test_parse_real():
    assert em.parse_real("25.0:50.0") == (2500, 5000) and em.parse_real("-5:0") == (-500, 0)
    for bad in ["25", "25:50:1", "x:50", "70:50", "25:101"]:
        with pytest.raises(ValueError): em.parse_real(bad)

def test_a_late_subscriber_sees_the_emulator_online_with_its_firmware_name(broker, emu):
    l = listen(broker, ("lwt", "stat")); got = {}
    while len(got) < 2:
        name, line = wait(l, lambda m: True); got[name] = line
    st = parse_kv(got["stat"])
    assert got["lwt"] == "online" and (st["fw"], st["src"]) == ("emu-0.2", "R"); l.stop()

def test_without_a_sensor_real_mode_is_a_fault(broker, emu):
    l = listen(broker, ("tel",))
    l.publish("in", "C;src=sim;reset=1"); l.publish("in", "C;src=real")      # entering REAL takes a sample at once
    t = parse_tel(wait(l, lambda m: "src=R" in m[1])[1])
    assert (t.fault, t.fan, t.fog, t.why) == (1, 1, 0, 5); l.stop()

def test_a_sample_over_mqtt_is_answered_over_mqtt(broker, emu):
    l = listen(broker, ("tel", "stat")); l.publish("in", "C;src=sim;reset=1")
    wait(l, lambda m: m[0] == "stat" and parse_kv(m[1])["src"] == "S")
    l.publish("in", "S;0;1651390200;4000;2000")
    t = parse_tel(wait(l, lambda m: m[0] == "tel" and "src=S" in m[1])[1])
    assert (t.n, t.t) == (0, 1651390200); l.stop()

def test_a_dead_emulator_goes_offline(broker):
    e = em.Emulator(broker.settings); e.start(); l = listen(broker, ("lwt",))
    wait(l, lambda m: m[1] == "online"); e.abort()
    assert wait(l, lambda m: m[1] == "offline"); l.stop()

def test_a_hang_is_silent_and_ends_in_a_watchdog_boot_not_in_offline(broker):
    e = em.Emulator(broker.settings, wdt_s=1.5); e.start(); l = listen(broker, ("evt", "stat", "lwt", "tel")); drain(l)
    l.publish("in", "C;hang=1")
    wait(l, lambda m: m[0] == "stat")                    # the answer to the command, published before the hang
    quiet = []; end = time.monotonic() + 1.0
    while time.monotonic() < end:
        m = l.get(0.1)
        if m: quiet.append(m)
    assert quiet == []                                   # nothing during the hang, and no last-will
    got = collect(l, lambda m: m[0] == "evt" and "WDT_RESET" in m[1])
    assert ("lwt", "offline") not in got
    assert [parse_kv(m[1])["wdt"] for m in got if m[0] == "stat"] == ["1"]
    e.stop(); l.stop()

def test_stopping_and_starting_on_the_same_flash_file_is_a_power_cycle(broker, tmp_path):   # Review Focus 2
    p = str(tmp_path / "flash.bin")
    e = em.Emulator(broker.settings, flash_path=p); e.start(); l = listen(broker, ("stat",))
    l.publish("in", "C;src=sim;persist=1;reset=1")
    for i in range(20): l.publish("in", f"S;{i};{1651390200 + 900 * i};3000;5000")
    l.publish("in", "C;sync=1")
    assert parse_kv(wait(l, lambda m: parse_kv(m[1])["hi"] == "2")[1])["boot"] == "1"
    e.stop()
    e2 = em.Emulator(broker.settings, flash_path=p); e2.start()
    st = parse_kv(wait(l, lambda m: parse_kv(m[1])["boot"] == "2")[1])
    assert (st["lo"], st["hi"], st["src"]) == ("1", "2", "R") and e2.node.flash.errors == []
    e2.stop(); l.stop()
```

- [ ] **Step 2: Run.** `.venv/bin/pytest host/tests/test_emu.py -q` — expected: FAIL, module missing.
- [ ] **Step 3: Implement** `host/link/emu.py` and the fixture.
- [ ] **Step 4: Run.** `make test` — expected: all passed, the emulator tests in a few seconds.
- [ ] **Step 5: Commit.**

```bash
git add host/link/emu.py host/tests/test_emu.py host/tests/conftest.py
git commit -m "feat(link): board emulator around the C node"
```

---

### Task 9: Lock-step twin over MQTT and the equivalence check

**Files:**
- Create: `host/link/twin.py`, `host/tests/test_twin.py`
- Modify: `host/sil/run.py`, `host/tests/test_run.py`

**Interfaces:**
- Changes (`host/sil/run.py`): `iter_run(weather, shed, cfg, start, days, seed, schedule=None, stepper=None)` and `run(…, stepper=None)`. `stepper(n, t, t_c, rh_c)` returns any object with the attributes `thi_d, thp_d, fc_d, gain_d, eps_c, mu_c, zone, fan, fog, why, events`; when it is `None` the in-process `Controller` is used exactly as now. `write_csv(rows, path, label=LABEL)` writes `# {label}` as the first line.
- Produces (`host/link/twin.py`):

```python
@dataclass
class Result:
    rows: list[Row]; label: str; fw: str; complete: bool; resends: int; rtt_ms: list[float]
def setup_line(cfg, persist: bool = False) -> str: ...     # ValueError if cfg cannot be expressed by commands
def run(settings, weather, shed, cfg, start: int, days: float, seed: int, speed: float = 0.0, persist: bool = False,
        resend_s: float = 2.0, max_resend: int = 5, stat_timeout_s: float = 5.0, out: str | None = None) -> Result: ...
```

  CLI: `python -m host.link.twin --weather PATH --shed cal|demo --ctl coolherd|timer|thermo|thi --days N --seed N --out PATH [--speed K] [--delta-d N] [--no-learn] [--persist]`, settings from the environment. At the end it prints rows, resends, and the round-trip median, 95th percentile and maximum in milliseconds.

Rules (D4.7):
- `setup_line` gives `C;src=sim;ctl=<name>;thr=a:b:c;delta=<delta_d>;learn=<0|1>;persist=<0|1>;reset=1`. It raises `ValueError` naming the field when `cfg` differs from `config_default()` in any field a command cannot set (`use_forecast`, `hyst_d`, `delta_max_d`, `eps0_c`, `mu0_c`, `severe_thih_d`, `tz_offset_s`), and `ValueError` when a threshold is not a multiple of 10.
- Start: subscribe to `tel` and `stat`; wait `stat_timeout_s` for a `stat`, else `LinkError("no stat from the board")`; remember its `rej`; publish the setup line; read `stat` messages until one shows `src=S` and the requested `ctl`, `thr`, `delta`, `learn`, `persist`. A `stat` with a higher `rej` raises `LinkError("the board rejected the setup line")`; none matching within `stat_timeout_s` raises `LinkError`. The label is `label_for(fw, "S")`.
- Per sample: publish `S;n;t;T;H`; wait for a telemetry line whose `n` and `t` match (others are ignored). After `resend_s` without one, publish the same line again; after `max_resend` resends raise `LinkError`. From the matching `stat` onward, a telemetry line or a `stat` showing a source other than `S` raises `LinkError("the board left SIM (SIM_TIMEOUT or a src command)")`.
- Pacing: with `speed > 0`, sample `n + 1` is not published before `10 / speed` seconds after sample `n` was.
- On a `LinkError` after the first row, if `out` is given the rows so far are written with the label `INCOMPLETE after <k> of <count> samples; <label>` and the error is raised again. On success `out` is written with the plain label.

- [ ] **Step 1: Write the failing tests.** Append to `host/tests/test_run.py`:

```python
def test_a_stepper_replaces_the_controller_and_the_label_can_be_given(tmp_path):
    c = ch.Controller(ch.config_default())
    assert sil.run(WX, DEMO_SHED, ch.config_default(), WX.start, 1 / 24, 1, stepper=c.step) == go(ch.CTL_COOLHERD)[:360]
    p = tmp_path / "t.csv"; sil.write_csv(go(ch.CTL_COOLHERD)[:3], str(p), label="HIL: controller on RA6E2, shed simulated")
    assert p.read_text().splitlines()[0] == "# HIL: controller on RA6E2, shed simulated"
```

`host/tests/test_twin.py`:

```python
import time, pytest
from host import coolherd_ffi as ch
from host.link import emu as em, twin
from host.link.mqtt import LinkError
from host.sil import run as sil
from host.twin.sheds import DEMO_SHED
from host.twin.weather import load

WX = load("host/tests/fixtures/wx_small.csv")
def cfg_for(ctl): c = ch.config_default(); c.ctl = ctl; return c

def test_setup_line():
    assert twin.setup_line(cfg_for(ch.CTL_THERMO)) == "C;src=sim;ctl=thermo;thr=72:78:84;delta=10;learn=1;persist=0;reset=1"
    assert twin.setup_line(cfg_for(ch.CTL_THI), persist=True).endswith(";persist=1;reset=1")
    for field, value in [("use_forecast", 0), ("delta_max_d", 20), ("hyst_d", 5), ("tz_offset_s", 0)]:
        c = ch.config_default(); setattr(c, field, value)
        with pytest.raises(ValueError, match=field): twin.setup_line(c)
    c = ch.config_default(); c.thr_d[0] = 725
    with pytest.raises(ValueError): twin.setup_line(c)

@pytest.mark.parametrize("ctl", [ch.CTL_COOLHERD, ch.CTL_TIMER, ch.CTL_THERMO, ch.CTL_THI])
def test_the_mqtt_loop_gives_exactly_the_sil_rows(broker, emu, ctl):
    res = twin.run(broker.settings, WX, DEMO_SHED, cfg_for(ctl), WX.start, 2 / 24, 1)
    assert res.rows == sil.run(WX, DEMO_SHED, cfg_for(ctl), WX.start, 2 / 24, 1)
    assert (res.label, res.fw, res.complete, res.resends) == ("SIL: same C source on PC, shed simulated", "emu-0.2", True, 0)
    assert len(res.rtt_ms) == 720

def test_lost_messages_are_resent_and_change_nothing(broker):                     # Review Focus 1, spec risk 9
    dropped = set()
    def drop(direction, name, line):
        key = None
        if direction == "in" and line.startswith("S;5;"): key = "sample 5"
        if direction == "out" and name == "tel" and line.startswith("n=9;"): key = "telemetry 9"
        if key and key not in dropped:
            dropped.add(key); return True
        return False
    e = em.Emulator(broker.settings, drop=drop); e.start()
    try:
        res = twin.run(broker.settings, WX, DEMO_SHED, cfg_for(ch.CTL_COOLHERD), WX.start, 1 / 24, 1, resend_s=0.2)
    finally:
        e.stop()
    assert res.rows == sil.run(WX, DEMO_SHED, cfg_for(ch.CTL_COOLHERD), WX.start, 1 / 24, 1)
    assert res.resends == 2 and dropped == {"sample 5", "telemetry 9"}

def test_no_board_is_an_error_within_the_timeout(broker):                         # Review Focus 5
    with pytest.raises(LinkError, match="no stat"):
        twin.run(broker.settings, WX, DEMO_SHED, cfg_for(ch.CTL_COOLHERD), WX.start, 1 / 24, 1, stat_timeout_s=1.0)

def test_a_rejected_setup_stops_the_run(broker, emu):
    c = ch.config_default(); c.delta_d = 101
    with pytest.raises(LinkError, match="rejected"): twin.run(broker.settings, WX, DEMO_SHED, c, WX.start, 1 / 24, 1)

def test_a_board_that_leaves_sim_stops_the_run_and_the_trace_says_incomplete(broker, tmp_path):   # Review Focus 5
    holder = {}
    def drop(direction, name, line):
        if direction == "in" and line.startswith("S;20;"): holder["e"].inject("C;src=real")
        return False
    e = holder["e"] = em.Emulator(broker.settings, drop=drop); e.start(); p = tmp_path / "run.csv"
    try:
        with pytest.raises(LinkError, match="left SIM"):
            twin.run(broker.settings, WX, DEMO_SHED, cfg_for(ch.CTL_COOLHERD), WX.start, 1 / 24, 1, resend_s=0.2, out=str(p))
    finally:
        e.stop()
    first = p.read_text().splitlines()[0]
    assert first.startswith("# INCOMPLETE after ") and first.endswith(" of 360 samples; SIL: same C source on PC, shed simulated")
    assert 0 < len(sil.read_csv(str(p))) < 360

def test_pacing(broker, emu):
    t0 = time.monotonic()
    twin.run(broker.settings, WX, DEMO_SHED, cfg_for(ch.CTL_TIMER), WX.start, 5 / 8640, 1, speed=100.0)   # 5 samples, 0.1 s apart
    assert 0.4 <= time.monotonic() - t0 < 3.0
```

- [ ] **Step 2: Run.** `.venv/bin/pytest host/tests/test_run.py host/tests/test_twin.py -q` — expected: FAIL (`stepper` unknown, module missing).
- [ ] **Step 3: Implement** the two changes in `host/sil/run.py` and `host/link/twin.py`.
- [ ] **Step 4: Run.** `make test` — expected: all passed.
- [ ] **Step 5: Run one full day both ways.** With `COOLHERD_MQTT_USER`, `COOLHERD_MQTT_PASS` and `COOLHERD_MQTT_PORT=18830` set in three terminals: `.venv/bin/python -m host.link.broker --dir build/broker --port 18830 --ws-port 19001`; `.venv/bin/python -m host.link.emu`; then `.venv/bin/python -m host.link.twin --weather data/weather/raichur_2022-05-01.csv --shed demo --ctl coolherd --days 1 --seed 1 --out results/link_day.csv` and `.venv/bin/python -m host.sil.run --weather data/weather/raichur_2022-05-01.csv --shed demo --ctl coolherd --days 1 --seed 1 --out results/sil_day.csv`. Expected: `cmp results/link_day.csv results/sil_day.csv` reports no difference; the twin prints 8640 rows, 0 resends and its round-trip times. Put the three round-trip figures in the commit message body; they are PC-to-PC figures and say nothing about the board.
- [ ] **Step 6: Commit.**

```bash
git add host/sil/run.py host/link/twin.py host/tests/test_run.py host/tests/test_twin.py
git commit -m "feat(link): lock-step twin over MQTT, equal to SIL row for row"
```

---

### Task 10: Logger

**Files:**
- Create: `host/link/logger.py`, `host/tests/test_logger.py`

**Interfaces:**
- Consumes: `parse_log`, `parse_kv` (Task 1); `label_for` (Task 7); `Link`; `ch.lib.logrec_unpack`.
- Produces:

```python
@dataclass(frozen=True)
class Rec:
    seq: int; slot: int; t: int | None; synced: int; src: str        # src "S" or "R"; t = slot * 900 when synced
    thi_mean: float; thi_max: float; rh_mean: float; fan_min: int; fog_pulses: int; fault: int
class BlockStore:
    def add(self, seq: int, hdr: int, words: list[int]) -> str: ...  # "new" | "dup" | "conflict"
    def set_lo(self, lo: int) -> None: ...
    def ack(self) -> int: ...
    def missing(self) -> list[int]: ...                              # sequences absent between the base and the highest held
    def lost(self) -> list[int]: ...                                 # sequences below lo, above 0, that were never received
    def records(self) -> list[Rec]: ...                              # written records only, by sequence then position
    def missing_slots(self, first: int, last: int, src: str = "R") -> list[int]: ...   # synced records of that source only
    def write(self, out_dir: str, fw: str) -> list[str]: ...         # paths written
class Logger:
    def __init__(self, settings, out_dir: str, now: "Callable[[], float]" = time.time): ...
    def start(self) -> None: ...
    def stop(self) -> None: ...                                      # writes the files if a firmware name is known
    store: BlockStore; fw: str | None; sync_done: int; bad_lines: int; conflicts: int
```

  CLI: `python -m host.link.logger --out DIR` runs until interrupted and writes on exit; `python -m host.link.logger --out DIR --verify [--slots A B]` reads `blocks.csv`, prints missing sequences, lost sequences and missing slots, and exits 1 if any sequence or slot is missing.

Rules (D4.8):
- A header whose top nibble is not `0xC` is a bad line. `add` returns `"dup"` for identical content and `"conflict"` for a sequence already held with different content; a conflict keeps the first copy.
- Base = `max(lo, 1)`. `ack()` is the highest `s` with every sequence from the base to `s` held, or `base − 1` if the base itself is absent.
- The logger publishes `A;<ack>` on `in` after every `log` line that parsed, including duplicates. A line that does not parse counts in `bad_lines` and is not acknowledged.
- Every `stat`: remember `fw`, call `set_lo(lo)`; if `src=R` and `ts=0`, publish `C;time=<int(now())>` (once per such `stat`). Every `evt` with `code=SYNC_DONE` increments `sync_done`.
- Files in `out_dir`: `blocks.csv` (`seq,hdr,rec`; header as 8 hex digits, record words as 112 hex digits), and one `records_<src>.csv` per source present, with the columns of `Rec`. The first line of each file is `# ` + `label_for(fw, src)`; `blocks.csv` uses source `S` if any block is simulated, else `R`. A sequence in `lost()` is written to `blocks.csv` as `seq,OVERWRITTEN,` so the gap is on record.

- [ ] **Step 1: Write the failing tests** in `host/tests/test_logger.py`

```python
import time, pytest
from host import coolherd_ffi as ch
from host.link import emu as em, twin
from host.link.logger import BlockStore, Logger
from host.link.mqtt import Link
from host.link.lines import parse_kv
from host.twin.sheds import DEMO_SHED
from host.twin.weather import load

R = ch.lib.logrec_pack(87.7, 88.2, 80.0, 15, 3, 0)
def blk(seq, slot, n=14, synced=1, sim=1): return seq, ch.lib.loghdr_pack(slot, synced, sim), [R] * n + [0xFFFFFFFF] * (14 - n)

def until(pred, timeout=10.0):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        if pred(): return
        time.sleep(0.05)
    raise AssertionError("condition not reached")

def stat_field(link, key, want, timeout=5.0):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        m = link.get(0.2)
        if m and m[0] == "stat" and parse_kv(m[1])[key] == want: return
    raise AssertionError(f"no stat with {key}={want}")

def test_ack_is_the_highest_gap_free_sequence():
    s = BlockStore(); assert s.ack() == 0
    assert s.add(*blk(1, 100)) == "new" and s.ack() == 1
    assert s.add(*blk(3, 128)) == "new" and s.ack() == 1 and s.missing() == [2]
    assert s.add(*blk(2, 114)) == "new" and s.ack() == 3 and s.missing() == []

def test_duplicates_are_harmless_and_conflicts_are_caught():
    s = BlockStore(); s.add(*blk(1, 100))
    assert s.add(*blk(1, 100)) == "dup" and s.add(*blk(1, 999)) == "conflict"
    assert s.records()[0].slot == 100

def test_blocks_overwritten_on_the_device_are_put_on_record_and_skipped():        # Review Focus 2
    s = BlockStore(); s.add(*blk(1, 100)); s.set_lo(9)
    assert s.ack() == 8 and s.lost() == [2, 3, 4, 5, 6, 7, 8]
    s.add(*blk(9, 300)); assert s.ack() == 9 and s.missing() == []

def test_records_decode_and_slots_are_checked():
    s = BlockStore(); s.add(*blk(1, 100, sim=0)); s.add(*blk(2, 116, n=2, sim=0)); s.add(*blk(3, 500, synced=0, sim=0))
    r = s.records()
    assert len(r) == 14 + 2 + 14 and (r[0].seq, r[0].slot, r[0].t, r[0].src) == (1, 100, 90000, "R") and r[13].slot == 113
    assert (r[0].thi_mean, r[0].thi_max, r[0].rh_mean, r[0].fan_min, r[0].fog_pulses, r[0].fault) == (87.75, 88.25, 80.0, 15, 3, 0)
    assert r[-1].t is None and r[-1].synced == 0
    assert s.missing_slots(100, 117) == [114, 115] and s.missing_slots(100, 113) == []

def test_files_carry_the_label_and_never_the_word_measured(tmp_path):
    s = BlockStore(); s.add(*blk(1, 100)); s.add(*blk(2, 200, sim=0)); s.set_lo(1)
    paths = s.write(str(tmp_path), "emu-0.2")
    assert sorted(p.rsplit("/", 1)[1] for p in paths) == ["blocks.csv", "records_R.csv", "records_S.csv"]
    assert (tmp_path / "records_S.csv").read_text().splitlines()[0] == "# SIL: same C source on PC, shed simulated"
    assert (tmp_path / "records_R.csv").read_text().splitlines()[0] == "# EMULATOR: no sensor, value from the command line"
    assert all("measured" not in (tmp_path / n).read_text().lower() for n in ("blocks.csv", "records_S.csv", "records_R.csv"))
    with pytest.raises(ValueError): s.write(str(tmp_path), "mystery-1")

def test_a_persisted_run_arrives_complete_and_is_acknowledged(broker, emu, tmp_path):
    lg = Logger(broker.settings, str(tmp_path)); lg.start()
    wx = load("host/tests/fixtures/wx_small.csv")
    twin.run(broker.settings, wx, DEMO_SHED, ch.config_default(), wx.start, 2 / 24, 1, persist=True)   # 8 slots, 7 closed
    c = Link(broker.settings, "cmd"); c.start(subscribe=("stat",)); c.publish("in", "C;sync=1")
    until(lambda: lg.store.ack() == 1 and lg.sync_done >= 1)
    c.publish("in", "C;learn=1"); stat_field(c, "ack", "1")
    lg.stop(); c.stop()
    rows = (tmp_path / "records_S.csv").read_text().splitlines()
    assert rows[0] == "# SIL: same C source on PC, shed simulated" and len(rows) == 2 + 7
    assert (lg.bad_lines, lg.conflicts, lg.store.missing()) == (0, 0, [])

def test_the_logger_gives_an_unsynced_board_the_time(broker, tmp_path):
    e = em.Emulator(broker.settings, real=(2500, 5000)); e.start()
    lg = Logger(broker.settings, str(tmp_path), now=lambda: 1651390200.7); lg.start()
    c = Link(broker.settings, "w"); c.start(subscribe=("stat",))
    stat_field(c, "ts", "1")
    lg.stop(); e.stop(); c.stop()

def test_a_malformed_log_line_is_counted_and_not_acknowledged(broker, tmp_path):   # Review Focus 3
    lg = Logger(broker.settings, str(tmp_path)); lg.start()
    c = Link(broker.settings, "bad"); c.start(subscribe=("in",))
    c.publish("log", "seq=1;hdr=0C1BFF7A;rec=" + "0" * 112); c.publish("log", "seq=1;hdr=CC1BFF7A;rec=xyz")
    until(lambda: lg.bad_lines == 2)
    assert c.get(0.5) is None and lg.store.ack() == 0
    lg.stop(); c.stop()
```

- [ ] **Step 2: Run.** `.venv/bin/pytest host/tests/test_logger.py -q` — expected: FAIL, module missing.
- [ ] **Step 3: Implement** `host/link/logger.py`.
- [ ] **Step 4: Run.** `make test` — expected: all passed.
- [ ] **Step 5: Commit.**

```bash
git add host/link/logger.py host/tests/test_logger.py
git commit -m "feat(link): logger with block acknowledgement, continuity checks and labelled CSV"
```

---

### Task 11: Dashboard logic and the three-language texts

**Files:**
- Create: `dashboard/package.json`, `dashboard/proto.js`, `dashboard/strings.json`, `dashboard/test/proto.test.mjs`, `host/tests/test_strings.py`
- Modify: `Makefile`

**Interfaces:**
- Produces (`dashboard/proto.js`, an ES module with no imports and no DOM access):

```js
export const EVENT_BITS = ['ZONE','FOG_BLOCKED','HEAT_SEVERE','SENSOR_FAULT','FAILSAFE_ON','NIGHT_NO_RECOVERY','YIELD_ADVISORY'];
export const STALE_MS = 30000;
export function parseLine(line)            // {key: value}, or null (empty, bad character, empty field, no '=', repeated key)
export function telView(kv)                // null unless every telemetry key is present and an integer; else
  // {n, t, src, ctl, tC, rh, thi, twC, thp, fc, zone, fan, fog, why, eps, mu, fault, gain, events}
  // tC, rh, twC, eps, mu = value/100; thi, thp, fc, gain = value/10; fan, fog, fault booleans; events = array of names
export function statView(kv)               // null unless fw, src, ctl, thr, delta, ts are present; {fw, src, ctl, thr:[a,b,c], delta, ts}
                                           // delta = value/10, ts boolean
export function banner(fw, src)            // see the table below
export function text(strings, lang, key, vars)   // {text, draft}
export function isStale(lastMs, nowMs)     // nowMs - lastMs > STALE_MS
export function dayToDate(day)             // local day index -> 'YYYY-MM-DD'
```

| `fw` prefix | `src` | `banner` |
|---|---|---|
| `emu-` | `S` | `SIMULATED SHED · CONTROLLER EMULATED ON PC` |
| `ra6e2-` | `S` | `SIMULATED SHED · REAL CONTROLLER` |
| `ra6e2-` | `R` | `REAL SENSOR · REAL CONTROLLER` |
| `emu-` | `R` | `EMULATOR · NO SENSOR` |
| anything else | | `UNKNOWN DEVICE · DO NOT USE THESE VALUES` |

- `text`: looks up `strings.text[key][lang]`, replaces `{name}` with `vars.name`, and returns `draft: true` when `strings.languages[lang].reviewed` is false. An unknown language falls back to `en` with `draft: false`; an unknown key returns `{text: key, draft: false}`.
- Produces (`dashboard/strings.json`): `{"languages": {"en": {"name": "English", "reviewed": true}, "ta": {"name": "தமிழ்", "reviewed": false}, "hi": {"name": "हिन्दी", "reviewed": false}}, "text": {…}}` with exactly the keys and texts of this table:

| key | en | ta (draft) | hi (draft) |
|---|---|---|---|
| `evt.ZONE` | Heat zone changed | வெப்ப மண்டலம் மாறியது | ताप क्षेत्र बदला |
| `evt.FOG_BLOCKED` | Fog refused: the air cannot take enough water | பனித்தெளிப்பு நிறுத்தப்பட்டது: காற்றால் போதுமான நீரை ஏற்க முடியாது | फॉगिंग रोकी गई: हवा पर्याप्त पानी नहीं ले सकती |
| `evt.HEAT_SEVERE` | Severe heat stress: THI 84 or above | கடும் வெப்ப அழுத்தம்: THI 84 அல்லது அதற்கு மேல் | गंभीर ताप तनाव: THI 84 या अधिक |
| `evt.SENSOR_FAULT` | Sensor fault | உணரி பழுது | सेंसर में खराबी |
| `evt.FAILSAFE_ON` | Fail-safe: fans forced on | பாதுகாப்பு நிலை: மின்விசிறிகள் இயக்கப்பட்டன | सुरक्षा स्थिति: पंखे चालू किए गए |
| `evt.SIM_TIMEOUT` | Simulator stopped: back to the real sensor | சிமுலேட்டர் நின்றது: உண்மையான உணரிக்குத் திரும்பியது | सिम्युलेटर रुका: असली सेंसर पर वापसी |
| `evt.NIGHT_NO_RECOVERY` | No night-time recovery: the shed stayed hot overnight | இரவில் குளிர்ச்சி கிடைக்கவில்லை: கொட்டகை இரவு முழுவதும் சூடாகவே இருந்தது | रात में राहत नहीं: शेड रात भर गर्म रहा |
| `evt.YIELD_ADVISORY` | Severe heat day: milk yield may fall around {date} | கடும் வெப்ப நாள்: {date} அளவில் பால் உற்பத்தி குறையலாம் | गंभीर गर्मी का दिन: {date} के आसपास दूध उत्पादन घट सकता है |
| `evt.BOOT` | Controller started | கட்டுப்படுத்தி தொடங்கியது | कंट्रोलर शुरू हुआ |
| `evt.WDT_RESET` | Controller restarted by the watchdog | கண்காணிப்பு நேரக்கருவி கட்டுப்படுத்தியை மறுதொடக்கம் செய்தது | वॉचडॉग ने कंट्रोलर को दोबारा शुरू किया |
| `evt.SYNC_DONE` | Log upload complete | பதிவு பதிவேற்றம் முடிந்தது | लॉग अपलोड पूरा |
| `why.0` | No fog needed | பனித்தெளிப்பு தேவையில்லை | फॉगिंग की ज़रूरत नहीं |
| `why.1` | Fogging | பனித்தெளிப்பு நடக்கிறது | फॉगिंग चालू |
| `why.2` | Fog refused: predicted gain below the limit | பனித்தெளிப்பு மறுக்கப்பட்டது: எதிர்பார்க்கும் பயன் வரம்புக்குக் கீழ் | फॉगिंग अस्वीकृत: अनुमानित लाभ सीमा से कम |
| `why.3` | Pause between fog pulses | தெளிப்புகளுக்கு இடையே இடைவேளை | दो फुहारों के बीच विराम |
| `why.4` | Test pulse to re-learn the shed | கொட்டகையை மீண்டும் கற்க சோதனைத் தெளிப்பு | शेड को दोबारा सीखने के लिए परीक्षण फुहार |
| `why.5` | Fail-safe | பாதுகாப்பு நிலை | सुरक्षा स्थिति |
| `why.6` | Pre-cooling on the forecast | முன்னறிவிப்பின்படி முன்கூட்டியே குளிர்வித்தல் | पूर्वानुमान पर पहले से ठंडा करना |
| `ui.fan_on` | Fans ON | மின்விசிறிகள் இயக்கத்தில் | पंखे चालू |
| `ui.fan_off` | Fans OFF | மின்விசிறிகள் நிறுத்தத்தில் | पंखे बंद |
| `ui.zone` | Zone | மண்டலம் | क्षेत्र |
| `ui.online` | online | இணைப்பில் | ऑनलाइन |
| `ui.offline` | offline | இணைப்பில்லை | ऑफ़लाइन |
| `ui.draft` | draft translation | வரைவு மொழிபெயர்ப்பு | मसौदा अनुवाद |

The Tamil and Hindi columns were drafted without a native reader. Copy them as they are; do not "improve" them and do not set `reviewed` to true.

- [ ] **Step 1: Write the failing tests.** `dashboard/test/proto.test.mjs`:

```js
import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import * as p from '../proto.js';

const SPEC = 'n=4320;t=1651386600;src=S;ctl=C;T=3300;H=8000;thi=877;tw=3001;thp=869;fc=881;z=3;fan=1;fog=0;why=2;eps=61;mu=140;flt=0;g=8;ev=2';
const strings = JSON.parse(readFileSync(new URL('../strings.json', import.meta.url)));

test('parseLine', () => {
  assert.deepEqual(p.parseLine('n=1;src=S;T=-250'), { n: '1', src: 'S', T: '-250' });
  for (const bad of ['', 'n', 'n=1;;t=2', 'n=1;n=2', 'n="1"', 'n=1,t=2', 'n=<b>']) assert.equal(p.parseLine(bad), null);
});
test('telView scales the integers', () => {
  const v = p.telView(p.parseLine(SPEC));
  assert.deepEqual([v.n, v.t, v.src, v.ctl, v.tC, v.rh, v.thi, v.twC, v.thp, v.fc], [4320, 1651386600, 'S', 'C', 33, 80, 87.7, 30.01, 86.9, 88.1]);
  assert.deepEqual([v.zone, v.fan, v.fog, v.why, v.eps, v.mu, v.fault, v.gain, v.events], [3, true, false, 2, 0.61, 1.4, false, 0.8, ['FOG_BLOCKED']]);
});
test('telView refuses incomplete or non-numeric telemetry', () => {
  assert.equal(p.telView(p.parseLine(SPEC.replace(';ev=2', ''))), null);
  assert.equal(p.telView(p.parseLine(SPEC.replace('T=3300', 'T=hot'))), null);
  assert.equal(p.telView(null), null);
});
test('statView', () => {
  const s = p.statView(p.parseLine('fw=emu-0.2;src=S;ctl=C;thr=72:78:84;delta=10;learn=1;persist=0;ts=1;eps=50;mu=100;boot=3;wdt=0;rej=0;lo=981;hi=1042;ack=1040'));
  assert.deepEqual([s.fw, s.src, s.ctl, s.thr, s.delta, s.ts], ['emu-0.2', 'S', 'C', [72, 78, 84], 1, true]);
  assert.equal(p.statView(p.parseLine('fw=emu-0.2')), null);
});
test('banner never lets emulated or simulated data pass as anything else', () => {
  assert.equal(p.banner('emu-0.2', 'S'), 'SIMULATED SHED · CONTROLLER EMULATED ON PC');
  assert.equal(p.banner('ra6e2-1.0', 'S'), 'SIMULATED SHED · REAL CONTROLLER');
  assert.equal(p.banner('ra6e2-1.0', 'R'), 'REAL SENSOR · REAL CONTROLLER');
  assert.equal(p.banner('emu-0.2', 'R'), 'EMULATOR · NO SENSOR');
  for (const [fw, src] of [['x-1', 'S'], ['', 'R'], ['emu-0.2', 'D'], [undefined, 'S']]) {
    assert.equal(p.banner(fw, src), 'UNKNOWN DEVICE · DO NOT USE THESE VALUES');
  }
});
test('text marks unreviewed languages as drafts and falls back safely', () => {
  assert.deepEqual(p.text(strings, 'en', 'evt.SENSOR_FAULT'), { text: 'Sensor fault', draft: false });
  assert.deepEqual(p.text(strings, 'ta', 'evt.SENSOR_FAULT'), { text: 'உணரி பழுது', draft: true });
  assert.equal(p.text(strings, 'hi', 'evt.YIELD_ADVISORY', { date: '2022-05-05' }).text, 'गंभीर गर्मी का दिन: 2022-05-05 के आसपास दूध उत्पादन घट सकता है');
  assert.deepEqual(p.text(strings, 'en', 'evt.NOPE'), { text: 'evt.NOPE', draft: false });
  assert.deepEqual(p.text(strings, 'fr', 'ui.zone'), { text: 'Zone', draft: false });
});
test('staleness and dates', () => {
  assert.equal(p.isStale(0, 30000), false); assert.equal(p.isStale(0, 30001), true);
  assert.equal(p.dayToDate(19117), '2022-05-05');
});
```

`host/tests/test_strings.py`:

```python
import json
from host.link.lines import EVENT_BITS, NODE_EVENTS

S = json.load(open("dashboard/strings.json", encoding="utf-8"))
KEYS = [f"evt.{c}" for c in EVENT_BITS + NODE_EVENTS] + [f"why.{i}" for i in range(7)] + \
       ["ui.fan_on", "ui.fan_off", "ui.zone", "ui.online", "ui.offline", "ui.draft"]

def test_every_code_has_all_three_languages():
    assert sorted(S["text"]) == sorted(KEYS)
    for k in KEYS:
        assert all(S["text"][k][lang].strip() for lang in ("en", "ta", "hi")), k

def test_tamil_is_tamil_and_hindi_is_hindi():
    for k in KEYS:
        assert any("஀" <= c <= "௿" for c in S["text"][k]["ta"]), k
        assert any("ऀ" <= c <= "ॿ" for c in S["text"][k]["hi"]), k

def test_translations_are_still_marked_as_drafts():
    # A native reader on the team changes these flags, and this test, in one reviewed commit. Nobody else does.
    assert S["languages"]["en"]["reviewed"] is True
    assert S["languages"]["ta"]["reviewed"] is False and S["languages"]["hi"]["reviewed"] is False
```

- [ ] **Step 2: Run.** `node --test dashboard/test/` and `.venv/bin/pytest host/tests/test_strings.py -q` — expected: both FAIL, files missing.
- [ ] **Step 3: Implement** `dashboard/package.json` (`{"type": "module", "private": true}`), `dashboard/proto.js`, `dashboard/strings.json`. In the `Makefile`, add `node --test dashboard/test/` as a second command of the `test` target.
- [ ] **Step 4: Run.** `make test` — expected: pytest all passed, then the node tests all passed.
- [ ] **Step 5: Commit.**

```bash
git add dashboard/package.json dashboard/proto.js dashboard/strings.json dashboard/test/proto.test.mjs host/tests/test_strings.py Makefile
git commit -m "feat(dashboard): line parsing, banners and draft alert texts in en/ta/hi"
```

---

### Task 12: Dashboard page, vendored client, run targets

**Files:**
- Create: `dashboard/index.html`, `dashboard/app.js`, `dashboard/style.css`, `dashboard/vendor/mqtt.min.js`, `dashboard/vendor/README.md`, `host/link/README.md`, `host/tests/test_dashboard_files.py`
- Modify: `Makefile`

**Interfaces:**
- Consumes: `dashboard/proto.js`, `dashboard/strings.json` (Task 11); the broker's WebSocket listener (Task 7).
- Produces: `make broker`, `make emu`, `make dashboard`.

Rules (D4.9, D4.10):
- Layout as the sketch in D4.9: a banner row with the connection state and the three language buttons; panels Air, Decision, Alerts; a chart of THI now, THI predicted after fog and the 30-minute forecast, with fan and fog bars under it; a footer with controller, ε, μ, thresholds and Δ.
- Every panel shows in its corner the source letter of the message it last drew, and gets the class `stale` when `isStale` says so. The banner comes from `banner(fw, src)` and is always visible.
- A connection form asks for broker host, WebSocket port (default 9001), user name and password; the values live in `sessionStorage` only. Topics are `<user>/ch/…`.
- The page keeps the last 360 telemetry points (one simulated hour) for the chart and the last 50 events for the alert list. An alert line shows the event's own time, its text in the chosen language, and the `ui.draft` marker when `text()` says `draft`.
- "Offline" is shown when `lwt` says `offline` or when the telemetry is stale, whichever comes first.
- With `?controls=1` a strip of buttons publishes on `<user>/ch/in`: `C;src=sim`, `C;src=real`, `C;ctl=coolherd`, `C;ctl=timer`, `C;ctl=thermo`, `C;ctl=thi`, `C;fault=sensor`, `C;sync=1`. Without it the page publishes nothing.
- All received text reaches the page through `textContent`. The chart is drawn on a `<canvas>` by `app.js`.
- `Makefile`: `broker` runs `.venv/bin/python -m host.link.broker --dir build/broker --bind 0.0.0.0 --port 1883 --ws-port 9001`; `emu` runs `.venv/bin/python -m host.link.emu --flash build/emu.flash`; `dashboard` runs `.venv/bin/python -m http.server 8000 --directory dashboard`.

- [ ] **Step 1: Vendor the browser client (needs the user's yes, because it downloads a file).** Tell the user the package (`mqtt` on npm, major version 5, MIT licence) and ask. Then, in the scratchpad directory, run `npm pack mqtt@5`, unpack the tarball, and copy the minified browser bundle from its `dist/` directory to `dashboard/vendor/mqtt.min.js` (expected name `mqtt.min.js`; if the package's README names a different browser bundle, use that one and say so in the vendor README). Check that the file, loaded by a `<script>` tag, defines a global `mqtt` with a `connect` function. Write `dashboard/vendor/README.md` with the package name, the exact version from the tarball's `package.json`, the licence, the date, and the output of `sha256sum dashboard/vendor/mqtt.min.js`.

- [ ] **Step 2: Write the failing tests** in `host/tests/test_dashboard_files.py`

```python
import hashlib, re
from pathlib import Path

D = Path("dashboard")
OWN = [D / "index.html", D / "app.js", D / "style.css"]

def test_the_page_loads_only_its_own_files():                      # the demo network has no internet
    for f in OWN:
        assert not re.search(r"https?://|//cdn|@import", f.read_text(encoding="utf-8")), f
    html = (D / "index.html").read_text(encoding="utf-8")
    assert 'src="vendor/mqtt.min.js"' in html and '<script type="module" src="app.js">' in html

def test_received_text_is_never_written_as_html():
    js = (D / "app.js").read_text(encoding="utf-8")
    for banned in ("innerHTML", "outerHTML", "insertAdjacentHTML", "document.write"):
        assert banned not in js

def test_no_secret_is_kept_beyond_the_session():
    js = (D / "app.js").read_text(encoding="utf-8")
    assert "localStorage" not in js and "sessionStorage" in js

def test_the_vendored_client_matches_its_recorded_checksum():
    digest = hashlib.sha256((D / "vendor" / "mqtt.min.js").read_bytes()).hexdigest()
    assert digest in (D / "vendor" / "README.md").read_text(encoding="utf-8")

def test_the_readme_tells_a_person_to_stop_the_system_broker_themselves():
    text = Path("host/link/README.md").read_text(encoding="utf-8")
    assert "sudo systemctl stop mosquitto" in text and "COOLHERD_MQTT_USER" in text and "COOLHERD_MQTT_PASS" in text
```

- [ ] **Step 3: Run.** `.venv/bin/pytest host/tests/test_dashboard_files.py -q` — expected: FAIL, files missing.
- [ ] **Step 4: Implement** the page, the stylesheet, `app.js`, the three `Makefile` targets, and `host/link/README.md`. The README gives the run order: set the two environment variables; stop the system broker **by hand** with `sudo systemctl stop mosquitto`, because it holds 127.0.0.1:1883; `make broker`; `make emu`; `make dashboard`; the twin and logger commands; how to reach the page from a phone on the same hotspot; and how to start the system service again afterwards.
- [ ] **Step 5: Run.** `make test` — expected: all passed.
- [ ] **Step 6: Check the page by eye** (the one manual step in this plan; the system broker must have been stopped by the user first). With `make broker`, `make emu` and `make dashboard` running, open `http://localhost:8000/?controls=1`, connect, and start a paced run: `.venv/bin/python -m host.link.twin --weather data/weather/chennai_2022-05-01.csv --shed demo --ctl coolherd --days 0.25 --seed 1 --speed 20 --out results/demo.csv`. Confirm each point and note the outcome in the commit message body:
  1. Before the run the banner reads `EMULATOR · NO SENSOR` and the Decision panel shows the fail-safe text.
  2. During the run the banner reads `SIMULATED SHED · CONTROLLER EMULATED ON PC`, every panel corner shows `S`, and the chart advances.
  3. Switching to Tamil and to Hindi changes the alert and decision texts and shows the draft marker; English shows none.
  4. The `fault=sensor` button produces the sensor-fault and fail-safe alerts and six fail-safe samples, then recovery.
  5. Stopping the emulator with Ctrl-C greys the panels within 30 s and shows offline.
  6. Reloading the page without `?controls=1` shows no buttons.
- [ ] **Step 7: Commit.**

```bash
git add dashboard/index.html dashboard/app.js dashboard/style.css dashboard/vendor/mqtt.min.js dashboard/vendor/README.md \
        host/link/README.md host/tests/test_dashboard_files.py Makefile
git commit -m "feat(dashboard): static MQTT-over-WebSocket page, vendored client, run targets"
```

---

## What this plan leaves for the next ones

- **Plan 3, firmware port (needs the board).** Links `core/node.c` and `core/ring.c` unchanged and supplies the callback table: `publish` into the DA16600 queue, `read_real` from the HS4001, `set_outputs` to LED1 and LED2, `hang` by stopping the watchdog refresh, the four storage operations on the data flash. Publish buffer at least `CH_OUT_MAX` (224) bytes. It adds the persisted state block with `ctl_export` and `ctl_import`, the boot counters, the acknowledged sequence across resets, the switch, and the DEMO source. To prove on the board, none of it assumed here: MQTT through the DA16600 at all, the retain flag on `stat` and on the last-will, whether the module's session survives an MCU reset, and whether a 200-character publish passes the AT interface.
- **Plan 4, BLE build and deliverables.** HIL runs with this plan's twin (the label switches by itself on `fw=ra6e2-`), the HIL-versus-SIL row comparison, the 24-hour offline test checked with `logger --verify --slots`, video and report.
- **Open, for the team to decide (design section 6):** whether to fix the fault-recovery fog behaviour in `fogctl.c`, whether `fault=sensor` should last until cleared, and who reviews the Tamil and Hindi texts.

## Self-review notes

- **Design coverage.** D4.2 node calls, calling contract, settings, samples, commands, REAL, SIM timeout, events: Tasks 4 and 5. D4.3 telemetry amendment, zone in a fault, status line, presence, character rule: Tasks 1, 2, 4. D4.4 first sync: Tasks 2, 5, 6. D4.5 ring and sync: Tasks 3, 6. D4.6 emulator: Task 8. D4.7 twin, label, equivalence, loss: Task 9. D4.8 logger: Task 10. D4.9 dashboard: Tasks 11, 12. D4.10 broker: Tasks 7, 12. D4.11 deferred items: Tasks 2, 5.
- **Open questions answered with the design's proposed defaults**, each changeable without touching another task: one controller state (Task 4); `fault=sensor` clears after 6 samples (Task 5); the fog fault-recovery behaviour is pinned, not fixed (Task 2); the REAL-source label text (Task 7); the reviewer of the translations is left unnamed and the drafts stay flagged (Task 11).
- **Details fixed here that the design left open or stated differently**, and which the design now records too: `node_on_disconnect` is a fifth call; `node_init` takes `now_ms`; the output pattern is a bit mask, because LED1 and LED2 can each carry a pattern at once; the outbound buffer is 224 bytes, not 176, because the worst-case `stat` line is 200 characters; a sync pass is one first send plus at most three repeats; sequence `s` always lives in block `2 + (s − 1) % 62`; a block found at boot is never reopened; a sample that arrives outside SIM is ignored and counted.
- **Not covered by automated tests:** the page's rendering and its WebSocket connection in a real browser (Task 12 step 6, by eye). The WebSocket listener itself is exercised from Python in Task 7.
- **Expected values in the tests were worked out by hand from the rules, not run**, except the three fault-behaviour figures in Task 2, which were observed on the built library on 8 December 2026. If a test disagrees with a rule in the same task, stop and ask rather than bending either.
