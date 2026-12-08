"""Talk to the DA16600 through the RAM test program's console (run.sh must have loaded it).

Modes:
  at_console.py "AT+SDKVER" [--wait S] [--save FILE] [--pulse]   one command (or only --pulse)
  at_console.py --script FILE [--script-timeout S]               one command per line
  at_console.py --follow SECONDS [--count PREFIX] [CMD]          follow the reply ring
Secrets: --secret NAME (repeatable) asks for NAME with getpass and replaces {NAME} in commands in
memory only; every printed or saved byte shows <redacted> in its place.

All J-Link commands go through the stdin of one JLinkExe process (no command files). Only the
SRAM range 0x20000000-0x2000FFFF is ever accessed; nothing is loaded or erased.
Offsets follow struct result in main.c (the layout up to scan_buf is what decode.py reads).
"""
import argparse
import getpass
import os
import re
import select
import subprocess
import sys
import time

BASE = 0x20000000
OFF_SCAN_LEN, OFF_SCAN_ERR, OFF_BUF = 196, 200, 204
RING = 1024
OFF_FLAG, OFF_CMD, CMD_SIZE = 1228, 1232, 320
OFF_PULSE_FLAG, OFF_PULSE_RX = 1552, 1556
MAX_CMD_CHARS = CMD_SIZE - 2          # 318 characters, then \r, then NUL
RAM_LO, RAM_HI = 0x20000000, 0x2000FFFF
JLINK = ["JLinkExe", "-NoGui", "1", "-device", "R7FA6E2BB", "-if", "SWD", "-speed", "4000",
         "-autoconnect", "1"]
GRAN = "observed at host polling granularity"


class JLinkError(RuntimeError):
    pass


class JLink:
    """One JLinkExe process driven through its stdin; replies are read from its stdout."""

    def __init__(self) -> None:
        self.p = subprocess.Popen(JLINK, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                  stderr=subprocess.STDOUT)
        self.buf = b""
        try:
            self._until(lambda b: b"Cortex-M33 identified." in b, 20)
        except BaseException:
            self.p.kill()
            self.p.wait()
            raise
        self.buf = b""

    def _fill(self, timeout: float) -> bool:
        r, _, _ = select.select([self.p.stdout], [], [], timeout)
        if not r:
            return False
        chunk = os.read(self.p.stdout.fileno(), 65536)
        if not chunk:
            raise JLinkError("JLinkExe ended")
        self.buf += chunk
        return True

    def _until(self, done, timeout: float) -> bytes:
        end = time.monotonic() + timeout
        while not done(self.buf):
            left = end - time.monotonic()
            if left <= 0:
                raise JLinkError("timeout waiting for JLinkExe output")
            self._fill(min(left, 0.2))
        return self.buf

    @staticmethod
    def _check(addr: int, nbytes: int) -> None:
        if addr % 4 or nbytes % 4 or not (RAM_LO <= addr and addr + nbytes - 1 <= RAM_HI):
            raise JLinkError(f"refusing access outside SRAM or unaligned: {addr:#x}+{nbytes}")

    def send(self, line: str) -> None:
        self.p.stdin.write((line + "\n").encode("ascii"))
        self.p.stdin.flush()

    def mem32(self, addr: int, nwords: int) -> list[int]:
        self._check(addr, nwords * 4)
        self.buf = b""
        self.send(f"mem32 {addr:#x} {nwords:#x}")

        def words(b: bytes) -> list[int]:
            out: list[int] = []
            for line in b.decode("ascii", "replace").splitlines():
                m = re.match(r"^([0-9A-Fa-f]{8}) = ((?:[0-9A-Fa-f]{8} ?)+)$", line.strip())
                if m:
                    out += [int(w, 16) for w in m.group(2).split()]
            return out

        self._until(lambda b: len(words(b)) >= nwords, 5)
        return words(self.buf)[:nwords]

    def write32(self, addr: int, value: int) -> None:
        self._check(addr, 4)
        self.send(f"w4 {addr:#x} {value:#x}")

    def close(self) -> None:
        try:
            self.send("exit")
            self.p.wait(10)
        except Exception:
            self.p.kill()


