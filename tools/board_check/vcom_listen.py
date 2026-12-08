#!/usr/bin/env python3
"""Listen on the J-Link virtual COM port and show what the board sends.

Standard library only. Read-only unless --send is given.

  python3 vcom_listen.py                 # 115200 baud, 10 s
  python3 vcom_listen.py --scan          # try common bauds, rank by printable ratio
  python3 vcom_listen.py --send '\r\n'   # poke the board once, then listen
"""
import argparse
import os
import select
import sys
import termios
import time

DEFAULT_PORT = "/dev/serial/by-id/usb-SEGGER_J-Link_001087751242-if00"
BAUDS = {
    9600: termios.B9600, 19200: termios.B19200, 38400: termios.B38400,
    57600: termios.B57600, 115200: termios.B115200, 230400: termios.B230400,
    460800: termios.B460800, 921600: termios.B921600,
}


def open_port(path: str, baud: int) -> int:
    fd = os.open(path, os.O_RDWR | os.O_NOCTTY | os.O_NONBLOCK)
    attrs = termios.tcgetattr(fd)
    cc = attrs[6]
    cc[termios.VMIN] = 0
    cc[termios.VTIME] = 0
    cflag = termios.CS8 | termios.CREAD | termios.CLOCAL
    termios.tcsetattr(fd, termios.TCSANOW, [0, 0, cflag, 0, BAUDS[baud], BAUDS[baud], cc])
    termios.tcflush(fd, termios.TCIOFLUSH)
    return fd


def printable_ratio(data: bytes) -> float:
    if not data:
        return 0.0
    ok = sum(1 for b in data if 32 <= b < 127 or b in (9, 10, 13))
    return ok / len(data)


def capture(path: str, baud: int, seconds: float, send: bytes | None, echo: bool) -> bytes:
    fd = open_port(path, baud)
    try:
        if send:
            os.write(fd, send)
        buf = bytearray()
        end = time.monotonic() + seconds
        while (left := end - time.monotonic()) > 0:
            r, _, _ = select.select([fd], [], [], min(left, 0.2))
            if r:
                chunk = os.read(fd, 4096)
                buf += chunk
                if echo:
                    sys.stdout.write(chunk.decode("ascii", "replace"))
                    sys.stdout.flush()
        return bytes(buf)
    finally:
        os.close(fd)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", default=DEFAULT_PORT)
    ap.add_argument("--baud", type=int, default=115200, choices=sorted(BAUDS))
    ap.add_argument("--seconds", type=float, default=10.0)
    ap.add_argument("--scan", action="store_true", help="try every baud for --seconds each")
    ap.add_argument("--send", help="string to send once first; \\r and \\n escapes allowed")
    a = ap.parse_args()

    send = a.send.encode().decode("unicode_escape").encode("latin-1") if a.send else None

    if a.scan:
        print(f"{'baud':>7}  {'bytes':>6}  printable")
        for baud in sorted(BAUDS):
            data = capture(a.port, baud, a.seconds, send, echo=False)
            print(f"{baud:>7}  {len(data):>6}  {printable_ratio(data):.0%}")
        return 0

    print(f"--- {a.port} @ {a.baud} for {a.seconds:.0f} s ---")
    data = capture(a.port, a.baud, a.seconds, send, echo=True)
    print(f"\n--- {len(data)} bytes, {printable_ratio(data):.0%} printable ---")
    if data:
        print("first bytes (hex):", data[:64].hex(" "))
    return 0


if __name__ == "__main__":
    sys.exit(main())
