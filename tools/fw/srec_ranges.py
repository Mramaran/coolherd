#!/usr/bin/env python3
"""Print the address ranges an S-record file writes, one 'start-end' (inclusive, hex) per line.

Exits 1 on a malformed record or a bad checksum, 2 when a range check given on the command line fails.
  --within LO-HI   every range must lie inside LO..HI (inclusive)
  --exact LO-HI    the file must write exactly one range, LO..HI
"""
import argparse
import sys

ADDR_BYTES = {"1": 2, "2": 3, "3": 4}       # data records
OTHER = {"0": 2, "5": 2, "6": 3, "7": 4, "8": 3, "9": 2}   # header, count, start address


class SrecError(Exception):
    pass


def parse(path):
    """Return the merged list of (start, end_inclusive) written by the data records of path."""
    spans = []
    with open(path, "r", encoding="ascii", errors="strict") as f:
        for n, raw in enumerate(f, 1):
            line = raw.rstrip("\r\n")
            if not line:
                continue
            if len(line) < 4 or line[0] != "S" or line[1] not in "0123456789" or line[1] == "4":
                raise SrecError(f"line {n}: not an S-record")
            try:
                body = bytes.fromhex(line[2:])
            except ValueError:
                raise SrecError(f"line {n}: not hex") from None
            count = body[0]
            if count != len(body) - 1:
                raise SrecError(f"line {n}: byte count {count} != {len(body) - 1}")
            if (sum(body) & 0xFF) != 0xFF:
                raise SrecError(f"line {n}: bad checksum")
            kind = line[1]
            alen = ADDR_BYTES.get(kind) or OTHER[kind]
            if count < alen + 1:
                raise SrecError(f"line {n}: record too short")
            if kind in ADDR_BYTES:
                addr = int.from_bytes(body[1:1 + alen], "big")
                size = count - alen - 1
                if size:
                    spans.append((addr, addr + size - 1))
    spans.sort()
    merged = []
    for lo, hi in spans:
        if merged and lo <= merged[-1][1] + 1:
            if lo <= merged[-1][1]:
                raise SrecError(f"overlapping data at 0x{lo:08X}")
            merged[-1] = (merged[-1][0], max(merged[-1][1], hi))
        else:
            merged.append((lo, hi))
    return merged


def span(text):
    lo, _, hi = text.partition("-")
    return int(lo, 16), int(hi, 16)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("file")
    ap.add_argument("--within", type=span)
    ap.add_argument("--exact", type=span)
    a = ap.parse_args(argv)
    try:
        ranges = parse(a.file)
    except (SrecError, OSError, UnicodeDecodeError, KeyError) as e:
        print(f"{a.file}: {e}", file=sys.stderr)
        return 1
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
    return 0


if __name__ == "__main__":
    sys.exit(main())
