# Plan 3 bring-up record (BGK-RA6E2, R7FA6E2BB)

This file records the bring-up checks of the Plan 3 firmware port in the order they were run. Each check has an id, the date, what was done, what was observed, PASS or FAIL, the evidence file under `build/` with its SHA-256 (`build/` is git-ignored and stays on the local machine), and the gate that was given for it. Values are "recorded" or "observed" from the board, never claimed beyond what the evidence shows. Pack citations are to files in `~/.local/share/renesas/e2_studio/internal/projectgen/ra/packs/` (FSP 6.6.0).

## B0 — read-only backup

- **Date:** 2026-12-08
- **Gate given:** read-only, no gate needed
- **What was done:** `tools/fw/backup.sh` ran J-Link (`JLinkExe -NoGui 1 -device R7FA6E2BB -if SWD -speed 4000 -autoconnect 1`, V10.10a) twice with a command file containing only `connect`, `h`, `savebin` and `mem32` lines (the script greps its own command file for write-type commands and aborts if one is present). Each read saved code flash `0x00000000`, 0x40000 bytes, data flash `0x08000000`, 0x1000 bytes, and the five option words at the design's section 2 addresses. Nothing was written to the board.
- **What was observed:**
  - `code.bin` is 262144 bytes in both reads and the two files are byte-identical.
  - `data.bin` is 4096 bytes in both reads and the two reads differ (656 bytes differ). Cause not determined: erased data flash does not read as a fixed value (design section 2), and the factory firmware was running between the reads, so either may explain it. Noted, not treated as a failure, as the plan says.
  - The five option-word lines are identical in both reads.
  - The CPU was halted at a different PC in each read (`0x000031F0`, then `0x000029A0`, IPSR 0), so the factory firmware was executing, not stuck at one address, when halted (`a/jlink.log` and `b/jlink.log` L75: `IPSR = 000 (NoException)`). This contradicts the design's section 2 note "the factory firmware is in LOCKUP"; the observation here stands, and nothing in the plan depends on it.
- **Result: PASS**
- **Evidence:** `build/board_backup/2026-12-08/` (code.bin, data.bin, option_words.txt, SHA256SUMS, plus the `a/` and `b/` reads with their J-Link logs).

  | file | SHA-256 |
  |---|---|
  | `code.bin` (= `a/code.bin` = `b/code.bin`) | `a217415c315ac8026226f380a425942807864de6df9261e32792b02ef00539ed` |
  | `data.bin` (copy of `a/`) | `8edc3ed542817f1882f905a6146618249b2d0010affaf340e63a93abb993f8c9` |
  | `b/data.bin` | `fc6f079bc837af642f2f51f72cad4556d5f7029afb728853a91a9a8690475fe0` |
  | `option_words.txt` | `e0874954a6d538cdc87cae67daf7b05e5c1b73fcf18ad6a4a5ffdaf220ec94df` |

### Raw option words (as read, identical in both reads)

| name | address | words |
|---|---|---|
| OFS0 | `0x0100A100` | `FFFFFFFF` |
| OSIS | `0x0100A120` | `FFFFFFFF FFFFFFFF FFFFFFFF FFFFFFFF` |
| OFS1_SEC | `0x0100A200` | `FFFFFDFF` |
| BPS_SEC | `0x0100A240` | `FFFFFFFF` |
| PBPS_SEC | `0x0100A260` | `FFFFFFFF` |

### Decoding

- **IWDT: stopped after reset.** OFS0 bit 1 is 1 (`0xFFFFFFFF`), and 1 means "IWDT is stopped after a reset" (`Renesas.RA_mcu_ra6e2.6.6.0.pack`, `.module_descriptions/Renesas##BSP##ra6e2##linker####6.6.0.xml` L8–10: `iwdt_start_mode.disabled` is `1 << 1`, `.enabled` is `0 << 1`; consistent with `r_iwdt.c` L33 as cited by the design). The other OFS0 fields are all erased (1) as well. The WDT start mode (bit 17, L47–48) is also 1, "Stop WDT after a reset (register-start mode)".
- **OSIS (ID code): all `FF`.** All four words are `FFFFFFFF`, so no ID code is set.
- **BPS_SEC and PBPS_SEC:** both `FFFFFFFF` (erased). Not decoded further; nothing in this plan depends on them.
- **OFS1_SEC `0xFFFFFDFF`:**
  - Bit 8 is 1: "HOCO oscillation is disabled after reset" (linker module description L146: `hoco_osc.disabled` is `1 << 8`; `enabled` is `0 << 8`, L145). This agrees with the design's observation that after reset the clock is MOCO.
  - HOCO frequency field: `BSP_FEATURE_BSP_OFS1_HOCOFRQ_OFFSET` is 9 (`MCU/ra/fsp/src/bsp/mcu/ra6e2/bsp_feature.h` L106) and `BSP_FEATURE_BSP_OFS1_HOCOFRQ_MASK` is `0xFFFFF9FF` (L105), so the field is 2 bits wide, bits 10:9. In `0xFFFFFDFF`, bit 10 is 1 and bit 9 is 0, so **the field value is 2**.
  - Value 2 decodes to **HOCO = 20 MHz**: `Renesas##BSP##ra6e2##fsp####6.6.0.xml` (same pack) L126–127 (`BSP_CFG_HOCO_FREQUENCY == 2` gives `BSP_HOCO_HZ (20000000)`; 0 gives 16 MHz at L122–123, 1 gives 18 MHz at L124–125) and the clock option table in the same file L1323 (`board.clock.hoco.freq.20m`, `BSP_CFG_HOCO_FREQUENCY` `(2)`). The linker description L237 builds the word as `BSP_CFG_HOCO_FREQUENCY << BSP_FEATURE_BSP_OFS1_HOCOFRQ_OFFSET`.
  - Bit 2 of OFS1_SEC is 1 ("Voltage monitor 0 reset is disabled after reset", L136) and bits 1:0 are `11` (level 2.80 V, L142); not relevant to this plan.
- **Consequence for Task 8:** the option words are not flashed by the first images, so the project's `BSP_CFG_HOCO_FREQUENCY` must be **2 (20 MHz)**, equal to the value recorded here, or every clock and the UART rate would be off. Check F1 (tick) proves it on the board.
- **Other observation:** J-Link reported "Secure Debug: Enabled (SSD)" and "Security extension: implemented" while connecting; the read-only reads above were not blocked by it.

## C1 — the SIL comparison did not move after the core/ additions

- Date: 2026-12-08. Gate: none (PC only).
- Done: after commit 1fac154 (`node_ack`, `node_restore_ack`), the comparison was regenerated. `docs/results/comparison.md` records only "regenerate everything with `.venv/bin/python -m host.sil.compare`"; `main()` takes no arguments and writes to the relative paths `results/` and `docs/results/`, so it was run from a scratch directory holding symlinks to `data/` and `host/twin/calibration.json`:
  `cd /tmp/claude-1000/coolherd-c1 && PYTHONPATH=<repo> <repo>/.venv/bin/python -m host.sil.compare` (24 runs, 55.9 s).
- Observed: `diff /tmp/claude-1000/coolherd-c1/docs/results/comparison.md docs/results/comparison.md` printed nothing (exit 0).
- Result: **PASS**, no difference. No SIL path calls the two new functions.

## Task 2 Step 1 — extended RAM console reaches "OK received": FAIL

