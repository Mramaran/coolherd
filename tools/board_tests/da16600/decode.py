"""Decode the DA16600 test's g_res block from a J-Link Commander log written by run.sh."""
import re
import struct
import sys

MDDR = [236, 232, 240, 228, 244, 224, 248, 220, 252]
STAGES = {1: "started", 2: "listened", 3: "sweeping", 4: "OK received", 5: "no OK at any setting"}
N_WORDS = 307
SCAN_STAGES = {0: "not run", 1: "sent, no end seen", 2: "OK", 3: "ERROR first; sent WFMODE=0 and retried",
               4: "no OK"}


def dumps(log: str) -> list[bytes]:
    out, cur = [], None
    for line in log.splitlines():
        if line.startswith("J-Link>mem32 0x20000000"):
            cur = []
            out.append(cur)
            continue
        m = re.match(r"^([0-9A-F]{8}) = ((?:[0-9A-F]{8} ?)+)$", line.strip())
        if cur is not None and m:
            cur.extend(int(w, 16) for w in m.group(2).split())
        elif cur is not None and line.startswith("J-Link>"):
            cur = None
    return [struct.pack("<%dI" % N_WORDS, *d[:N_WORDS]) for d in out if len(d) >= N_WORDS]


def text(b: bytes) -> str:
    return "".join(chr(c) if 32 <= c < 127 else f"\\x{c:02x}" for c in b)


def show(raw: bytes) -> None:
    magic, stage, boot_rx, ok_index = struct.unpack_from("<4I", raw, 0)
    rx = struct.unpack_from("<9I", raw, 16)
    err = struct.unpack_from("<9I", raw, 52)
    resp = raw[88:152]
    boot = raw[152:184]
    resp_len, heartbeat = struct.unpack_from("<2I", raw, 184)
    if magic != 0xDA166001:
        print(f"  program did not start (magic={magic:#010x})")
        return
    print(f"  stage     : {STAGES.get(stage, stage)}   heartbeat={heartbeat}")
    print(f"  boot bytes: {boot_rx}  {text(boot[:min(boot_rx, 32)])!r}")
    for i, m in enumerate(MDDR):
        if rx[i] or err[i] or i == ok_index:
            mark = "  <- OK" if i == ok_index else ""
            print(f"  MDDR {m:3d} (~{125000 * m / 256:7.0f} baud at 8 MHz): rx={rx[i]} errors={err[i]}{mark}")
    print(f"  reply     : {text(resp[:min(resp_len, 64)])!r}  ({resp_len} bytes)")
    scan_stage, scan_len, scan_err = struct.unpack_from("<3I", raw, 192)
    buf = raw[204:204 + min(scan_len, 1024)]
    print(f"  scan      : {SCAN_STAGES.get(scan_stage, scan_stage)}  ({scan_len} bytes, uart errors {scan_err})")
    if scan_len > 1024:
        print("  scan      : reply longer than the 1024-byte buffer; list below is truncated")
    body = buf.decode("ascii", "replace")
    if "+WFSCAN:" in body:
        entries = body.split("+WFSCAN:", 1)[1].split("\n")
        nets = [e.strip("\r") for e in entries if e.count("\t") >= 3]
        print(f"  networks  : {len(nets)}")
        for e in nets:
            f = e.split("\t")
            print(f"    signal {f[2]:>4} dBm  ch/freq {f[1]:>5}  security {f[3]:<22}  ssid {f[4] if len(f) > 4 else ''!r}")
    elif scan_len:
        print(f"  raw       : {text(buf)!r}")


def main() -> int:
    ds = dumps(open(sys.argv[1], encoding="utf-8", errors="replace").read())
    if not ds:
        print("no result dump found; see build/run.log")
        return 1
    for i, d in enumerate(ds):
        print(f"read {i + 1}:")
        show(d)
    return 0


if __name__ == "__main__":
    sys.exit(main())
