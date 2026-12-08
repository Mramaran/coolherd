#!/usr/bin/env python3
"""Read a firmware variable from the running board: tools/fw/read_sym.py <symbol> [count]

Finds the symbol's address in build/fw/coolherd.elf with arm-none-eabi-nm and reads <count> 32-bit words
(default 1, at most 64) with mem32 through JLinkExe. The command file holds only connect, mem32 and exit:
the core is never halted, so the target keeps running. Nothing is written to the board; the script checks
its own command file before calling JLinkExe. Prints the PC's monotonic clock at the read, for timing checks
such as F1 (g_ticks over 600 s).
"""
import argparse
import re
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
ELF = ROOT / "build/fw/coolherd.elf"
JLINK = ["JLinkExe", "-NoGui", "1", "-device", "R7FA6E2BB", "-if", "SWD", "-speed", "4000", "-autoconnect", "1"]
SRAM = (0x20000000, 0x20000000 + 40 * 1024)       # RA6E2 SRAM, 40 KB (design section 2)
ALLOWED = re.compile(r"connect|exit|mem32 0x[0-9A-F]{8} [0-9]{1,2}")


def find_symbol(elf, name):
    out = subprocess.run(["arm-none-eabi-nm", str(elf)], capture_output=True, text=True, check=True).stdout
    hits = [int(f[0], 16) for f in (l.split() for l in out.splitlines()) if len(f) == 3 and f[2] == name]
    if len(hits) != 1:
        raise SystemExit(f"{name}: {len(hits)} matches in {elf}")
    return hits[0]


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("symbol")
    ap.add_argument("count", nargs="?", type=int, default=1)
    ap.add_argument("--elf", default=str(ELF))
    a = ap.parse_args(argv)
    if not 1 <= a.count <= 64:
        raise SystemExit("count must be 1..64")
    addr = find_symbol(a.elf, a.symbol)
    if addr % 4 or not (SRAM[0] <= addr and addr + 4 * a.count <= SRAM[1]):
        raise SystemExit(f"{a.symbol} at 0x{addr:08X}: not a word-aligned SRAM address")

    (ROOT / "build").mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="read_sym.", dir=ROOT / "build") as d:
        cmd = Path(d) / "read.jlink"
        cmd.write_text(f"connect\nmem32 0x{addr:08X} {a.count}\nexit\n")
        lines = cmd.read_text().splitlines()
        if not all(ALLOWED.fullmatch(l) for l in lines):
            raise SystemExit(f"unexpected line in {cmd}, aborting before JLinkExe")
        t = time.monotonic()
        r = subprocess.run(JLINK + ["-CommandFile", str(cmd)], capture_output=True, text=True)
    words = {}
    for line in r.stdout.splitlines():
        m = re.match(r"\s*([0-9A-Fa-f]{8}) = ((?:[0-9A-Fa-f]{8}\s*)+)", line)
        if m:
            base = int(m.group(1), 16)
            for i, w in enumerate(m.group(2).split()):
                words[base + 4 * i] = int(w, 16)
    got = [words.get(addr + 4 * i) for i in range(a.count)]
    if None in got:
        sys.stderr.write(r.stdout[-2000:] + r.stderr[-2000:])
        raise SystemExit(f"{a.symbol}: J-Link output did not contain all {a.count} word(s)")
    print(f"monotonic {t:.3f} s")
    for i, w in enumerate(got):
        print(f"{a.symbol}[{i}] 0x{addr + 4 * i:08X} = 0x{w:08X} ({w})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