class Redactor:
    """One scrubbing rule for everything the tool prints or saves.

    A full occurrence of a secret becomes <redacted>. A tail of the output that is the start of a
    longer secret (length >= 1, shorter than that secret) becomes <redacted-partial> at the end
    of the stream; in streaming use it is held back until more bytes decide it.
    """

    def __init__(self, secrets: dict[str, str]) -> None:
        self.vals = sorted((v.encode() for v in secrets.values() if v), key=len, reverse=True)
        self.pat = re.compile(b"|".join(re.escape(v) for v in self.vals)) if self.vals else None
        self.buf = b""      # raw bytes held back: a possible secret start

    def _scrub(self, raw: bytes, final: bool) -> tuple[bytes, bytes]:
        if not self.vals:
            return raw, b""
        k = 0
        for v in self.vals:
            for n in range(min(len(v) - 1, len(raw)), k, -1):
                if raw.endswith(v[:n]):
                    k = n
                    break
        t = len(raw) - k
        for m in self.pat.finditer(raw):
            if m.start() < t < m.end():
                t = m.start()
        out = self.pat.sub(b"<redacted>", raw[:t])
        if t == len(raw):
            return out, b""
        if final:
            return out + b"<redacted-partial>", b""
        return out, raw[t:]

    def whole(self, data: bytes) -> bytes:
        return self._scrub(data, True)[0]

    def feed_exact(self, data: bytes) -> bytes:
        out, self.buf = self._scrub(self.buf + data, False)
        return out

    def flush(self) -> bytes:
        out = self._scrub(self.buf, True)[0]
        self.buf = b""
        return out


def reply_done(r: bytes) -> bool:
    """True once the reply holds a complete OK line or a complete ERROR line."""
    return b"\r\nOK\r\n" in r or r.startswith(b"OK\r\n") or re.search(rb"(^|\n)ERROR[^\r\n]*\r\n", r) is not None


def show(b: bytes) -> str:
    return b.decode("ascii", "replace")


