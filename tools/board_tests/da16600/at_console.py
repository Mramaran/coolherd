"""Send one AT command through the RAM test program's console and print the module's reply.

Usage: python3 -I at_console.py "AT+WFSCAN" [wait_seconds]
Needs run.sh to have been run since the board was last powered (stage "OK received").
Offsets follow struct result in main.c.
"""
import subprocess
import sys
import tempfile
import time

BASE = 0x20000000
OFF_SCAN_LEN, OFF_SCAN_ERR, OFF_BUF, OFF_FLAG, OFF_CMD = 196, 200, 204, 1228, 1232
JLINK = ["JLinkExe", "-NoGui", "1", "-device", "R7FA6E2BB", "-if", "SWD",
         "-speed", "4000", "-autoconnect", "1", "-CommandFile"]


def jlink(lines: list[str]) -> str:
    with tempfile.NamedTemporaryFile("w", suffix=".jlink", delete=False) as f:
        f.write("connect\n" + "\n".join(lines) + "\nexit\n")
        name = f.name
    return subprocess.run(JLINK + [name], capture_output=True, text=True, timeout=60).stdout


def read_bytes(addr: int, n: int) -> bytes:
    out = jlink([f"mem8 {addr:#x} {n:#x}"])
    data = bytearray()
    for line in out.splitlines():
        parts = line.split(" = ")
        if len(parts) == 2 and len(parts[0]) == 8:
            try:
                int(parts[0], 16)
            except ValueError:
                continue
            data += bytes(int(b, 16) for b in parts[1].split())
    return bytes(data[:n])


def main() -> int:
    cmd = sys.argv[1].encode("ascii") + b"\r"
    wait = float(sys.argv[2]) if len(sys.argv) > 2 else 3.0
    if len(cmd) > 63:
        print("command too long (max 62 characters)")
        return 1
    hdr = read_bytes(BASE, 8)
    if hdr[:4] != (0xDA166001).to_bytes(4, "little") or hdr[4] != 4:
        print("console not running (run ./run.sh first)")
        return 1
    writes = [f"w4 {BASE + OFF_SCAN_LEN:#x} 0", f"w4 {BASE + OFF_SCAN_ERR:#x} 0"]
    writes += [f"w1 {BASE + OFF_CMD + i:#x} {b:#x}" for i, b in enumerate(cmd + b"\0")]
    writes += [f"w4 {BASE + OFF_FLAG:#x} 1"]
    jlink(writes)
    t0 = time.monotonic()
    time.sleep(wait)
    meta = read_bytes(BASE + OFF_SCAN_LEN, 8)
    n = int.from_bytes(meta[:4], "little")
    errs = int.from_bytes(meta[4:8], "little")
    flag = read_bytes(BASE + OFF_FLAG, 4)
    body = read_bytes(BASE + OFF_BUF, min(n, 1024)) if n else b""
    print(f"sent {cmd!r}; after {time.monotonic() - t0:.1f} s: {n} bytes, uart errors {errs}, "
          f"command {'still pending' if flag[0] else 'sent'}")
    if n > 1024:
        print("(reply longer than the 1024-byte buffer; truncated)")
    print(body.decode("ascii", "replace"))
    return 0


if __name__ == "__main__":
    sys.exit(main())
