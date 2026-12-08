"""Watch user switch S1 (P304) through J-Link while the user presses it. Read-only: nothing is written.

Usage: python3 -I watch_s1.py [seconds]
Register facts (renesas/fsp R7FA6E2BB.h): R_PORT3 0x40080060, PCNTR2 +4 holds PIDR[15:0];
P304 PmnPFS = 0x40080800 + 3*0x40 + 4*4 = 0x400808D0 (PMR bit 16, PDR bit 2, PCR bit 4).
S1 on P304 is from the kit manual as quoted in the design doc.
"""
import re
import subprocess
import sys
import tempfile
import time
from pathlib import Path

PCNTR2 = 0x40080064
PFS_P304 = 0x400808D0
BIT = 4


def main() -> int:
    seconds = float(sys.argv[1]) if len(sys.argv) > 1 else 30.0
    n = int(seconds / 0.2)
    lines = ["connect", f"mem32 {PFS_P304:#x} 1"] + [f"mem32 {PCNTR2:#x} 1\nsleep 150" for _ in range(n)] + ["exit"]
    with tempfile.NamedTemporaryFile("w", suffix=".jlink", delete=False) as f:
        f.write("\n".join(lines) + "\n")
        cmdfile = f.name
    log = Path(__file__).resolve().parent / "build" / "s1.log"
    log.parent.mkdir(exist_ok=True)
    proc = subprocess.Popen(["JLinkExe", "-NoGui", "1", "-device", "R7FA6E2BB", "-if", "SWD", "-speed", "4000",
                             "-autoconnect", "1", "-CommandFile", cmdfile],
                            stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    t0 = None
    last = None
    samples = {0: 0, 1: 0}
    changes = 0
    with open(log, "w") as out:
        for line in proc.stdout:
            m = re.match(r"^([0-9A-F]{8}) = ([0-9A-F]{8})", line.strip())
            if not m:
                if "FAILED" in line:
                    print(line.strip(), flush=True)
                continue
            addr, val = int(m.group(1), 16), int(m.group(2), 16)
            if addr == PFS_P304:
                msg = (f"P304 PFS={val:#010x}: {'peripheral' if val >> 16 & 1 else 'GPIO'}, "
                       f"{'output' if val >> 2 & 1 else 'input'}, internal pull-up {'on' if val >> 4 & 1 else 'off'}")
                print(msg, flush=True)
                out.write(msg + "\n")
                print("Press S1 now: hold each press about 1 second, a few times.", flush=True)
                t0 = time.monotonic()
                continue
            level = val >> BIT & 1
            samples[level] += 1
            el = time.monotonic() - (t0 or time.monotonic())
            if level != last:
                if last is not None:
                    changes += 1
                msg = f"{el:6.1f} s  P304 = {'HIGH' if level else 'LOW '}"
                print(msg, flush=True)
                out.write(msg + "\n")
                last = level
    proc.wait()
    summary = f"samples HIGH={samples[1]} LOW={samples[0]}, level changes={changes}"
    print(summary, flush=True)
    with open(log, "a") as out:
        out.write(summary + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
