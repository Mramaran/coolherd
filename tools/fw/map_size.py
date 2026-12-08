#!/usr/bin/env python3
"""Size report from a GNU ld .map file of the RA6E2 firmware (fw/Makefile writes it to build/fw/size.txt).

Flash = output sections in code flash (0x00000000-0x0003FFFF) plus the flash copy of initialised RAM data
(__ram_from_flash$$). RAM = every output section in RAM (0x20000000-0x20009FFF); the main stack
(.bss.g_main_stack) and heap (.bss.g_heap) are shown separately inside it.
"""
import re
import sys

FLASH = (0x00000000, 0x00040000)
RAM = (0x20000000, 0x2000A000)

OUT_RE = re.compile(r"^([^\s]+)(?:\s+0x([0-9a-fA-F]+)\s+0x([0-9a-fA-F]+)(?:\s+load address 0x([0-9a-fA-F]+))?)?\s*$")
IN_RE = re.compile(r"^ ([^\s*]+)(?:\s+0x([0-9a-fA-F]+)\s+0x([0-9a-fA-F]+)\s+(\S.*))?\s*$")
CONT_RE = re.compile(r"^\s+0x([0-9a-fA-F]+)\s+0x([0-9a-fA-F]+)(?:\s+load address 0x([0-9a-fA-F]+)|\s+(\S.*))?\s*$")


def parse(lines):
    outs, ins = [], []
    pending = None
    started = False
    for line in lines:
        line = line.rstrip("\n")
        if not started:
            started = line.startswith("Linker script and memory map")
            continue
        if pending:
            m = CONT_RE.match(line)
            kind, name = pending
            pending = None
            if m:
                vma, size = int(m.group(1), 16), int(m.group(2), 16)
                if kind == "out":
                    lma = int(m.group(3), 16) if m.group(3) else None
                    outs.append((name, vma, size, lma))
                else:
                    ins.append((name, vma, size, m.group(4) or ""))
                continue
        if not line or line.startswith(("LOAD ", "START GROUP", "END GROUP", "OUTPUT(")):
            continue
        if line[0] not in " \t":
            m = OUT_RE.match(line)
            if m and not m.group(1).startswith(("/DISCARD/", "*")):
                if m.group(2):
                    lma = int(m.group(4), 16) if m.group(4) else None
                    outs.append((m.group(1), int(m.group(2), 16), int(m.group(3), 16), lma))
                else:
                    pending = ("out", m.group(1))
        elif line.startswith(" ") and not line.startswith("  "):
            m = IN_RE.match(line)
            if m:
                if m.group(2):
                    ins.append((m.group(1), int(m.group(2), 16), int(m.group(3), 16), m.group(4)))
                else:
                    pending = ("in", m.group(1))
    return outs, ins


NOT_LOADED = (".debug", ".ARM.attributes", ".comment", ".stab", ".gnu.attributes")


def inside(addr, region):
    return region[0] <= addr < region[1]


def main(path):
    with open(path, encoding="utf-8", errors="replace") as f:
        outs, ins = parse(f)
    outs = [o for o in outs if not o[0].startswith(NOT_LOADED)]
    ins = [i for i in ins if not i[0].startswith(NOT_LOADED)]
    if not outs:
        print(f"{path}: no memory map found", file=sys.stderr)
        return 1
    flash_secs = [(n, s) for n, v, s, _ in outs if inside(v, FLASH) and s]
    flash_secs += [(n + " (load image)", s) for n, v, s, lma in outs
                   if n == "__ram_from_flash$$" and s and lma is not None and inside(lma, FLASH)]
    ram_secs = [(n, s) for n, v, s, _ in outs if inside(v, RAM) and s]
    flash = sum(s for _, s in flash_secs)
    ram = sum(s for _, s in ram_secs)
    stack = sum(s for n, v, s, _ in ins if n == ".bss.g_main_stack" and inside(v, RAM))
    heap = sum(s for n, v, s, _ in ins if n == ".bss.g_heap" and inside(v, RAM))

    print(f"Source: {path}")
    print(f"Code flash (code + constants + initialised-data image): {flash} bytes "
          f"({flash / 1024:.1f} KB) of {FLASH[1]} ({FLASH[1] // 1024} KB), {100 * flash / FLASH[1]:.1f} %")
    for n, s in flash_secs:
        print(f"  {n:40s} {s:8d}")
    print(f"RAM (.data + .bss + stack + heap): {ram} bytes ({ram / 1024:.1f} KB) of "
          f"{RAM[1] - RAM[0]} ({(RAM[1] - RAM[0]) // 1024} KB), {100 * ram / (RAM[1] - RAM[0]):.1f} %")
    for n, s in ram_secs:
        print(f"  {n:40s} {s:8d}")
    print(f"  of which main stack {stack}, heap {heap}, data and bss {ram - stack - heap}")
    print("Ten largest input sections (functions and objects, -ffunction-sections/-fdata-sections):")
    placed = [(s, n, o) for n, v, s, o in ins
              if s and (inside(v, FLASH) or inside(v, RAM))]
    for s, n, o in sorted(placed, reverse=True)[:10]:
        print(f"  {s:8d}  {n:40s} {o.rsplit('/', 1)[-1]}")
    return 0


if __name__ == "__main__":
    if len(sys.argv) != 2:
        print("usage: map_size.py <file.map>", file=sys.stderr)
        sys.exit(1)
    sys.exit(main(sys.argv[1]))