class Console:
    def __init__(self, jl: JLink) -> None:
        self.jl = jl
        self.pos = jl.mem32(BASE + OFF_SCAN_LEN, 1)[0]     # first byte not yet consumed
        self.err0 = jl.mem32(BASE + OFF_SCAN_ERR, 1)[0]
        self.err = self.err0
        self.lost = 0

    def ring_read(self, first: int, last: int) -> bytes:
        a0, a1 = first & ~3, (last + 3) & ~3
        r0 = a0 % RING
        n1 = min(a1 - a0, RING - r0)
        words = self.jl.mem32(BASE + OFF_BUF + r0, n1 // 4)
        if a1 - a0 > n1:
            words += self.jl.mem32(BASE + OFF_BUF, (a1 - a0 - n1) // 4)
        raw = b"".join(w.to_bytes(4, "little") for w in words)
        return raw[first - a0:first - a0 + (last - first)]

    def poll(self) -> bytes:
        total, self.err = self.jl.mem32(BASE + OFF_SCAN_LEN, 2)
        avail = (total - self.pos) & 0xFFFFFFFF
        if avail == 0:
            return b""
        start = self.pos
        if avail > RING:
            self.lost += avail - RING
            start = total - RING
        data = self.ring_read(start, total)
        total2 = self.jl.mem32(BASE + OFF_SCAN_LEN, 1)[0]
        over = (total2 - start) & 0xFFFFFFFF
        if over > RING:                       # the oldest bytes were overwritten while reading
            drop = min(over - RING, len(data))
            data = data[drop:]
            self.lost += drop
        self.pos = total
        return data

    def flag(self, off: int) -> int:
        return self.jl.mem32(BASE + off, 1)[0]

    def send(self, cmd: bytes) -> float:
        """Write cmd (already ending in \\r) and set cmd_flag; returns the time just before the flag write."""
        if len(cmd) > MAX_CMD_CHARS + 1:
            raise JLinkError(f"command too long ({len(cmd) - 1} characters, max {MAX_CMD_CHARS})")
        end = time.monotonic() + 3
        while self.flag(OFF_FLAG) != 0:
            if time.monotonic() > end:
                raise JLinkError("cmd_flag still 1 after 3 s; previous command not sent")
        padded = cmd + b"\0" * (4 - len(cmd) % 4)
        for i in range(0, len(padded), 4):
            self.jl.write32(BASE + OFF_CMD + i, int.from_bytes(padded[i:i + 4], "little"))
        t0 = time.monotonic()
        self.jl.write32(BASE + OFF_FLAG, 1)
        return t0

    def wipe_cmd(self, timeout: float = 3) -> bool:
        """Zero the cmd field once the firmware has sent it (it held a secret). True when wiped."""
        end = time.monotonic() + timeout
        while self.flag(OFF_FLAG) != 0:
            if time.monotonic() > end:
                return False
        for i in range(0, CMD_SIZE, 4):
            self.jl.write32(BASE + OFF_CMD + i, 0)
        return True

    def collect(self, t0: float, stop, limit: float, sink=None) -> tuple[bytes, float | None, float | None]:
        """Poll until stop(reply) or limit seconds after t0. Returns (reply, first_byte_s, stop_s)."""
        reply, first, stopped = b"", None, None
        while True:
            data = self.poll()
            now = time.monotonic() - t0
            if data:
                if first is None:
                    first = now
                reply += data
                if sink:
                    sink(data)
            if stop and stop(reply):
                stopped = now
                break
            if now >= limit:
                break
        return reply, first, stopped


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("command", nargs="?", help="AT command; {NAME} is replaced by a --secret value")
    ap.add_argument("--wait", type=float, default=3.0, help="seconds to collect after a single command")
    ap.add_argument("--save", metavar="FILE", help="write the (redacted) raw reply bytes")
    ap.add_argument("--pulse", action="store_true", help="pulse P005 low ~20 ms (sets pulse_flag)")
    ap.add_argument("--script", metavar="FILE")
    ap.add_argument("--script-timeout", type=float, default=0.3)
    ap.add_argument("--follow", type=float, metavar="SECONDS")
    ap.add_argument("--count", metavar="PREFIX", help="with --follow: count lines starting with PREFIX")
    ap.add_argument("--secret", action="append", default=[], metavar="NAME")
    a = ap.parse_args()
    if not (a.command or a.pulse or a.script or a.follow is not None):
        ap.error("give a command, --pulse, --script or --follow")

    secrets: dict[str, str] = {}
    for name in a.secret:
        v = getpass.getpass(f"value for {name} (not echoed): ")
        if not v or any(c in v for c in "\r\n\0") or not v.isascii():
            print(f"secret {name}: empty, non-ASCII or contains a line break")
            return 1
        secrets[name] = v
    red = Redactor(secrets)

    dirty = False       # cmd field may still hold a secret
    wipe_failed = False

    def wipe() -> None:
        nonlocal wipe_failed
        if not con.wipe_cmd():
            wipe_failed = True
            print("WARNING: cmd_flag never cleared, so the command field in SRAM may still hold a secret",
                  file=sys.stderr)

    def prepare(tmpl: str) -> tuple[bytes, str]:
        nonlocal dirty
        real, shown = tmpl, tmpl
        for n, v in secrets.items():
            if "{" + n + "}" in tmpl:
                dirty = True
            real = real.replace("{" + n + "}", v)
            shown = shown.replace("{" + n + "}", "<redacted>")
        if not real.isascii():
            raise JLinkError("command is not ASCII")
        return real.encode("ascii") + b"\r", show(red.whole(shown.encode("ascii", "replace")))

    jl = None
    con = None
    try:
        jl = JLink()
        hdr = jl.mem32(BASE, 2)
        if hdr[0] != 0xDA166001 or hdr[1] != 4:
            print("console not running (run ./run.sh first)")
            return 1
        con = Console(jl)
        saved = b""
        out = sys.stdout

        if a.script:

            lines = [l.rstrip("\r\n") for l in open(a.script, encoding="ascii")]
            lines = [l for l in lines if l.strip() and not l.lstrip().startswith("#")]
            for tmpl in lines:
                cmd, shown = prepare(tmpl)
                t0 = con.send(cmd)
                reply, first, stopped = con.collect(
                    t0, reply_done, a.script_timeout)
                saved += reply
                if dirty:
                    wipe()
                tt = f"{stopped * 1000:.0f} ms" if stopped is not None else f"no OK/ERROR in {a.script_timeout * 1000:.0f} ms"
                ft = f"{first * 1000:.0f} ms" if first is not None else "none"
                print(f"> {shown}\n  {len(reply)} bytes, to OK/ERROR: {tt}, first byte: {ft} ({GRAN}), "
                      f"uart errors so far {con.err - con.err0}")
                txt = show(red.feed_exact(reply))
                print("  " + txt.replace("\r", "").replace("\n", "\n  "))
            rest = show(red.flush())
            if rest:
                print("  " + rest.replace("\r", "").replace("\n", "\n  "))
            if con.lost:
                print(f"bytes lost to ring overrun: {con.lost}")

        elif a.follow is not None:
            if a.command:
                cmd, shown = prepare(a.command)
                con.send(cmd)
                if dirty:
                    wipe()
                print(f"> {shown}")
            if a.pulse:
                jl.write32(BASE + OFF_PULSE_FLAG, 1)
            t0 = time.monotonic()

            def sink(d: bytes) -> None:
                out.write(show(red.feed_exact(d)))
                out.flush()

            reply, _, _ = con.collect(t0, None, a.follow, sink)
            out.write(show(red.flush()) + "\n")
            saved = reply
            n_lines = None
            if a.count is not None:
                n_lines = sum(1 for l in reply.split(b"\n") if l.lstrip(b"\r").startswith(a.count.encode()))
            print(f"followed {a.follow:.0f} s: {len(reply)} bytes, lost to ring overrun {con.lost}, "
                  f"uart errors {con.err - con.err0}"
                  + (f", lines starting with {a.count!r}: {n_lines}" if n_lines is not None else ""))

        else:
            t_pulse = None
            if a.command:
                cmd, shown = prepare(a.command)
                t0 = con.send(cmd)
                if dirty:
                    wipe()
            else:
                shown, t0 = "(no command)", time.monotonic()
            reply = b""
            during_pulse = False
            if a.pulse:
                tp = time.monotonic()
                jl.write32(BASE + OFF_PULSE_FLAG, 1)
                end = tp + 20
                while True:
                    reply += con.poll()
                    if con.flag(OFF_PULSE_FLAG) == 0 or time.monotonic() > end:
                        break
                t_pulse = time.monotonic() - tp
                during_pulse = bool(reply)
                if con.flag(OFF_PULSE_FLAG) != 0:
                    print("pulse: flag not cleared after 20 s, pulse still in progress or firmware stuck; "
                          "pulse_rx not read")
                else:
                    rx = jl.mem32(BASE + OFF_PULSE_RX, 1)[0]
                    rxs = "SysTick never counted (0xFFFFFFFF), 20 ms not timed" if rx == 0xFFFFFFFF else str(rx)
                    print(f"pulse: flag cleared after {t_pulse * 1000:.0f} ms ({GRAN}); pulse_rx = {rxs}")
            more, first, _ = con.collect(t0, None, a.wait)
            reply += more
            saved = reply
            pending = con.flag(OFF_FLAG)
            ft = (f"{first * 1000:.0f} ms ({GRAN})" if first is not None
                  else "during pulse (not timed)" if during_pulse else "no reply byte")
            print(f"sent {shown}; {len(reply)} bytes, uart errors {con.err - con.err0}, first reply byte {ft}, "
                  f"command {'still pending' if pending else 'sent'}"
                  + (f", bytes lost to ring overrun {con.lost}" if con.lost else ""))
            print(show(red.whole(reply)))

        if a.save:
            os.makedirs(os.path.dirname(os.path.abspath(a.save)), exist_ok=True)
            with open(a.save, "wb") as f:
                f.write(red.whole(saved))
            print(f"saved {len(red.whole(saved))} bytes to {a.save}")
    except JLinkError as e:
        print(f"error: {e}")
        return 1
    finally:
        if con is not None and dirty:
            try:
                wipe()
            except Exception:
                wipe_failed = True
        if jl is not None:
            jl.close()
    return 1 if wipe_failed else 0


if __name__ == "__main__":
    sys.exit(main())
