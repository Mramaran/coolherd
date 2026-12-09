#!/usr/bin/env python3
"""Run one step of the data-flash probe ra6e2-p4 (fw/port/probe_store.c): tools/fw/probe_cmd.py <cmd>

  1  blank check block 63 word 0         4  erase block 63                        (WRITES data flash)
  2  program 0xC0FFEE01 there (WRITES)   5  blank check the 16 words of block 63
  3  read it                             6  blank check all 1024 words, count the blank ones
Commands 2 and 4 write data flash and also need --i-have-a-yes, typed by the person who gave the yes.

Resolves the probe's RAM symbols in build/fw/coolherd.elf (arm-none-eabi-nm) and refuses any address that is not
a word in SRAM 0x20000000-0x20009FFF (40 KB, inside the 0x20000000-0x2000FFFF limit). First a read-only J-Link
session checks that the board runs this ELF's probe (g_probe_magic = 0x74733470 at its address), that the probe
is idle (g_probe_cmd = 0) and that the store opened (g_probe_init = 0). Only then a second session writes the
command with one w4 to g_probe_cmd; read-only sessions follow until g_probe_seq advances or the timeout passes.
Every J-Link command file holds only connect, mem32, that one w4 and exit, and is checked before JLinkExe runs.
The core is never halted or reset.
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
SRAM = (0x20000000, 0x20000000 + 0xA000)   # RAM_LENGTH 0xa000 (fw/e2/build_reference/memory_regions.ld)
MAGIC = 0x74733470                          # PROBE_MAGIC in fw/port/probe_store.c
WRITES = {2, 4}
MAP_WORDS = 32
# name -> words read
SYMS = {"g_probe_magic": 1, "g_probe_cmd": 1, "g_probe_seq": 1, "g_probe_res": 1, "g_probe_val": 1,
        "g_probe_us": 1, "g_probe_init": 1, "g_store_longest_us": 1, "g_store_err": 1, "g_probe_map": MAP_WORDS}
WHAT = {1: "blank check block 63 word 0 (1 blank, 0 programmed, -1 error)",
        2: "program 0xC0FFEE01 into block 63 word 0 (0 ok, -1 error, -4 refused: not blank)",
        3: "read block 63 word 0 (0 ok, value below; -1 error)",
        4: "erase block 63 (0 ok, -1 error)",
        5: "blank check block 63 (count of blank words of 16; -1 error)",
        6: "blank check all 1024 words (count of blank words; -1 error)"}


def symbols(elf):
    out = subprocess.run(["arm-none-eabi-nm", str(elf)], capture_output=True, text=True, check=True).stdout
    found = {}
    for f in (l.split() for l in out.splitlines()):
        if len(f) == 3 and f[2] in SYMS:
            if f[2] in found:
                raise SystemExit(f"{f[2]}: more than one match in {elf}")
            found[f[2]] = int(f[0], 16)
    missing = sorted(set(SYMS) - set(found))
    if missing:
        raise SystemExit(f"{elf} is not the p4 store probe (missing {', '.join(missing)}); "
                         "build it with make fw FWNAME=ra6e2-p4 PROBE=store")
    for name, addr in found.items():
        if addr % 4 or not (SRAM[0] <= addr and addr + 4 * SYMS[name] <= SRAM[1]):
            raise SystemExit(f"{name} at 0x{addr:08X}: not a word-aligned SRAM address, refusing")
    return found


FAILED = re.compile(r"(?i:could not write)|\bERROR\b")


def jlink(lines, allowed, workdir, what):
    """Run one command file; stop when JLinkExe fails or reports a refused write or an error."""
    cmd = Path(workdir) / "probe.jlink"
    cmd.write_text("".join(l + "\n" for l in lines))
    if not all(any(a.fullmatch(l) for a in allowed) for l in cmd.read_text().splitlines()):
        raise SystemExit(f"unexpected line in {cmd}, aborting before JLinkExe")
    r = subprocess.run(JLINK + ["-CommandFile", str(cmd)], capture_output=True, text=True)
    bad = [l.strip() for l in (r.stdout + "\n" + r.stderr).splitlines() if FAILED.search(l)]
    if r.returncode != 0 or bad:
        sys.stderr.write(r.stdout[-2000:] + r.stderr[-2000:])
        raise SystemExit(f"{what}: JLinkExe exit code {r.returncode}"
                         + (f", reported: {' | '.join(bad[:3])}" if bad else ""))
    words = {}
    for line in r.stdout.splitlines():
        m = re.match(r"\s*([0-9A-Fa-f]{8}) = ((?:[0-9A-Fa-f]{8}\s*)+)", line)
        if m:
            base = int(m.group(1), 16)
            for i, w in enumerate(m.group(2).split()):
                words[base + 4 * i] = int(w, 16)
    return words, r


def snapshot(addrs, words, r):
    got = {}
    for name, n in SYMS.items():
        vals = [words.get(addrs[name] + 4 * i) for i in range(n)]
        if None in vals:
            sys.stderr.write(r.stdout[-2000:] + r.stderr[-2000:])
            raise SystemExit(f"{name}: J-Link output did not contain all {n} word(s)")
        got[name] = vals if n > 1 else vals[0]
    return got


def s32(v):
    return v - (1 << 32) if v & 0x80000000 else v


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("cmd", type=int, choices=range(1, 7), metavar="cmd", help="1..6")
    ap.add_argument("--i-have-a-yes", action="store_true", help="required for 2 and 4 (they write data flash)")
    ap.add_argument("--timeout", type=float, default=10.0, help="seconds to wait for g_probe_seq (default 10)")
    ap.add_argument("--elf", default=str(ELF))
    a = ap.parse_args(argv)
    if a.cmd in WRITES and not a.i_have_a_yes:
        raise SystemExit(f"command {a.cmd} writes data flash: run it only with the person's yes, and add --i-have-a-yes")

    addrs = symbols(a.elf)
    reads = [f"mem32 0x{addrs[n]:08X} {SYMS[n]}" for n in SYMS]
    read_ok = [re.compile(r"connect|exit"), re.compile(r"mem32 0x[0-9A-F]{8} [0-9]{1,2}")]
    write_ok = read_ok + [re.compile(f"w4 0x{addrs['g_probe_cmd']:08X} 0x0000000{a.cmd}")]

    (ROOT / "build").mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="probe_cmd.", dir=ROOT / "build") as d:
        before = snapshot(addrs, *jlink(["connect"] + reads + ["exit"], read_ok, d,
                                        "read-only check before the write failed; nothing written"))
        if before["g_probe_magic"] != MAGIC:
            raise SystemExit(f"g_probe_magic at 0x{addrs['g_probe_magic']:08X} is 0x{before['g_probe_magic']:08X}, "
                             f"not 0x{MAGIC:08X}: the board does not run this ELF's p4 probe; nothing written")
        if before["g_probe_cmd"] != 0:
            raise SystemExit(f"g_probe_cmd is {before['g_probe_cmd']}: the probe is busy; nothing written")
        if before["g_probe_init"] != 0:
            raise SystemExit(f"store_init failed on the board (g_probe_init {s32(before['g_probe_init'])}, "
                             f"g_store_err {before['g_store_err']}); nothing written")
        seq0 = before["g_probe_seq"]

        t0 = time.monotonic()
        lines = ["connect", f"w4 0x{addrs['g_probe_cmd']:08X} 0x{a.cmd:08X}"] + reads + ["exit"]
        after = snapshot(addrs, *jlink(lines, write_ok, d,
                                       f"the write of command {a.cmd} to g_probe_cmd was refused or failed; "
                                       "the step may not have run, read g_probe_cmd and g_probe_seq before retrying"))
        while after["g_probe_seq"] == seq0:
            if time.monotonic() - t0 > a.timeout:
                raise SystemExit(f"g_probe_seq stayed {seq0} for {a.timeout} s (g_probe_cmd {after['g_probe_cmd']}): "
                                 "the step did not complete")
            after = snapshot(addrs, *jlink(["connect"] + reads + ["exit"], read_ok, d,
                                           "read-only poll after the write failed"))

    res = s32(after["g_probe_res"])
    print(f"cmd {a.cmd}: {WHAT[a.cmd]}")
    print(f"seq {seq0} -> {after['g_probe_seq']}")
    print(f"g_probe_res = {res}")
    if a.cmd == 3 and res == 0:
        print(f"g_probe_val = 0x{after['g_probe_val']:08X}")
    if a.cmd in (5, 6) and res >= 0:
        n = 1 if a.cmd == 5 else MAP_WORDS
        print("g_probe_map (bit set = blank word) = " + " ".join(f"{w:08X}" for w in after["g_probe_map"][:n]))
    print(f"g_probe_us (longest flash call of this step) = {after['g_probe_us']}")
    print(f"store_longest_us (since boot) = {after['g_store_longest_us']}")
    print(f"g_store_err (last failed driver call, 0 none) = {after['g_store_err']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
