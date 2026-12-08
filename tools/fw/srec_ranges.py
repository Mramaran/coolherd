#!/usr/bin/env python3
"""Print the address ranges an S-record file writes, one 'start-end' (inclusive, hex) per line.

Exits 1 on a malformed file (non-hex character, bad byte count, bad checksum, S5/S6 count that does not
match the number of data records, overlapping data), 2 when the file writes nothing or a range check fails.
  --within LO-HI   every range must lie inside LO..HI (inclusive)
  --exact LO-HI    the file must write exactly one range, LO..HI
  --extract DIR    after the checks pass, write each range's bytes to DIR/0xSTART.bin (used by flash.sh)
S0 (header) records carry no target address and never count as a range.
"""
import argparse
import os
import re
import sys

ADDR_BYTES = {"1": 2, "2": 3, "3": 4}       # data records
OTHER = {"0": 2, "5": 2, "6": 3, "7": 4, "8": 3, "9": 2}   # header, count, start address
HEX = re.compile(r"[0-9A-Fa-f]+")


class SrecError(Exception):
    pass


def records(path):
    """Return the data records of path as a list of (address, bytes), after checking every record."""
    data = []
    counts = []
    with open(path, "r", encoding="ascii", errors="strict", newline="") as f:
        for n, raw in enumerate(f, 1):
            line = raw.rstrip("\r\n")
            if not line:
                continue
            if len(line) < 4 or line[0] != "S" or line[1] not in "0123456789" or line[1] == "4":
                raise SrecError(f"line {n}: not an S-record")
            hexpart = line[2:]
            if not HEX.fullmatch(hexpart):
                raise SrecError(f"line {n}: non-hex character in record")
            if len(hexpart) % 2:
                raise SrecError(f"line {n}: odd number of hex digits")
            body = bytes.fromhex(hexpart)
            count = body[0]
            if count != len(body) - 1:
                raise SrecError(f"line {n}: byte count {count} != {len(body) - 1}")
            if (sum(body) & 0xFF) != 0xFF:
                raise SrecError(f"line {n}: bad checksum")
            kind = line[1]
            alen = ADDR_BYTES.get(kind) or OTHER[kind]
            if count < alen + 1:
                raise SrecError(f"line {n}: record too short")
            addr = int.from_bytes(body[1:1 + alen], "big")
            if kind in ADDR_BYTES:
                data.append((addr, body[1 + alen:-1]))
            elif kind in "56":
                if count != alen + 1:
                    raise SrecError(f"line {n}: count record carries data")
                counts.append((n, addr))
    for n, value in counts:
        if value != len(data):
            raise SrecError(f"line {n}: count record says {value} data records, file has {len(data)}")
    return data


def image(path):
    """Return the merged list of (start, end_inclusive, bytes) written by the data records of path."""
    spans = sorted((a, d) for a, d in records(path) if d)
    merged = []
    for lo, d in spans:
        hi = lo + len(d) - 1
        if merged and lo <= merged[-1][1] + 1:
            if lo <= merged[-1][1]:
                raise SrecError(f"overlapping data at 0x{lo:08X}")
            merged[-1] = (merged[-1][0], hi, merged[-1][2] + d)
        else:
            merged.append((lo, hi, bytes(d)))
    return merged


def parse(path):
    """Return the merged list of (start, end_inclusive) written by the data records of path."""
    return [(lo, hi) for lo, hi, _ in image(path)]


def span(text):
    lo, _, hi = text.partition("-")
    return int(lo, 16), int(hi, 16)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("file")
    ap.add_argument("--within", type=span)
    ap.add_argument("--exact", type=span)
    ap.add_argument("--extract")
    a = ap.parse_args(argv)
    try:
        img = image(a.file)
    except (SrecError, OSError, UnicodeDecodeError, KeyError) as e:
        print(f"{a.file}: {e}", file=sys.stderr)
        return 1
    ranges = [(lo, hi) for lo, hi, _ in img]
    for lo, hi in ranges:
        print(f"0x{lo:08X}-0x{hi:08X} ({hi - lo + 1} bytes)")
    if not ranges:
        print(f"{a.file}: writes nothing", file=sys.stderr)
        return 2
    if a.within:
        bad = [r for r in ranges if r[0] < a.within[0] or r[1] > a.within[1]]
        if bad:
            print(f"{a.file}: range 0x{bad[0][0]:08X}-0x{bad[0][1]:08X} outside "
                  f"0x{a.within[0]:08X}-0x{a.within[1]:08X}", file=sys.stderr)
            return 2
    if a.exact and ranges != [a.exact]:
        print(f"{a.file}: expected exactly 0x{a.exact[0]:08X}-0x{a.exact[1]:08X}", file=sys.stderr)
        return 2
    if a.extract:
        os.makedirs(a.extract, exist_ok=True)
        for lo, _, d in img:
            with open(os.path.join(a.extract, f"0x{lo:08X}.bin"), "wb") as f:
                f.write(d)
    return 0


if __name__ == "__main__":
    sys.exit(main())