- Date: 2026-12-08. Gate: none (SRAM only; flash not written).
- Done: `tools/board_tests/da16600/main.c` extended (command buffer 320 bytes, reply ring, P005 pulse code that runs only on request; not committed). The ATZ bit-rate sweep before the console loop is unchanged by the edit (checked in the diff). Built and loaded into SRAM with `run.sh`, twice: once after Task 1's backup, and once after the board was unplugged and plugged in again.
- Observed (both runs, both reads of each): stage "no OK at any setting"; 0 boot bytes; 0 UART errors; 12 bytes received at MDDR 232, 228, 224 and 220 (every second try), nothing at 236, 240, 244, 248, 252. The 12 bytes were overwritten by the next try and are not known. RAM layout: `.result` 0x20000000–0x20000617, `.text` from 0x20000800, no overlap.
- Earlier on 2026-12-08, before this plan, the unextended console received `OK` to `ATZ` on this board.
- Result: **FAIL**. Cause not determined. Stopped under the stop rule; no M check run, no module setting changed.
- Evidence: `tools/board_tests/da16600/build/run.log` (SHA-256 625aef3ea6378229258d87fe367b8a5acc93164ea4feb8992d7e128a7027ffd0).
- Follow-up (diagnostic A, with the person's yes): the committed, unedited console (`main.c` at 8bfb4eb, built outside the repository) was loaded into SRAM once. Observed: the same result in both reads (no OK at any setting; 12 bytes at MDDR 232, 228, 224, 220; 0 errors; 0 boot bytes). The console edit is therefore not the cause; the board or module answers differently from earlier on 2026-12-08. Evidence: scratch `console_head/build/run.log` (SHA-256 f7a8311efd2282ee56efd4e80326ae0cf9bba5836037b17fa000d128ca94c2e0), not kept in the repository.
- Follow-up (diagnostic B, with the person's yes): the console was changed only to keep the first 32 bytes of each ATZ try (`try_buf`, after every existing field) and loaded once. Observed: this time stage **"OK received"** at MDDR 232 (second try). Try 1 (MDDR 236) received `\r\nERROR:-1\r\n` (12 bytes); try 2 received `\r\nDisplay result on\nEcho off\r\nOK\r\n` (34 bytes). The 12 bytes of the failed runs were therefore most likely `ERROR:-1` replies (same length; not captured in those runs). Evidence: `tools/board_tests/da16600/build/run.log` (SHA-256 1977e9f4f3586e2ea4783934bcc4f629b9b94c2bb41460cbccb2f155e39daaa7), `build/trybuf.txt` (SHA-256 552b98e1e9501342f1a0d8b71d57f1b8f71e9cce77685002c26b3f5ef8709c8b).
- Reading: the module sometimes answers `ATZ` with `ERROR:-1` and sometimes not at all, and on 3 of 4 loads it never answered `OK`. Why is not determined. The AT layer of Task 5 must treat `ERROR:-1` to `ATZ` as a retry case (Review Focus 1). Step 1 is recorded **PASS on the fourth load, flaky across loads**.

## M2 — the module's state before any change (read-only)

- Date: 2026-12-08. Gate: read-only, none needed. Tool: `at_console.py` over one JLinkExe stdin session (no command file on disk), console loaded by the fourth `run.sh` load above.
- Done: sent `AT+SDKVER`, `AT+WFMODE=?`, `AT+NWIP=?`, `AT+NWMQCL=?`, `AT+NWMQBR=?`, `AT+NWMQTS=?`, nothing else.
- Observed (every query answered, none rejected; 0 UART errors; no unsolicited lines; first reply byte 6–7 ms after the command, observed at host polling granularity):

| Query | Reply | Fixture (SHA-256) |
|---|---|---|
| `AT+SDKVER` | `+SDKVER:3.2.8.1` | `m2_sdkver.txt` (fdf6211b…78e21) |
| `AT+WFMODE=?` | `+WFMODE:0` | `m2_wfmode_q.txt` (34a0736f…3518) |
| `AT+NWIP=?` | `+NWIP:0,0.0.0.0,0.0.0.0,0.0.0.0` | `m2_nwip_q.txt` (81188792…26e1a8) |
| `AT+NWMQCL=?` | `+NWMQCL:0` | `m2_nwmqcl_q.txt` (268115c1…4211b) |
| `AT+NWMQBR=?` | `+NWMQBR:broker.emqx.io,1883` | `m2_nwmqbr_q.txt` (84ad5a2f…89ac) |
| `AT+NWMQTS=?` | `+NWMQTS:1,"Echo/Equipment1"` | `m2_nwmqts_q.txt` (cdd00f4e…73e0) |

- Also kept: `m0_atz_error.txt` (`\r\nERROR:-1\r\n`, SHA-256 b90c44a2…3ad8) and `m0_atz_ok.txt` (`\r\nDisplay result on\nEcho off\r\nOK\r\n`, SHA-256 d372f5d7…4c77; the full 34 bytes are in the decoded `g_res.resp` of `run.log` above).
- Reading: the module holds a factory or earlier MQTT configuration that is not ours (broker `broker.emqx.io:1883`, subscription `Echo/Equipment1`); it is not joined to any access point and not connected. These are the values to restore if ever needed. Full hashes in the fixture directory (`sha256sum host/tests/fixtures/da16600/*`).
- Result: **PASS** (replies saved).

## M1 — the module's reset pin (P005, board pack PMOD1_RESET)

- Date: 2026-12-08. Gate: announced in the conversation before it was run ("pulsing P005, the board pack's PMOD1_RESET"); no stored setting changed.
- Pin: P005 PFS at `0x40080800 + 0x40·0 + 4·5 = 0x40080814`. Bits from `R7FA6E2BB.h` (pack `Renesas.RA_mcu_ra6e2.6.6.0`): L17015 `R_PFS_BASE 0x40080800UL`; L18047–18048 PDR bit 2 (mask 0x4); L18049–18050 PIDR bit 1 (mask 0x2); L18051–18052 PODR bit 0 (mask 0x1); L22018–22021 PWPR PFSWE bit 6, B0WI bit 7. The console sets PODR high first, then PDR (output), then drives low for 160 000 SysTick counts (20 ms at the nominal 8 MHz MOCO, not timed), then high again; only P005's PFS is written.
- Done: `at_console.py --pulse --wait 5 --save host/tests/fixtures/da16600/m1_pulse.txt`, then `at_console.py --follow 3`.
- Observed: the pulse flag cleared 22 ms after it was set (observed at host polling granularity), so SysTick counted; `pulse_rx` = 0 (nothing received while P005 was low); then **0 bytes in the following 5 s** and 0 bytes in a further 3 s follow; 0 UART errors. No boot text. The pin level during the pulse was not read back (PIDR), so whether P005 actually went low at the pin is not proven.
- Result: **FAIL — reset pin not confirmed.** As the plan says for this outcome, the firmware uses `ATZ` only (`at_io_t.reset_pulse` = NULL; `bio_module_reset` not used). Evidence: `host/tests/fixtures/da16600/m1_pulse.txt` (0 bytes).

## M3 — join the hotspot and connect to `make broker` (YES-GATE, given: "Yes, approve Step 4")

- Date: 2026-12-08. Network: phone hotspot `SNR`, 2.4 GHz (channel 11, 2462 MHz; the PC's Wi-Fi was on the same SSID at 5805 MHz until the hotspot band was changed and the hotspot restarted). PC `10.20.210.163`; broker `make broker` (mosquitto 2.0.22, `allow_anonymous false`, user `coolherd`) on 0.0.0.0:1883.
- Commands sent, each answered `OK` (fixtures `host/tests/fixtures/da16600/m3_01…m3_11*.txt`; secrets typed by the person at a getpass prompt and never written anywhere): `AT+WFMODE=0`; `AT+WFJAP=SNR,3,1,<redacted>` (run by the person) → `+WFJAP:1,'SNR',10.20.210.222`; `AT+NWDHC=1` (followed by an unsolicited repeat of the `+WFJAP:1,…` line); `AT+NWIP=?` → `+NWIP:0,10.20.210.222,255.255.255.0,10.20.210.135`; `AT+NWMQV311=1`; `AT+NWMQBR=10.20.210.163,1883`; `AT+NWMQLI=<user>,<redacted>` (run by the person); `AT+NWMQTLS=0`; `AT+NWMQCID=coolherd-ra6e2`; `AT+NWMQTS=1,coolherd/ch/in`; `AT+NWMQCL=1` → `OK` then `+NWMQCL:0`.
- Observed: `AT+NWMQCL=?` every 1–2 s for 21 s answered `+NWMQCL:0` each time. The broker log shows the board reaching the broker about every 3–4 s, each time `Client coolherd-ra6e2 disconnected, not authorised.`
- Result so far: Wi-Fi join **PASS** (`+WFJAP:1`, an address, the broker sees TCP connections from 10.20.210.222). MQTT connect **FAIL: not authorised** — the login the module holds does not match the broker's account. Whether the user name or the password differs is not known (the module's login was not read back, because the query could print the password). Stopped for the person's decision.
- Follow-up (with the person's yes): `echo "user=[$COOLHERD_MQTT_USER]"` in the terminal that had sent command 7 printed `user=[]`, so the module had been given an empty user name. The person re-sent `AT+NWMQLI=coolherd,<redacted>` (password at a getpass prompt) → `OK`. Then `AT+NWMQCL=0` → `OK`, `AT+NWMQCL=1` → `OK`, and the first `AT+NWMQCL=?` 1 s later → **`+NWMQCL:1`**. Broker log: `New client connected from 10.20.210.222:37720 as coolherd-ra6e2 (p2, c0, k60, u'coolherd').` — MQTT 3.1.1, clean session off, keep-alive 60 s, user `coolherd`.
- Result: **M3 PASS** (`+WFJAP:1`, an address, `+NWMQCL:1`, and the broker shows the client connecting). Evidence: the m3 fixtures and `build/broker/mosquitto.log`. Keep-alive 60 s sets M5's window: `offline` expected within 120 s.

## M4 — publish (first use of AT+NWMQMSG; covered by the Step 4 yes)

- Date: 2026-12-08. Subscriber (person's terminal): `mosquitto_sub -h 127.0.0.1 -u coolherd -P <redacted> -t "coolherd/ch/#" -v | tee build/m4_sub.log`.
- Done: `AT+NWMQMSG=<200 characters from [A-Za-z0-9=;:._-]>,coolherd/ch/stat` (payload in `build/m4_payload.txt`).
- Observed: reply `\r\nOK\r\n\r\n+NWMQMSGSND:1\r\n` (23 bytes; first reply byte 40 ms, observed at host polling granularity; 0 UART errors). The subscriber printed `coolherd/ch/stat <payload>`, equal to the 200 characters sent (1 of 1 lines matched exactly).
- Result: **PASS** (plain publish). The module answers a publish with `OK` and then a `+NWMQMSGSND:1` line. Evidence: `host/tests/fixtures/da16600/m4_publish200.txt`, `build/m4_sub.log` (SHA-256 a933889c8eda50124305c0d0456ded27f6ee4ed6429e09f6fcfe7e5b27a059e2).
- Retain form: waiting for the AT+NWMQMSG / AT+NWMQWILL syntax from UM-WI-003 (the person has the manual).

## M6 (outbound half) — 50 publishes of 171 characters

- Date: 2026-12-08. Gate: none (covered by the Step 4 yes; same command as M4). Subscriber as in M4 (`build/m4_sub.log`).
- Run 1, as the plan words it ("one command per reply"): `at_console.py --script build/m6_script.txt`, 50 lines `AT+NWMQMSG=n=NN;<166 characters>,coolherd/ch/tel`, the next command sent as soon as the `OK` line was complete. Observed: every publish answered `OK` within about 40 ms (host polling granularity); the 50 took 2.4 s in all; only **18** `+NWMQMSGSND:1` lines arrived in the run, and the subscriber received **19 of 50** (n=01, 04, 06, … — roughly every second or third; the rest missing). 0 UART errors. **FAIL**.
- Run 2, the design's remedy for this failure ("slow the queue"): the same 50 commands, one `at_console.py` call each with a 1 s collection window (about 1.5 s per command, 73 s in all). Observed: **50** `+NWMQMSGSND:1` lines, one per publish, each within the 1 s window; the subscriber received **all 50, equal and in order**. **PASS**.
- Reading: `OK` to `AT+NWMQMSG` only means the command was taken; `+NWMQMSGSND:1` follows when the message was sent. A publish sent before the previous `+NWMQMSGSND:1` can be lost silently. The time from `OK` to `+NWMQMSGSND:1` was not resolved (only "within 1 s"). Consequence for Task 5: after a publish, wait for `+NWMQMSGSND:1` (with a timeout), not for `OK` and not for a fixed 300 ms.
- Evidence: `build/m6_script.txt` (SHA-256 e42a61c1…1688), `build/m6_replies.txt` (3bd68d63…8789; copied to `host/tests/fixtures/da16600/m6_publish_burst_replies.txt`), `build/m6b_replies.log` (0243a5ff…4550), `build/m4_sub.log` (aa497103…49dd).
- Inbound half (500 lines at 5 per second from the PC) not run yet.
- M4 retain form: **not run — module cannot retain, not confirmed.** The retain syntax of `AT+NWMQMSG` and `AT+NWMQWILL` must come from UM-WI-003; the person does not have the manual (2026-12-08) and it is not on this machine. The FSP driver cited in the design has no retain parameter anywhere. Recorded as the plan says; **design section 9 item 1 (re-publish `stat` every 10 s, a `core/` addition) is a decision for the person before Task 11.** Nothing before Task 11 depends on retain.
- M6 inbound half: the person ran `mosquitto_pub` 500 times to `coolherd/ch/in` (`S;n=000` … `S;n=499`, one every 0.2 s plus process start-up) while `at_console.py --follow` followed the console's reply ring. Observed: the console saw **500** `+NWMQMSG:` lines, each once and in order, none missing, all of the form `+NWMQMSG:S;n=NNN,coolherd/ch/in,7` (payload, topic, length); no other lines. Afterwards the console's counters read `scan_len` 21096 bytes, `scan_err` **0** (read with `mem32 0x200000C4 2`). The subscriber also saw all 500. **PASS.** Evidence: `build/m6_in_follow.log` (SHA-256 b55b4c8324e95222173c76938c3c7c3aa8a519e5d2f5ee24b0a031a6b20fb3b9). (The follow was ended early with SIGTERM after the run, so its own summary line is missing; the counters above replace it.)

## M5 — last-will (YES-GATE, given: "record it and continue" to the three listed commands)

- Date: 2026-12-08. Sent: `AT+NWMQCL=0` → `+NWMQCL:0`, `OK`; `AT+NWMQWILL=coolherd/ch/lwt,offline,0` → `OK`; `AT+NWMQCL=1` → `OK`, `+NWMQCL:1` (broker: reconnect at 1796740531). No retain argument (none confirmed, see M4). Fixtures `host/tests/fixtures/da16600/m5_*.txt`.
- The person unplugged the board's USB and reported it at PC time 1796740589 (s since epoch).
- Observed: broker log `1796740622: Client coolherd-ra6e2 has exceeded timeout, disconnecting.`; the subscriber printed `coolherd/ch/lwt offline`, 33 s after the unplug was reported and 91 s after the module's last connect (keep-alive 60 s, so within the 120 s window).
- Result: **PASS** (last-will delivered). Whether a late subscriber sees it retained: pending.
- M5 retained: not checked (the person did not run the late `--retained-only` subscriber). The will was set without a retain argument, so it is not expected to be retained.

## M7 — persistence over a power cycle

- Date: 2026-12-08. The person plugged the board back in at PC time 1796740676 (as reported). Console loads: 4 loads after power-up; loads 1–3 "no OK at any setting" (`try_buf` of load 1: silent, `ERROR:-1`, silent, `ERROR:-1`, … alternating), load 4 (1796740870) "OK received". Reloads were the person's yes ("Yes, up to 3 more").
- Broker side, without any console: from the unplug until the end of the check (more than 300 s after power-up) the broker log has no connection attempt from the board; `ss` shows no established connection from 10.20.210.222 to port 1883.
- Then for 60 s only `AT+NWIP=?` and `AT+NWMQCL=?` were sent, about every 2 s (`build/m7_poll.log`), t = 202…263 s after power-up: always `+NWIP:0,10.20.210.222,255.255.255.0,10.20.210.135` and `+NWMQCL:1`. The PC pings 10.20.210.222 (3 of 3 replies; MAC d4:3d:39:82:8c:86).
- Then the Step 2 queries: `AT+NWMQBR=?` → **`+NWMQBR:aado670wpkp61-ats.iot.us-west-2.amazonaws.com,8883`**; `AT+NWMQTS=?` → **`+NWMQTS:1,"DA16600-8C86_sub"`**; `AT+NWMQCL=?` → `+NWMQCL:1`. Fixtures `host/tests/fixtures/da16600/m7_*.txt`.
- Observed: (1) the module rejoined the hotspot by itself (address, ping). (2) Its MQTT broker and subscription are **neither ours (M3: 10.20.210.163:1883, `coolherd/ch/in`) nor the values read in M2** (`broker.emqx.io:1883`, `Echo/Equipment1`), but an AWS IoT endpoint on 8883 and a topic carrying the module's MAC suffix. (3) `+NWMQCL:1` was reported while no connection to our broker existed, so `+NWMQCL:1` alone does not prove a session with our broker.
- Not established: who wrote the AWS settings. Task 1 found the factory firmware in code flash running at power-up (it runs before J-Link halts it for each console load); that firmware rewriting the module's MQTT settings at boot would explain (2), and possibly the M2 values and the flaky `ATZ` after power-up, but this is a hypothesis, not observed. The login could not be read back (the query could print the password).
- Result: **FAIL — the MQTT settings did not survive the power cycle** (Wi-Fi profile: did). Stopped for the person, as the plan requires.
- **Decision (the person, 2026-12-08): option A.** The firmware sends the non-secret MQTT session settings itself at every boot (broker address, client id, protocol, TLS off, subscription, last-will; all proven below); only the login (`AT+NWMQLI`) stays entered by hand. After Task 9's first flash removes the factory firmware, the login is entered once more by hand and M7 is repeated; if the login does not survive a power cycle then, it moves into the untracked `fw/secrets.h` (design section 3 fallback). This replaces, for those settings only, the design's rule that stored settings are entered by hand.

## Commands proven (Task 2 Step 9) — the only AT commands Task 5 may use

Every reply below is the exact byte string recorded on this board on 2026-12-08 (`\r` `\n` shown as escapes), from the fixture named. Times are the first reply byte after the command, observed at host polling granularity through J-Link, not timed on the target. `<u>` is the MQTT user name (`coolherd`), `<pc>` the broker's address.

| Command (bytes sent, each ends with `\r`) | Reply recorded | First byte | Fixture | Firmware use |
|---|---|---|---|---|
| `ATZ` | `\r\nDisplay result on\nEcho off\r\nOK\r\n`; also seen: `\r\nERROR:-1\r\n`, and no reply at all (alternating, mostly right after power-up) | — (inside the sweep) | `m0_atz_ok.txt`, `m0_atz_error.txt` | boot probe; `ERROR:-1` and silence are retry cases |
| `AT+NWMQCL=?` | `\r\n+NWMQCL:0\r\nOK\r\n` or `\r\n+NWMQCL:1\r\nOK\r\n` | 6–8 ms | `m2_nwmqcl_q.txt`, `m7_nwmqcl_q.txt` | status poll; **`+NWMQCL:1` did not prove a session with our broker in M7** |
| `AT+NWIP=?` | `\r\n+NWIP:0,<ip>,<mask>,<gw>\r\nOK\r\n` (`0.0.0.0` ×3 when not joined) | 6 ms | `m2_nwip_q.txt`, `m3_04_nwip_q.txt` | wait for an address |
| `AT+NWMQCL=0` | `\r\n+NWMQCL:0\r\n\r\nOK\r\n` | 11–88 ms | `m5_01_nwmqcl0.txt` | before (re)configuring |
| `AT+NWMQV311=1` | `\r\nOK\r\n` | 58 ms | `m3_05_nwmqv311.txt` | every boot (option A) |
| `AT+NWMQBR=<pc>,1883` | `\r\nOK\r\n` | 58 ms | `m3_06_nwmqbr.txt` | every boot (option A) |
| `AT+NWMQTLS=0` | `\r\nOK\r\n` | 59 ms | `m3_08_nwmqtls0.txt` | every boot (option A) |
| `AT+NWMQCID=coolherd-ra6e2` | `\r\nOK\r\n` | 59 ms | `m3_09_nwmqcid.txt` | every boot (option A) |
| `AT+NWMQTS=1,<u>/ch/in` | `\r\nOK\r\n` | 62 ms | `m3_10_nwmqts.txt` | every boot (option A) |
| `AT+NWMQWILL=<u>/ch/lwt,offline,0` | `\r\nOK\r\n` | 62 ms | `m5_02_nwmqwill.txt` | every boot (option A); no retain argument (not confirmed, M4) |
| `AT+NWMQCL=1` | `\r\nOK\r\n` then, unsolicited, `\r\n+NWMQCL:1\r\n` (or `+NWMQCL:0` when the broker refused) | 8–10 ms | `m5_03_nwmqcl1.txt`, `m3_11_nwmqcl1.txt` | connect |
| `AT+NWMQMSG=<line>,<u>/ch/<topic>` | `\r\nOK\r\n` then `\r\n+NWMQMSGSND:1\r\n` | 37–41 ms to `OK`; `+NWMQMSGSND:1` within 1 s | `m4_publish200.txt`, `m6_publish_burst_replies.txt` | publish; **the next command only after `+NWMQMSGSND:1`** (M6: sending on `OK` lost 31 of 50) |

By hand only (never sent by the firmware): `AT+WFMODE=0`, `AT+WFJAP=<ssid>,3,1,<passphrase>` (→ `\r\nOK\r\n\r\n+WFJAP:1,'<ssid>',<ip>\r\n`), `AT+NWDHC=1`, `AT+NWMQLI=<u>,<password>`; read-only, not needed by the firmware: `AT+SDKVER`, `AT+WFMODE=?`, `AT+NWMQBR=?`, `AT+NWMQTS=?`.

Lines the module sends unasked (seen in the recordings): `+WFJAP:1,'<ssid>',<ip>` (after `AT+NWDHC=1`), `+NWMQCL:0` / `+NWMQCL:1` (after `AT+NWMQCL=0/1`), `+NWMQMSGSND:1` (after a publish), and inbound messages `+NWMQMSG:<payload>,<topic>,<length>` (M6: `+NWMQMSG:S;n=000,coolherd/ch/in,7`). No boot banner was ever seen.

Not proven, so not usable: the reset pin (M1), any retain argument (M4), `AT+NWMQPING`, `AT+NWMQCS`, `AT+NWMQQOS`.

## B1 — the generated FSP project

- Date: 2026-12-08. Gate: none. The person generated the project in e² studio 2026-10.1 / FSP 6.6.0 following `fw/e2/README.md` (board BGK-RA6E2, R7FA6E2BB3CFM, GNU ARM Embedded 15.3.1.arm-15-149, e² managed build, Flat (non-TrustZone), No RTOS, Bare Metal - Minimal). The wizard would not create the project in the non-empty `fw/e2`, so it was generated in `~/e2studio_workspace/coolherd_fsp` and copied into `fw/e2/` without `Debug/`. e² build: 0 errors, 0 warnings (`fw/e2/build_log.txt`).
- Observed: `ra_gen/hal_data.c` / `common_data.c` define `g_uart_wifi` (SCI channel 9, 8N1), `g_flash` (data-flash background operation off), `g_tick_timer` (AGT 0, `period_counts` 0x4C4B40 = 0.1 s, `tick_callback`), `g_iwdt`, `g_hs400x_sensor0`, `g_comms_i2c_device0` (slave 0x54, 7-bit), `g_comms_i2c_bus0` on r_sci_i2c channel 0 (generated comment: 99 981 bit/s). `bsp_mcu_ofs_cfg.h` exists; `BSP_CFG_HOCO_FREQUENCY (2)` = 20 MHz = the board's B0 value; main stack 0x1000, heap 0; generated OFS0 0xFFFFFF5D (IWDT auto-start, 2048 cycles, divisor 256); OFS1_SEC in the linked ELF 0xFFFFFDFF = B0. Pins: P104, P112 output low; P304 input; P005 output high; P109/P110 SCI9; P100/P101 SCI0 open-drain. FSP version 6.6.0 (`fsp_version.h`). The Minimal template does generate `src/hal_entry.c` and `src/hal_warmstart.c`.
- Deviation: `script/` holds only `fsp.ld`; `memory_regions.ld`, `fsp_gen.ld` and `bsp_linker_info.h` are generated by the e² build and are kept in `fw/e2/build_reference/` with the build's `compile_commands.json` and link arguments.
- Result: **PASS** (commit c065de8).

## B2 — `make fw` builds an empty loop

- Date: 2026-12-08. Gate: none. `make fw` with the system `arm-none-eabi-gcc` 14.2.1 (20241119), flags copied from the e² build's `compile_commands.json` / link arguments plus the plan's; 0 warnings; `make fw WDT=1` also builds. `coolherd-code.srec` covers 0x00000000–0x0000104B only; the WDT=1 OFS0 file is exactly 0x0100A100–0x0100A103 (0xFFFFFF5D). For WDT=0 the ELF's OFS0 is overridden to 0xFFFFFFFF (the board's value). Not flashed.
- Size, **from the .map file of an empty loop** (`build/fw/size.txt`): code flash 4172 B (1.6 % of 256 KB) against the spec's estimate 65–90 KB; RAM 4268 B (4096 main stack + 172 data/bss + 0 heap; 10.4 % of 40 KB) against 21–27 KB. Not comparable to the estimates: the empty loop calls nothing in `core/` or `fw/app/`, so the linker drops them. The comparable figure comes with Task 11.
- Result: **PASS**.

## F1 — first flash: LEDs and the 100 ms tick (YES-GATE given at the gate)

- Date: 2026-12-08. Image: `ra6e2-p1` (commit cdb50c3), `build/fw/coolherd-code.srec`, SHA-256 26b92ca7b5f380d55fa50fc549ecea8ca0b4d62b51e612471d061c52fc533b23, one range 0x00000000–0x00001693 (5780 bytes), code flash only (erases block 0, 0x0000–0x1FFF; no option word, no data flash). The person ran `tools/fw/flash.sh build/fw/coolherd-code.srec` in their terminal and typed yes. Observed: exit 0 (read-back equal); LED1 and LED2 alternate about once a second (the person). The factory image's first 8 KB are now overwritten; its backup is `build/board_backup/2026-12-08/`.
- `read_sym.py` reads memory while the core runs (no halt), despite J-Link reporting Secure Debug: `g_tick_init_err` = 0 (the AGT started).
- Tick count: `read_sym.py g_ticks` at PC monotonic 17404.654–17404.921 s → 309; again at 18005.019–18005.454 s → 6311. Elapsed (mid to mid) **600.449 s**, difference **6002** ticks (expected 6004.5 at exactly 100 ms; ratio 0.99958). Evidence: `build/f1_ticks.log` (SHA-256 fa6576830ad92ecfbd9ddbfb1c2f476667eb9b6a8ee3c60a3b9babda6f3df53f).
- Result: **PASS** (6000 ± 60). HOCO 20 MHz (B0) and the AGT period are consistent with the PC clock to 0.04 % over 10 minutes, timed by the PC's monotonic clock.

## H1 — sensor through the FSP driver (YES-GATE for the `ra6e2-p2` flash given at the gate)

- Date: 2026-12-08. Image `ra6e2-p2` (commits 7c17adf, 7a44656), SHA-256 4398bd1b0c40d6eb776c4a10857f999b52c0520887a5dee822a8736ec8dfc043, one range 0x00000000–0x00002823 (10 276 bytes), code flash only. The person ran `tools/fw/flash.sh`, typed yes: "PASS: board matches", read-back equal.
- Firmware values (`read_sym.py`, core running), three times:

| PC time (s since epoch) | `g_sensor_ok` | `g_t_c` (°C×100) | `g_rh_c` (%×100) | `g_pass_max_us` | errors |
|---|---|---|---|---|---|
| 1796748678–682 | 1 | 3152 | 5684 | 10 | open 0, stage 0, code 0 |
| ≈1796748786 (person's terminal) | 1 | 3152 | 5732 | — | — |
| 1796748855 (after a power cycle) | 1 | 3147 | 5758 | 10 | stage 0 |

- Reference (bit-banged reader `tools/board_tests/hs4001/run.sh`, SRAM only, run by the person at 1796748786 and again at 1796748875 after a power cycle): both times the scan found **0x54 on SCL=P100/SDA=P101** and nothing in the swapped order, but the program then stayed at stage "started" (`using: none`, 0 reads, heartbeat 0 in both reads 3 s apart: "the program stopped or faulted"). The stage is set to "scanned" right after the two scan loops (`main.c` L216), so the program did not leave the scan loops or stopped there. It produced no reading. On 2026-12-08, before this plan, the same tool read the sensor on this board.
- Result so far: **comparison FAIL — reference reader produced no reading** (twice). The firmware readings are plausible for room air (31.5 °C, 57 % RH) but are not compared with anything. `g_pass_max_us` 10 µs: the driver does not block the loop. The unplug/replug part of H1 not run yet. Stopped under the stop rule for the person's decision.
- Diagnosis (with the person's yes): after a third load of the reference reader the core was halted read-only: PC 0x2000010C in `delay()`, called from `measure_once` (LR 0x20000449, `main.c` L160), IPSR 0, no fault status. Its result block then read stage "measuring", address 0x54 on SCL=P100/SDA=P101, 8–9 good reads, CRC valid, T = 31.35 / 31.36 °C, RH = 58.30 / 58.24 %. So the reference had not faulted: its scan now takes longer than `run.sh`'s default 6 s + 3 s window (why it is slower than at bring-up is not determined). `run.sh` takes the window from `WAIT_MS`; no code was changed.
- Same-minute pair: reference `WAIT_MS=40000 tools/board_tests/hs4001/run.sh` (person, 1796749247–1796749291) → **T = 31.24 °C, RH = 58.78 %** (4 good reads, CRC 0x4F valid); after a power cycle, firmware (`read_sym.py`, 1796749344–347) → `g_sensor_ok` 1, **`g_t_c` 3113 (31.13 °C), `g_rh_c` 5909 (59.09 %)**, `g_pass_max_us` 10. Differences **0.11 °C** and **0.31 % RH**, the two readings 53–100 s apart (the reference's result was read at ≈1796749288–291, so 53–56 s). The person also reported a room temperature of about 31 °C (instrument not stated).
- **Comparison: PASS** (limits 1 °C and 5 % RH, within about a minute).
- Pmod unplug (person unplugged and re-plugged the HS4001 Pmod twice while a watcher read `g_sensor_ok` about twice a second): run 1 → 0 at 1796749437.37, → 1 at 1796749463.17 (zero for 25.8 s; hold "about 20 s"); run 2 → 0 at 1796749605.48, → 1 at 1796749645.27 (zero for 39.8 s; hold "about 15 s" asked). `g_pass_max_us` stayed **10 µs** throughout (no blocking); after re-plugging, readings resumed (32.21 °C, 57.18 %) without a reset; `g_sensor_err_stage` 4 recorded. The physical unplug and re-plug moments were not time-stamped, so the plan's "within 6 s" bounds are **not established**: the fault is set and cleared by itself, latency not timed. Evidence: `build/h1_unplug.log`, `build/h1_unplug2.log`.
- Result: **H1 PASS for the comparison and for non-blocking (10 µs); unplug behaviour observed, 6 s latency not timed.**

## Decision — no retain (design section 9 item 1)

- 2026-12-08, the person chose **option B**: the firmware port keeps a copy of the last `stat` line the node hands to `publish` and re-publishes it every 10 s while the MQTT session is up, so a PC tool that connects after the board receives `stat` within 10 s. No `core/` change. Retain was not confirmed (M4) and the last-will is sent without retain.

## M7 repeated — persistence over a power cycle without the factory firmware (decision A)

- Date: 2026-12-08. Code flash holds `ra6e2-p2` (never talks to the module); the factory firmware no longer runs. Console loaded by the person (`run.sh`, "OK received" first try). Before: `+NWMQBR:aado670wpkp61-ats.iot.us-west-2.amazonaws.com,8883`, `+NWMQTS:1,"DA16600-8C86_sub"` (left by the factory firmware's last boot).
- The person entered `AT+NWMQLI=coolherd,<redacted>` (getpass) → `OK`. Then sent: `AT+NWMQCL=0`, `AT+NWMQV311=1`, `AT+NWMQBR=10.20.210.163,1883`, `AT+NWMQTLS=0`, `AT+NWMQCID=coolherd-ra6e2`, `AT+NWMQTS=1,coolherd/ch/in`, `AT+NWMQWILL=coolherd/ch/lwt,offline,0`, `AT+NWMQCL=1` (each `OK`; the last followed by `+NWMQCL:1`). Broker: `1796749995: New client connected from 10.20.210.222:36014 as coolherd-ra6e2 (p2, c0, k60, u'coolherd')`.
- The person unplugged and re-plugged the board's USB. **Before any command was sent**, the broker logged `1796750044: New connection from 10.20.210.222:33318 … New client connected … as coolherd-ra6e2 (p2, c0, k60, u'coolherd')` (and closed the old, half-open connection). `ss` showed one established connection from 10.20.210.222.
- Result: **PASS — the module keeps the Wi-Fi profile, the broker, client id, subscription and the login over a power cycle, and rejoins and reconnects by itself** once nothing else rewrites it. The first M7's failure is consistent with the factory firmware rewriting the module at boot (not proven, but the settings it showed are gone now and nothing else changed). No `fw/secrets.h` is needed.
- Observed afterwards (console only): with the session up, the console's commands were answered unreliably — `AT+NWMQCL=?` four times gave `+NWMQCL:1`/`OK`, nothing, `ERROR:-1`, `ERROR:-1`; the eight reconnect commands above, sent a second time, got `ERROR:-1` or nothing; 5 s of following showed no unsolicited bytes, 0 UART errors. The broker connection stayed up (no disconnect logged). Not established why. One possible cause, **not verified**: the console sets its bit rate from the uncalibrated MOCO by a sweep and settled on MDDR 232 (≈113 300 bit/s nominal, −1.7 %) — a marginal rate would also explain the alternating `ERROR:-1`/silence to `ATZ`. The firmware's UART runs from HOCO/PLL, which F1 showed within 0.04 % of the PC clock. N1 will show whether the firmware sees the same.

## N1 — node online over the DA16600 (YES-GATE given at the gate, covering the listed session commands)

- Date: 2026-12-08. Image `ra6e2-p3` (commits 8d19615, 137b854), SHA-256 93db06bba1d0d8962671be086d837f19e7bb050f55e910d0ee9eaad874317421, one range 0x00000000–0x00009067 (36 968 bytes), code flash only; review clean after one fix round. The person ran `tools/fw/flash.sh`, typed yes: exit 0. Session commands the image sends by itself (approved at the gate): `ATZ`; `AT+NWIP=?` every 2 s; `AT+NWMQCL=0`, `AT+NWMQV311=1`, `AT+NWMQBR=10.20.210.163,1883`, `AT+NWMQTLS=0`, `AT+NWMQCID=coolherd-ra6e2`, `AT+NWMQTS=1,coolherd/ch/in`, `AT+NWMQWILL=coolherd/ch/lwt,offline,0`; `AT+NWMQCL=1` and `AT+NWMQCL=?` polls; in operation `AT+NWMQCL=?` every 10 s and `AT+NWMQMSG=…`. Never the login, a reset pulse or a retain argument.
- Observed (subscriber `mosquitto_sub -v -t "coolherd/ch/#" | tee build/n1.log`, person's terminal): first lines `coolherd/ch/lwt online`, `coolherd/ch/stat fw=ra6e2-p3;src=R;ctl=C;thr=72:78:84;delta=10;learn=1;persist=0;ts=0;eps=50;mu=100;boot=1;wdt=0;rej=0;lo=0;hi=0;ack=0`, `evt … code=BOOT`, `evt … code=SYNC_DONE`. Broker: `1796750749: New client connected from 10.20.210.222:35170 as coolherd-ra6e2 (p2, c0, k60, u'coolherd')`.
- Over the recording (130 lines): 63 telemetry lines with `n` = 1…63, every step +1, `t` 10…630 s; **59 telemetry lines inside the 600 s window** timed on the PC (window boundaries taken as subscriber line counts, so ±1 line); 63 `stat` lines (the port's 10 s re-send, decision B); `T` 3114…3132 (31.14–31.32 °C), `H` 5994…6045 (59.9–60.5 %), near H1's room values; **every payload matches `^[A-Za-z0-9=;:._-]+$`** (0 failures).
- Dashboard (`make dashboard`, already serving on port 8000; the person read the page): banner **`REAL SENSOR · REAL CONTROLLER`**, `online`, air 31.3 °C 60 %, THI 81.7, zone 2, fans on.
- Result: **PASS.** Evidence: `build/n1.log` (SHA-256 c1172ed556e155be8de9d24789544ba68e0f5e57155b52d46a33890ef7b75d2c), `build/broker/mosquitto.log`.

## N1, Step 5 — the board answers commands like the emulator

- Date: 2026-12-09. The person published `C;thr=70:76:82`, `C;delta=15`, `C;ctl=thi`, `C;src=sim`, `C;bogus=1`, `C;src=real` to `coolherd/ch/in`, 3 s apart; the board's `stat` replies were taken from the subscriber (`build/n1b.log`, SHA-256 1f5f79cc3098f4299de2328fc6db83ca4404b6c88f8175a25589688b8cc7b786).
- Reference: **deviation from the plan** — `make emu` publishes on the same topics as the board, so instead the same six lines were fed to the emulator's node (`host.node_ffi.Node`, the same `core/` library `host/link/emu.py` wraps, connected, REAL value 31.00 °C / 60.00 %) without MQTT.
- Observed: all six `stat` lines equal field by field apart from `fw`, `boot`, `eps`, `mu` (and those four were equal too, except `fw`): thresholds, delta, controller `I`, source S then R, `rej=1` after the bogus command. Evidence: `build/n1_step5_compare.txt` (SHA-256 aaa92fbfe13d58667eec24c02c553a0eacb61da35e8dbe167706eee17345be8f).
- Result: **PASS.**
- Afterwards the board keeps `thr=70:76:82;delta=15;ctl=I` until its next boot (settings are not persisted, P2 4.2).

## N2 — lock-step with the unchanged twin, controller `coolherd`

- Date: 2026-12-09. First attempt with `ra6e2-p3` stopped with `error: no stat from the board`: the twin waits 5 s for `stat` after connecting (`host/link/twin.py` L144, `stat_timeout_s = 5.0`, no command-line option) and the port re-sent it every 10 s (decision B). With the person's yes the period became 3 s (commit 52d1a5a, `STAT_REPEAT_MS` 3000, nothing else changed); image **`ra6e2-p3b`**, SHA-256 d6c00df2a19dea3530361143a3b9cb1272a3d77c49db7c00b57052f74b28bc1d, 0x00000000–0x00009067, flashed by the person (yes at the prompt, exit 0). Before that the person set a new MQTT password (now read from `~/.config/coolherd/mqtt.env`, outside the repository, mode 600, the person's decision) and re-entered the module login by hand (`AT+NWMQLI`, `OK`).
- Run: `.venv/bin/python -m host.link.twin --weather host/tests/fixtures/wx_small.csv --shed demo --ctl coolherd --days 0.0834 --seed 1 --speed 0 --out results/hil_n2.csv` (broker `make broker`, board online). Twin output: `721 rows -> results/hil_n2.csv [HIL: controller on RA6E2, shed simulated]`; `resends 3; round trip median 307.52 ms, 95th percentile 413.26 ms, maximum 3921.25 ms (PC to broker to ra6e2-p3b)` — **timed on the PC, board in the loop**. Afterwards the board returned to REAL by its own `SIM_TIMEOUT`.
- Compare: `tools/fw/compare_hil.py --trace results/hil_n2.csv --weather host/tests/fixtures/wx_small.csv --shed demo --ctl coolherd --days 0.0834 --seed 1` → exit 0; first line of the trace `# HIL: controller on RA6E2, shed simulated`; **721 rows compared, zone/fan/fog/why equal on every row; every other column 0 differing rows** (largest difference 0).
- Result: **PASS.** Evidence: `results/hil_n2.csv` (git-ignored, SHA-256 8f3e47445bc5c4aa1257302f00fc86d5cdb0312c7731cd7df0f7764c59f951a6), `build/n2_compare_coolherd.txt` (a08ccbdbd36f915f3096158ec92c31d22db2d6a45e533b5a49cdc9f3fc970818), `build/n2_twin_coolherd.log` (0a98c02b9a5546021ebd4f8ee7923fda0ca0b21163089acf3d874b2da1872c90).

## N2, Step 7 — the same lock-step for `timer`, `thermo`, `thi`

- Date: 2026-12-09. Same twin invocation with `--ctl timer|thermo|thi`, `--out results/hil_n2_<ctl>.csv`, board `ra6e2-p3b`, 40 s apart. Twin output (timed on the PC, board in the loop):

| Controller | Rows | Resends | Round trip median / 95th / max |
|---|---|---|---|
| timer | 721 | 2 | 306.97 / 411.41 / 3465.88 ms |
| thermo | 721 | 3 | 305.82 / 410.83 / 3486.71 ms |
| thi | 721 | 1 | 396.20 / 411.99 / 3291.00 ms |

- `tools/fw/compare_hil.py` for each: exit 0; label `# HIL: controller on RA6E2, shed simulated`; 721 rows compared; zone/fan/fog/why equal on every row; every other column 0 differing rows. Evidence: `build/n2_compare_{timer,thermo,thi}.txt`, `build/n2_twin_{timer,thermo,thi}.log`; traces (git-ignored, SHA-256 prefixes) timer 1d2b44de550aaa2e; thermo 1d2b44de550aaa2e; thi fc8db2ea3e12eb81; 
- Result: **PASS** for all three. With N2 above: the board's controller equals the SIL for all four controllers over the 721-sample fixture.

## Task 11 Step 8 — access point gone for over 5 minutes (Review Focus 3)

- Date: 2026-12-09. Board `ra6e2-p3b` in REAL. The person turned the SNR hotspot off (reported at PC time 1796781045) and on again after 5 minutes (reported at 1796781403). While SNR was off the PC joined another known network by itself (MR_ROBOOT, 10.200.209.163); the person moved it back to SNR, where it got 10.20.210.163 again.
- Observed (subscriber `build/n2_sub.log`, broker log): last telemetry before the gap `n=310;t=4445`; broker `1796781014: Client coolherd-ra6e2 has exceeded timeout, disconnecting.`; on return, **without anyone touching the board**, `1796781458: New client connected from 10.20.210.222:31072 as coolherd-ra6e2` (**55 s after the hotspot was reported on**, inside the 2 min limit), then `lwt offline` (the will), `lwt online`, `evt SYNC_DONE`, `stat`, and telemetry from `n=365;t=4996`, every step +1. `n` advanced 55 over 551 s of board time (one sample per 10 s throughout: the node kept sampling; telemetry made while offline was refused, as designed 4.3). The plan's "about 30" assumed exactly 5 minutes off; the gap was longer by the time to detect the loss and to reconnect. The person observed **LED1/LED2 keeping their pattern and heartbeat flicker the whole time**.
- Result: **PASS.** Evidence: `build/n2_sub.log` (SHA-256 b647caa4099c5dd434d90cc90ef7cc14359cdf668ea92f988abdbb184a8970a3), `build/broker/mosquitto.log`.

## F2 — data flash on the board (two YES-GATEs given at the gates)

- Date: 2026-12-09. Probe image `ra6e2-p4` (commit 32ff17a; `make fw FWNAME=ra6e2-p4 PROBE=store`), SHA-256 d106790781fa3bc37b0e356d16e651a18107e5244612ee32fd26a53f42d6c67a, one range 0x00000000–0x00002623 (9 764 bytes), code flash only; review clean (code-flash programming compiled out, `FLASH_HP_CFG_CODE_FLASH_PROGRAMMING_ENABLE (0)`; the probe's writes use block 63 only). Flashed by the person (yes, exit 0). Commands sent with `tools/fw/probe_cmd.py`, which writes only the probe's command word in SRAM; commands 2 and 4 needed `--i-have-a-yes`, typed by the person.
- Before any write (command 6, read-only): **1024 of 1024 words blank**, map all ones, no driver error (`build/f2_cmd6_before.txt`, SHA-256 1ebd6a1e0fa1f8eecf024892ea23c995f2f42b78cb68e1375089afe76634a1e1). This also showed that a J-Link `w4` to SRAM while the core runs works on this board.
- Sequence (person, `build/f2_sequence.txt`, SHA-256 c8a168db5d6e1b368e0397d2cab046392f7fe2c686f4606c0e39903d6f9fb823), each as expected: 1 blank-check block 63 word 0 → **1 (blank)**; 2 program 0xC0FFEE01 → **0 (ok, read-back equal)**, longest call **137 µs**; 1 → **0 (programmed)**; 3 read → **0xC0FFEE01**; 4 erase block 63 → **0 (ok)**, longest call **1177 µs**; 5 blank-check 16 words of block 63 → **16**. `g_store_err` 0 throughout. Times from the AGT counter (`store_longest_us`), observed, not timed by an external instrument.
- After the sequence data flash is back to its before state (block 63 erased; blocks 0–62 never touched).
- Result: **PASS.** Program ≈0.14 ms and erase ≈1.2 ms per call, far below the 100 ms tick.

## Task 12 Step 4 and F3 — the log ring on the board with the unchanged logger

- Date: 2026-12-09. Image `ra6e2-p5` (commit 9929dd3; real data-flash store in the full image; review clean), SHA-256 78255f04e294cb7dbb5ebb8f733253eccbab8ecfa26db87eb13d22c52371aaab, one range 0x00000000–0x00009A13 (39 444 bytes), code flash only. YES-GATE given: the person flashed it (yes, exit 0); the gate stated that from this image on the firmware writes data-flash blocks 2–63 by itself (REAL one record per 900 s, SIM only with `persist=1`, one erase per new block), never blocks 0–1. After boot: `g_store_ok` 1, `g_store_err` 0, `g_pass_max_us` 80.
- Observation: after the hotspot restarted it came up on **channel 13 (2472 MHz)** and the board did not join (no ping, no broker attempt); after the person restarted it onto channel 11 (2462 MHz) the board rejoined and connected by itself (1796783180). That the DA16600 is limited to channels 1–11 in its current country setting is the likely cause and is **not verified**; the hotspot must stay on channel 1–11.
- Run: logger `host.link.logger --out results/log/coolherd` and twin `host.link.twin --weather data/weather/chennai_2022-05-01.csv --shed demo --ctl coolherd --days 2.09 --seed 1 --speed 0 --persist --out results/hil_f3.csv` (both from `~/.config/coolherd/mqtt.env`). Twin: `18058 rows -> results/hil_f3.csv [HIL: controller on RA6E2, shed simulated]`; `resends 170; round trip median 253.19 ms, 95th percentile 587.58 ms, maximum 6488.40 ms (PC to broker to ra6e2-p5)` — timed on the PC, board in the loop.
- Logger: `records_S.csv` first line `# HIL: controller on RA6E2, shed simulated`; 15 blocks, 196 slots 1834826…1835021. `logger --verify --slots 1834826 1835021 --src S` → **missing sequences: none; overwritten before received: none; missing slots: none** (exit 0).
- Board counters read after the run (`read_sym.py`, J-Link `mem32`, core running): UART error counter `s_errors` **0**, `g_uart_rx_overflow` 0, `g_store_err` 0, **longest single flash call `g_store_longest_us` 139 µs**, longest loop pass `g_pass_max_us` 1206 µs.
- Resends: 170 of 18 058 samples (0.94 %). No flash call came near the twin's 2 s resend time (longest 139 µs, longest pass 1.2 ms), so **the resends are not caused by flash**; their cause (Wi-Fi/module latency, max round trip 6.5 s) is not determined.
- Result: **F3 PASS** (no missing block sequence, no missing slot, UART errors 0, HIL label). 196 slots instead of the plan's "200" because 2.09 days give 196 complete 15-minute slots in this run. Evidence: `results/log/coolherd/blocks.csv` (SHA-256 01ad7eb5990ef7f7a3a96be7ce3907b88727db394a5c778f8dda5bc11d3c1024), `build/f3_verify.txt` (39ba61cf6fea044aecb123d8d7593e6bd5292ac0b54fa298a706e86c928f81ae), `build/f3_twin.log` (9cbe1a563ea263e1434f22e70178ea66ebb15941fdca41a86cffae6019c5f080).

## Task 12 Step 6 — power cut in the middle of a persisted run (Review Focus 2)

- Date: 2026-12-09. Board `ra6e2-p5`. Before the run the ring had survived a night without power: `stat` after power-up `lo=1;hi=15` (F3's blocks; `ack=0`, not persisted in this image). Logger `--out results/log/coolherd_s6` (fresh directory); twin `--days 0.32 --seed 2 --speed 0 --persist --out results/hil_s6.csv` on `data/weather/chennai_2022-05-01.csv`.
- At sample 1509 the logger held blocks 1–16 (F3's 1–15 offered again after boot, and this run's block 16). The person first pressed a button that did not reset the MCU (`g_ticks` 14 091 kept counting, the run continued; this image ignores S1); then unplugged and re-plugged the USB at about sample 2243 (reported 1796791560±). The twin stopped with `error: no telemetry for sample 2243 after 5 resends` (expected).
- Observed after the power cycle: `evt code=BOOT`, src R; broker `1796791576: … closing old connection … New client connected … coolherd-ra6e2`; `stat` **`lo=1;hi=17`** — equal to the last block the logger then held (17), i.e. the block open at the cut was closed at boot with its 10 records and offered.
- Logger: blocks 1–15 as received in F3 and as received again after the cut: **15 of 15 byte-identical** (sequence, header and records). This run's records (blocks 16 and 17): slots **1834826…1834849, 24 of 24, continuous**. `logger --verify --slots 1834826 1834849 --src S` → missing sequences none, overwritten none, missing slots none.
- Result: **PASS** — no slot lost, no block changed, `hi` at the last block the logger saw. Evidence: `build/s6_verify.txt` (SHA-256 5acd266c4f7879b6e40e2000e5e73772558b2e8e7627204fd1c373570197e641), `results/log/coolherd_s6/blocks.csv` (959c489b46759090d7b8bc9606aa3640b168e3aab96e56c9731eff9d385cfc1a), `build/s6_sub.log`, `build/s6_twin.log`.

## S1 and U1 — persisted counters and acknowledged sequence; the switch (Task 13)

- Date: 2026-12-09. Image `ra6e2-0.3` (commit f084338; review clean; rulings R24/R25: a store error during the boot load blocks every save of that boot, and a save stops after a failed store call), SHA-256 ed2f05b19491082408fbf645c994bc8960468314a177cf16979f7f1772222061, one range 0x00000000–0x0000A6D3 (42 708 bytes), code flash only. YES-GATE given; the gate stated that the image writes data-flash blocks 0–1 on every boot (one erase + 16 words) and at most once per 60 s while the acknowledged sequence changes. The person flashed it (yes, exit 0).
- First boot: `stat … boot=1;wdt=0;… lo=1;hi=17;ack=0`; `g_sb_state` 0 (no valid copy), `g_sb_saves` 1, no save failure, no store error; the ring kept its 17 blocks.
- **Counters**: the person unplugged and re-plugged the USB, reported as 5 times (the reset button was not used: an earlier press did not reset the MCU, see Task 12 Step 6). `stat` went boot=1 → 2 → 3 → 4 → 5 → 6 → 7, every boot +1, no repeat, no gap; `wdt` 0 throughout. The broker log shows six reconnect pairs after the flash (≈30 s apart, one only 18 s after the previous), so six boots took place: one replug was either counted twice by the person or produced two boots. **The counter equals the number of boots observed (6), not the 5 reported; PASS for the property "every boot counted once", with this discrepancy noted.**
- **Acknowledged sequence**: the logger synced (`A;17`, `SYNC_DONE`); 75 s later `g_sb_ack_saved` 17, `g_sb_saves` 2, no failure. After an unplug/re-plug: `stat … boot=8;…;hi=17;ack=17` and the logger received **no block it already had** (0 log lines, still 17 blocks). **PASS.** The plan's second case (reset within 60 s of an acknowledgement → an older ack may be restored and blocks offered again, accepted silently) was not reproduced separately; the same effect — all blocks re-offered after a reset and the logger accepting them unchanged — is recorded in Task 12 Step 6 (15 of 15 byte-identical).
- **U1 (S1)**: first 2 s hold → `stat` `src=S` (5 lines), back to `src=R` by itself after the SIM timeout; second hold → `src=S` again; the person observed **LED1 off and LED2 on** right after the hold (SIM shown for 2 s; on the first hold the person did not notice the LEDs). S1 held while plugging in and for ~5 s: `boot=9`, `src=R` for 9 `stat` lines, no change; `ack=17` kept. **PASS.**
- Evidence: `build/s6_sub.log` (SHA-256 47bca0ec11922105a4d9f3929322c56436c03f40cc95ed5c7f21a75f1e7ecd5b), `read_sym.py` reads of `g_sb_*` quoted above, `build/broker/mosquitto.log`.
- **Regression (Task 13 Step 5)**: `make test` → 781 passed, 1 skipped; node tests 8 of 8. N2 repeated with `ra6e2-0.3` (`--ctl coolherd`, 721 samples, `--out results/hil_n2_v03.csv`): `resends 23; round trip median 205.67 ms, 95th percentile 757.89 ms, maximum 7990.86 ms` (timed on the PC); `compare_hil.py` exit 0, label HIL, 721 rows, zone/fan/fog/why equal on every row, every other column 0 differing rows. **PASS.** The resends (23, against 1–3 yesterday) and the longer tail (max 8.0 s) were not caused by the firmware's own work (longest loop pass 1.2 ms in F3); cause not determined (hotspot/module latency is the candidate).

## W1 — OFS0 can be rewritten safely (three YES-GATEs, each given at its gate)

- Date: 2026-12-09. Task 14 Step 1 (read only): facts 2 and 3 established (OFS0 stop control irrelevant: no WFI/WFE in the image; `R_IWDT_Open` decides auto-start from the compile-time option macro only, `r_iwdt.c` L67–88; period 2048 × 256 / 15 000 Hz = 34.95 s). Fact 1 (does the IWDT count while the debugger halts the core; `DBGSTOPCR.DBGSTOP_IWDT` at 0x4001B010, reset value not in the files here) not established — **the person chose to measure it on the board after enabling** (option B).
- Tool: `tools/fw/flash.sh <file> --allow-ofs0` (allows exactly 0x0100A100–0x0100A103; reads and shows the five option words first; `connect / loadfile / r / g`; reads the 4 bytes back). Files made by `tools/fw/make_ofs0_srec.py` (commit 4a4a6d3); each field checked against `Renesas##BSP##ra6e2##linker####6.6.0.xml` L4–48.
- Attempt 0: the first file was named `ofs0-restore.srec`; `flash.sh` refused its own command file because the path contained the word `restore` (a forbidden J-Link command): "forbidden command … aborting before JLinkExe". Nothing written. Renamed `ofs0-ffffffff.srec`, same content.
- W1 as planned (`0xFFFFFFFF` over `0xFFFFFFFF`, SHA-256 25d7e250…cef5f3): exit 0, read-back equal, LEDs running; but J-Link's log: `Flash download: Bank 0 @ 0x0100A100: Skipped. Contents already match` — so it did not prove a rewrite. J-Link also printed `Configuring FlashDLNoRMWThreshold=0x200 in order to make sure that option bytes programming is done via read-modify-write`.
- With the person's yes, two real writes instead:
  - **W1a** `0xFFFFFF5F` (`ofs0-ffffff5f.srec`, SHA-256 015b2f9ad3f49de03859b67b2e675cd659e077cdd264cfb568c8f136224a9387): differs only in bits 5 and 7 (IWDT clock divisor 128 → 256); start mode bit 1 stays 1 ("IWDT is stopped after a reset"), WDT bit 17 stays 1. J-Link: `Programming flash … Done.`, `Bank 0 @ 0x0100A100: 1 range affected (16 bytes)`, `Erase: 0.017s, Program: 0.016s, Verify: 0.009s, Restore: 0.035s`. Read live: OFS0 **FFFFFF5F**, OSIS FFFFFFFF ×4, OFS1_SEC FFFFFDFF, BPS_SEC FFFFFFFF, PBPS_SEC FFFFFFFF. Board rebooted normally (`boot=11`, `wdt=0`).
  - **W1b** back to `0xFFFFFFFF` (`ofs0-ffffffff.srec`): J-Link `Bank 0 @ 0x0100A100: 1 range affected (16 bytes)`; read-back FF FF FF FF; read live: OFS0 **FFFFFFFF**, the other four words unchanged; board rebooted (`boot=12`, `wdt=0`).
- Result: **W1 PASS** — OFS0 is rewritten in both directions (bits 1→0 and 0→1) through `flash.sh --allow-ofs0`, read-modify-write over a 16-byte unit, with the other option words unchanged. Writing `ofs0-ffffffff.srec` is therefore a tested way to turn the IWDT off again. Evidence: `build/flash.Ura0lZ/write.log` (W1a), `build/flash.01wsD4/write.log` (W1b), and the live reads quoted.

## W2 and M8 — the watchdog enabled through OFS0 (YES-GATE given at the gate)

- Date: 2026-12-09. Gate stated the consequences of design 4.8 (IWDT runs from every reset; the RAM test tools do not refresh it; switching off = flashing `ofs0-ffffffff.srec`, proven in W1). The person flashed `build/fw-ra6e2-0.3w/coolherd-code.srec` (`ra6e2-0.3w`, SHA-256 b7fadd32d6022877322b6093fd0101f363756f3809649f616fe9e3213e33e627, 0x00000000–0x0000A72F; J-Link `Bank 1 @ 0x00000000: 1 range affected (49152 bytes)`) and `coolherd-ofs0.srec` (SHA-256 1565c831bbcc70ba5bbdc1bb392e6a9e7c6a8d4e1e2ad95af26b798b05d979f4, OFS0 = **0xFFFFFF5D**; against the board's 0xFFFFFFFF only bits 1 (IWDT start mode → auto-start), 5 and 7 (divisor 128 → 256) differ; J-Link `Bank 0 @ 0x0100A100: 1 range affected (16 bytes)`), both exit 0, then unplugged/re-plugged. Read live: OFS0 FFFFFF5D, OSIS FFFFFFFF ×4, OFS1_SEC FFFFFDFF, BPS_SEC/PBPS_SEC FFFFFFFF. `stat` `fw=ra6e2-0.3w;src=R … boot=14;wdt=0`. "Power-cycle with the debugger not attached" is not possible on this board (the J-Link OB shares the USB cable); see the J-Link session finding below.
- **J-Link sessions stop the IWDT.** After a read-only halt probe (`tools/fw/iwdt_halt_probe.py`: connect, h, two `mem16 0x40083204` 300 ms apart, g) the IWDT status read `IWDTSR` 0x07FF both times and `DBGSTOPCR` (0x4001B010) **0x00000003** (`DBGSTOP_IWDT` = 1) before and during the halt. A first `C;hang=1` (sent 1796793591.02) then produced **no reset in over 2 minutes**; `IWDTSR` still 0x07FF, no underflow flag, `DBGSTOPCR` 0x3, OFS0 FFFFFF5D: the counter was not counting at all since the J-Link session. Reading: in on-chip-debug mode (entered by a J-Link connect, kept until the next power-on reset) `DBGSTOP_IWDT` = 1 stops the IWDT; whether 0x3 is the register's reset value or set by J-Link is not established (manual not available). **Consequence:** with a J-Link session open since the last power-on, the board has no watchdog; this also answers Task 14 fact 1 (the IWDT does not count while a debug session is active, halted or not) — **observed**, mechanism not confirmed from the manual. The RAM test tools connect J-Link, so they are not cut off by the IWDT (not tried).
- **Hang test, clean** (person unplugged/re-plugged; no J-Link session afterwards; times from a subscriber with PC timestamps, `mosquitto_sub -F "%U %t %p"`): last telemetry `n=3` at 1796793833.19; `C;hang=1` sent 1796793834.10; the node's last `stat` 1796793834.42; then `lwt online` 1796793870.48 and **`evt BOOT`, `evt WDT_RESET`** at 1796793870.68 with `stat … boot=16;wdt=1` (was boot=15, wdt=0). **37.5 s** from the last telemetry to `BOOT` (includes reboot and reconnect; inside 32–39 s). **PASS.**
- **Soak**: 1796793900…1796794802 (902 s) in REAL: **no `BOOT`**, `boot=16;wdt=1` throughout, 89 telemetry lines. The normal loop refreshes in time. **PASS.**
- **M8 — the module across the MCU reset**: no `lwt offline` between the hang and the reboot (the session survived the MCU reset); the broker shows the firmware's own reconfigure at boot (decision A): `1796793868: Client coolherd-ra6e2 disconnected.` (clean, no will) and `1796793869: New client connected …`. Back online about 36 s after the hang, inside 60 s. **PASS** (outcome: session survived; the boot sequence then drops and remakes it).
- Evidence: `build/w2_sub.log` (SHA-256 bcfb74c16f33cfc33f511a94f4370915ca351475102831e5834d0842c377194c), `build/w2_iwdt_halt_probe.txt`, `build/iwdt_halt_probe.20261209T104852.log`, `build/broker/mosquitto.log`.
- **Regression (Task 14 Step 7)**: N2 with `ra6e2-0.3w` (`--ctl coolherd`, 721 samples, `results/hil_n2_v03w.csv`): `resends 21; round trip median 202.01 ms, 95th percentile 417.83 ms, maximum 5535.74 ms`; `compare_hil.py` exit 0, HIL label, 721 rows, zone/fan/fog/why equal on every row, every other column 0 differing rows; no `BOOT` during the run (the watchdog never fired). Then a persisted run (`--days 0.32 --seed 3 --persist`, `results/hil_w2_hang.csv`) with `C;hang=1` sent at 1796795578.28 after the logger had a new block (sample 1506 on the board): last telemetry 1796795578.10 (`n=1466`); **`evt BOOT` and `evt WDT_RESET` at 1796795614.78 (36.7 s)**; `stat` afterwards `src=R … boot=17;wdt=2 … lo=1;hi=21;ack=20`. The twin stopped with `error: no telemetry for sample 1469 after 5 resends` and wrote `# INCOMPLETE after 1469 of 2765 samples; HIL: controller on RA6E2, shed simulated` (the designed behaviour). Logger: this run's records in blocks 20–21, slots 1834826…1834841, 16 of 16 continuous; `logger --verify --slots 1834826 1834841 --src S` → missing sequences none, overwritten none, missing slots none. **PASS.** Evidence: `build/n2_compare_v03w.txt`, `build/w2_hang_verify.txt` (SHA-256 563de0453478006fec9de7c6a1a75dd011a4258ea4e27b32fa02d860b547e316), `build/w2_hang_twin.log` (f07b90b7e55a36f30fe3ed66a2e385df2aae777056a870a4e821f2fbb400c2bd), `build/w2_sub.log`.
- The board stays on `ra6e2-0.3w` with OFS0 = 0xFFFFFF5D (watchdog on). To turn it off: flash a WDT=0 image and `tools/fw/flash.sh build/fw/ofs0-ffffffff.srec --allow-ofs0` (W1b). After any J-Link session the watchdog does not count until the next power-on reset (see above).

## D1 — DEMO source: CUT

- Date: 2026-12-09. The person's decision: **cut**. DEMO would need a `core/` change (`C;src=demo` and a sample callback; it changes `host/tests/test_node_cmd.py` L20), `fw/app/demo.c`, an S1 cycle through DEMO and a dashboard banner for source D (a PC-side change), about 4 hours with one flash. The HIL lock-step run on the dashboard already shows the controller across conditions. It can be added after Plan 4 from the design's section 4.9 if a PC-free demo is wanted.
