#!/usr/bin/env python3
"""Does the IWDT counter keep counting while the debugger halts the core? (Task 14, fact 1)

One JLinkExe session with a fixed command file:
    connect
    mem32 0x0100A100 1      OFS0 (is the IWDT in auto-start mode at all?)
    mem32 0x4001B010 1      DBGSTOPCR (DBGSTOP_IWDT is bit 0)
    h
    mem16 0x40083204 1      IWDTSR, first read while halted
    sleep 300
    mem16 0x40083204 1      IWDTSR, second read while halted
    mem32 0x4001B010 1      DBGSTOPCR again, still halted
    g
    exit
Nothing is written: no w1/w2/w4, no reset, no erase, no load. The core is halted for about 0.3-0.5 s and then
resumed with g; the firmware's loop simply pauses for that time and the DA16600 keeps its own session.
The script compares its command file with the list above before JLinkExe runs and keeps the J-Link log in
build/iwdt_halt_probe.<time>.log.

Addresses (fw/e2/ra/fsp/src/bsp/cmsis/Device/RENESAS/Include/R7FA6E2BB.h):
  R_IWDT_BASE 0x40083200 (L16994); IWDTSR at offset 0x04, 16 bit (L8168); CNTVAL bits 13:0, UNDFF bit 14,
  REFEF bit 15 (L20947-20952). R_DEBUG_BASE 0x4001B000 (L16955); DBGSTOPCR at offset 0x10 (L5000),
  DBGSTOP_IWDT bit 0 "Mask bit for IWDT reset/interrupt" (L5004, L19391-19392). OFS0 at 0x0100A100
  (fw/e2/build_reference/memory_regions.ld), bit 1 = IWDT start mode, 0 = auto-start (linker module
  description L8-10).
Expected rate when counting: 15 000 Hz / 256 = 58.6 counts/s, about 17 counts in 300 ms.
  usage: tools/fw/iwdt_halt_probe.py
"""
import re
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
JLINK = ["JLinkExe", "-NoGui", "1", "-device", "R7FA6E2BB", "-if", "SWD", "-speed", "4000", "-autoconnect", "1"]

OFS0 = 0x0100A100
DBGSTOPCR = 0x4001B010
IWDTSR = 0x40083204
HALT_MS = 300

COMMANDS = [
    "connect",
    f"mem32 0x{OFS0:08X} 1",
    f"mem32 0x{DBGSTOPCR:08X} 1",
    "h",
    f"mem16 0x{IWDTSR:08X} 1",
    f"sleep {HALT_MS}",
    f"mem16 0x{IWDTSR:08X} 1",
    f"mem32 0x{DBGSTOPCR:08X} 1",
    "g",
    "exit",
]
READ = re.compile(r"\s*([0-9A-Fa-f]{8}) = ([0-9A-Fa-f]{4}|[0-9A-Fa-f]{8})\s*$")
HALTED = re.compile(r"PC = [0-9A-Fa-f]{8}")   # J-Link's register dump right after "J-Link>h" (B0 a/jlink.log L67-69)


def reads(log):
    """(address, value) of every single-item mem16/mem32 result in the J-Link output, in order."""
    out = []
    for line in log.splitlines():
        m = READ.match(line)
        if m:
            out.append((int(m.group(1), 16), int(m.group(2), 16)))
    return out


def iwdtsr_fields(v):
    return v & 0x3FFF, (v >> 14) & 1, (v >> 15) & 1


def verdict(ofs0, sr1, sr2):
    """Pure decision from the three reads, so it can be checked without the board."""
    if ofs0 & 0x2:
        return "inconclusive: OFS0 bit 1 is 1, the IWDT is not in auto-start mode, so it is not counting at all"
    c1, c2 = iwdtsr_fields(sr1)[0], iwdtsr_fields(sr2)[0]
    if c1 != c2:
        return f"counter moved while halted (CNTVAL {c1} -> {c2}, {c1 - c2} counts down in about {HALT_MS} ms)"
    if c1 == 0:
        return "inconclusive: CNTVAL is 0 in both reads (counter not started or underflowed)"
    return "counter stopped while halted"


def main(argv=None):
    if argv:
        print(__doc__.strip().splitlines()[-1].strip(), file=sys.stderr)
        return 2
    (ROOT / "build").mkdir(exist_ok=True)
    stamp = time.strftime("%Y%m%dT%H%M%S")
    logpath = ROOT / "build" / f"iwdt_halt_probe.{stamp}.log"
    with tempfile.TemporaryDirectory(prefix="iwdt_probe.", dir=ROOT / "build") as d:
        cmd = Path(d) / "probe.jlink"
        cmd.write_text("\n".join(COMMANDS) + "\n")
        if cmd.read_text().splitlines() != COMMANDS:
            raise SystemExit(f"{cmd} differs from the fixed command list, aborting before JLinkExe")
        r = subprocess.run(JLINK + ["-CommandFile", str(cmd)], capture_output=True, text=True)
    log = r.stdout + r.stderr
    logpath.write_text(log)

    got = reads(r.stdout)
    want = [OFS0, DBGSTOPCR, IWDTSR, IWDTSR, DBGSTOPCR]
    if [a for a, _ in got] != want:
        sys.stderr.write(log[-3000:])
        raise SystemExit(f"J-Link output did not hold the five reads in order (got {[hex(a) for a, _ in got]}); "
                         f"log {logpath}")
    (_, ofs0), (_, dbg1), (_, sr1), (_, sr2), (_, dbg2) = got
    after_h = r.stdout.split("J-Link>h\n", 1)
    halted = len(after_h) == 2 and bool(HALTED.match(after_h[1].lstrip()))
    resumed = bool(re.search(r"^J-Link>g\s*$", r.stdout, re.M))

    print(f"J-Link log:        {logpath}")
    print(f"OFS0      0x{OFS0:08X} = 0x{ofs0:08X}  IWDT start mode bit 1 = {(ofs0 >> 1) & 1} "
          f"({'auto-start' if not ofs0 & 2 else 'stopped after reset'})")
    print(f"DBGSTOPCR 0x{DBGSTOPCR:08X} = 0x{dbg1:08X} before halt, 0x{dbg2:08X} halted; "
          f"DBGSTOP_IWDT bit 0 = {dbg1 & 1}/{dbg2 & 1}")
    for name, v in (("read 1", sr1), (f"read 2 (+{HALT_MS} ms)", sr2)):
        c, u, e = iwdtsr_fields(v)
        print(f"IWDTSR    0x{IWDTSR:08X} {name:16s} = 0x{v:04X}  CNTVAL {c} (0x{c:04X})  UNDFF {u}  REFEF {e}")
    print(f"halt seen in log (PC = ...): {'yes' if halted else 'NO'};  g sent: {'yes' if resumed else 'NO'}")
    if not halted:
        print("RESULT: inconclusive: the log shows no halt, so the two reads may have been taken while running")
        return 1
    print(f"RESULT: {verdict(ofs0, sr1, sr2)}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
