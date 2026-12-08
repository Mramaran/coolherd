"""Board emulator: paho + core/node.c through ctypes + the flash model (design 4.6).

One worker thread owns the node. It feeds received lines to node.line, calls node.tick every 100 ms with a
monotonic clock, and forwards every publish to the broker. It has no sensor unless --real gives a constant
bench value, and everything it publishes says fw=emu-..., so nothing downstream can take it for the board."""
import argparse
import os
import queue
import secrets
import sys
import threading
import time
from pathlib import Path
from typing import Callable

from host.link.flash import Flash
from host.link.mqtt import Link, LinkError, Settings, from_env
from host.node_ffi import RESET_POWER, RESET_WDT, Node

FW = "emu-0.2"
TICK_S = 0.1


def parse_real(text: str) -> tuple[int, int]:
    parts = text.split(":")
    if len(parts) != 2:
        raise ValueError(f"expected T:H, got {text!r}")
    t, h = float(parts[0]), float(parts[1])
    if not (-10.0 <= t <= 60.0):
        raise ValueError(f"temperature {t} outside -10..60 degC")
    if not (0.0 <= h <= 100.0):
        raise ValueError(f"humidity {h} outside 0..100 %")
    return round(t * 100), round(h * 100)


def _now_ms() -> int:
    return int(time.monotonic() * 1000) & 0xFFFFFFFF


class Emulator:
    def __init__(self, settings: Settings, flash_path: str | None = None, real: tuple[int, int] | None = None,
                 wdt_s: float = 35.0, drop: "Callable[[str, str, str], bool] | None" = None):
        self.settings = settings
        self.flash_path = flash_path
        self.real = real
        self.wdt_s = wdt_s
        self.drop = drop
        self.flash = Flash(flash_path)
        self.boot, self.wdt = self._load_boot()
        self._inject: "queue.Queue[str]" = queue.Queue()
        self._stop = threading.Event()
        self._first_stat = threading.Event()
        self._stat_sent: str | None = None
        self._thread: threading.Thread | None = None
        self._link: Link | None = None
        self.node = self._new_node(RESET_POWER)

    # boot and watchdog counters, beside the flash file
    def _load_boot(self) -> tuple[int, int]:
        if self.flash_path is None:
            return 1, 0
        p = Path(self.flash_path + ".boot")
        boot, wdt = 0, 0
        if p.exists():
            boot, wdt = (int(x) for x in p.read_text().split())
        boot += 1
        self._boot_file = p
        p.write_text(f"{boot} {wdt}\n")
        return boot, wdt

    def _save_boot(self):
        if self.flash_path is not None:
            self._boot_file.write_text(f"{self.boot} {self.wdt}\n")

    def _new_node(self, cause: int) -> Node:
        n = Node(flash=self.flash, fw=FW, real=self.real, boot=(self.boot, self.wdt, cause), now_ms=_now_ms())
        n.on_publish = self._out
        return n

    def _out(self, name: str, line: str, retain: bool):
        if self.drop is not None and self.drop("out", name, line):
            return
        if self._link is None:
            return
        if name == "stat" and self._stat_sent is None:
            self._stat_sent = line                 # start() returns when the broker echoes this line back
        self._link.publish(name, line, retain)

    def start(self) -> None:
        self._link = Link(self.settings, "emu-" + secrets.token_hex(4), will=("lwt", "offline"))
        self._link.start(subscribe=("in", "stat"))
        self._thread = threading.Thread(target=self._run, name="emu-node", daemon=True)
        self._thread.start()
        if not self._first_stat.wait(5.0):
            self.stop()
            raise LinkError("the emulator did not publish its stat")

    def inject(self, line: str) -> None:
        self._inject.put(line)

    def _inbound(self, timeout: float) -> str | None:
        try:
            return self._inject.get_nowait()
        except queue.Empty:
            pass
        if self._link.lost.is_set():
            time.sleep(timeout)
            return None
        m = self._link.get(timeout)
        if m is None:
            return None
        name, line = m
        if name == "stat":
            if self._stat_sent is not None and line == self._stat_sent:
                self._first_stat.set()             # the broker holds our stat now, not an older retained one
            return None
        if name != "in":
            return None
        if self.drop is not None and self.drop("in", name, line):
            return None
        return line

    def _run(self):
        node = self.node
        node.connect(_now_ms())
        node.connected_flag = True
        next_tick = time.monotonic() + TICK_S
        hang_until = None
        retry_at = 0.0
        while not self._stop.is_set():
            if self._link.lost.is_set():                       # the broker went away: as the module would, retry
                if node.connected_flag:
                    node.disconnect()
                    node.connected_flag = False
                    print("emulator: lost the broker connection; retrying", file=sys.stderr)
                if time.monotonic() >= retry_at:
                    retry_at = time.monotonic() + 1.0
                    if self._link.reconnect(1.0):
                        node.connect(_now_ms())
                        node.connected_flag = True
                        print("emulator: connected again", file=sys.stderr)
            if hang_until is not None:
                wait = TICK_S                                  # a hung MCU: wait, do not spin
            else:
                wait = max(0.0, min(TICK_S, next_tick - time.monotonic()))
            line = self._inbound(wait)
            if hang_until is not None:
                if time.monotonic() >= hang_until:          # the watchdog bites: reset on the same flash
                    self.boot += 1
                    self.wdt += 1
                    self._save_boot()
                    node = self.node = self._new_node(RESET_WDT)
                    node.connect(_now_ms())
                    node.connected_flag = not self._link.lost.is_set()
                    hang_until = None
                    next_tick = time.monotonic() + TICK_S
                continue                                    # a hung MCU drops what it receives
            if line is not None:
                node.line(line, _now_ms())
            if time.monotonic() >= next_tick:
                node.tick(_now_ms())
                next_tick += TICK_S
                if next_tick < time.monotonic():
                    next_tick = time.monotonic() + TICK_S
            if node.hung:
                hang_until = time.monotonic() + self.wdt_s

    def _halt_worker(self):
        self._stop.set()
        if self._thread is not None:
            self._thread.join(5.0)
            self._thread = None

    def stop(self) -> None:
        self._halt_worker()
        if self._link is not None:
            self._link.stop()
            self._link = None

    def abort(self) -> None:
        self._halt_worker()
        if self._link is not None:
            self._link.abort()
            self._link = None


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="CoolHerd board emulator (fw=emu-0.2). Settings from COOLHERD_MQTT_*.")
    ap.add_argument("--flash", help="flash file; stopping and starting on it is a power cycle")
    ap.add_argument("--real", type=parse_real, help="constant bench value T:H for REAL mode, e.g. 25.0:50.0")
    ap.add_argument("--wdt-s", type=float, default=35.0)
    a = ap.parse_args(argv)
    try:
        s = from_env()
    except LinkError as e:
        print(e, file=sys.stderr)
        return 2
    if a.flash:
        os.makedirs(os.path.dirname(os.path.abspath(a.flash)), exist_ok=True)
    e = Emulator(s, a.flash, a.real, a.wdt_s)
    e.start()
    print(f"emulator {FW} up on {s.host}:{s.port} as {s.user}, boot {e.boot}; Ctrl-C stops it")
    try:
        while True:
            time.sleep(1.0)
    except KeyboardInterrupt:
        pass
    finally:
        e.abort()          # like the board losing power: the broker publishes the last-will
    return 0


if __name__ == "__main__":
    sys.exit(main())
