"""Logger (design 4.8): stores log blocks by sequence, acknowledges them, proves none is missing, writes
labelled CSV. Labels come only from the board's fw prefix and the block's source bit."""
import argparse
import ctypes
import dataclasses
import os
import re
import secrets
import signal
import sys
import threading
import time
from dataclasses import dataclass
from typing import Callable

from host import coolherd_ffi as ch
from host.link.labels import label_for
from host.link.lines import parse_kv, parse_log
from host.link.mqtt import Link, LinkError, Settings, from_env

RECS = 14
SLOT_S = 900


@dataclass(frozen=True)
class Rec:
    seq: int
    slot: int
    t: int | None
    synced: int
    src: str
    thi_mean: float
    thi_max: float
    rh_mean: float
    fan_min: int
    fog_pulses: int
    fault: int


def _hdr_fields(hdr: int) -> tuple[int, int, int]:
    """(slot of the first record, synced, sim)"""
    return hdr & 0x03FFFFFF, (hdr >> 27) & 1, (hdr >> 26) & 1


class BlockStore:
    def __init__(self):
        self._blocks: dict[int, tuple[int, tuple[int, ...]]] = {}
        self._lo = 0

    def add(self, seq: int, hdr: int, words: list[int]) -> str:
        if hdr >> 28 != 0xC:
            raise ValueError(f"block {seq}: header {hdr:08X} has no format marker")
        if seq < 1 or len(words) != RECS:
            raise ValueError(f"block {seq}: bad sequence or {len(words)} record words")
        content = (hdr, tuple(words))
        held = self._blocks.get(seq)
        if held is None:
            self._blocks[seq] = content
            return "new"
        return "dup" if held == content else "conflict"

    def set_lo(self, lo: int) -> None:
        self._lo = max(0, int(lo))

    def _base(self) -> int:
        return max(self._lo, 1)

    def ack(self) -> int:
        s = self._base()
        while s in self._blocks:
            s += 1
        return s - 1

    def missing(self) -> list[int]:
        if not self._blocks:
            return []
        top = max(self._blocks)
        return [s for s in range(self._base(), top + 1) if s not in self._blocks]

    def lost(self) -> list[int]:
        return [s for s in range(1, self._lo) if s not in self._blocks]

    def records(self) -> list[Rec]:
        out: list[Rec] = []
        lr = ch.LogRec()
        for seq in sorted(self._blocks):
            hdr, words = self._blocks[seq]
            slot0, synced, sim = _hdr_fields(hdr)
            for i, w in enumerate(words):
                ch.lib.logrec_unpack(w, ctypes.byref(lr))
                if not lr.written:
                    continue
                slot = slot0 + i
                out.append(Rec(seq, slot, slot * SLOT_S if synced else None, synced, "S" if sim else "R",
                               lr.thi_mean, lr.thi_max, lr.rh_mean, lr.fan_min, lr.fog_pulses, lr.fault))
        return out

    def missing_slots(self, first: int, last: int, src: str = "R") -> list[int]:
        have = {r.slot for r in self.records() if r.synced and r.src == src}
        return [s for s in range(first, last + 1) if s not in have]

    def write(self, out_dir: str, fw: str) -> list[str]:
        recs = self.records()
        block_srcs = sorted({"S" if _hdr_fields(h)[2] else "R" for h, _ in self._blocks.values()}) or ["R"]
        if len(block_srcs) == 1:
            labels = {"blocks": label_for(fw, block_srcs[0])}
        else:                                   # both sources in one file: name both labels, each verbatim
            labels = {"blocks": f"S blocks: {label_for(fw, 'S')}; R blocks: {label_for(fw, 'R')}"}
        srcs = sorted({r.src for r in recs})
        for s in srcs:
            labels[s] = label_for(fw, s)              # raises before anything is written
        os.makedirs(out_dir, exist_ok=True)
        paths = []
        p = os.path.join(out_dir, "blocks.csv")
        lost = set(self.lost())
        with open(p, "w", newline="") as fh:
            fh.write(f"# {labels['blocks']}\n")
            fh.write("seq,hdr,rec\n")
            for seq in sorted(set(self._blocks) | lost):
                if seq in self._blocks:
                    hdr, words = self._blocks[seq]
                    fh.write(f"{seq},{hdr:08X},{''.join(f'{w:08X}' for w in words)}\n")
                else:
                    fh.write(f"{seq},OVERWRITTEN,\n")
        paths.append(p)
        names = [f.name for f in dataclasses.fields(Rec)]
        for s in srcs:
            p = os.path.join(out_dir, f"records_{s}.csv")
            with open(p, "w", newline="") as fh:
                fh.write(f"# {labels[s]}\n")
                fh.write(",".join(names) + "\n")
                for r in recs:
                    if r.src == s:
                        fh.write(",".join("" if getattr(r, k) is None else str(getattr(r, k)) for k in names) + "\n")
            paths.append(p)
        return paths


def read_blocks(path: str) -> BlockStore:
    s = BlockStore()
    lost: list[int] = []
    with open(path) as fh:
        for line in fh:
            line = line.rstrip("\r\n")
            if not line or line.startswith("#") or line == "seq,hdr,rec":
                continue
            seq, hdr, rec = line.split(",")
            if hdr == "OVERWRITTEN":
                lost.append(int(seq))
                continue
            if not re.fullmatch(r"[0-9A-F]{112}", rec):
                raise ValueError(f"{path}: block {seq} has a bad record field")
            s.add(int(seq), int(hdr, 16), [int(rec[i:i + 8], 16) for i in range(0, 112, 8)])
    if lost:
        s.set_lo(max(lost) + 1)
    return s


class Logger:
    def __init__(self, settings: Settings, out_dir: str, now: "Callable[[], float]" = time.time):
        self.settings = settings
        self.out_dir = out_dir
        self.now = now
        path = os.path.join(out_dir, "blocks.csv")
        self.store = read_blocks(path) if os.path.exists(path) else BlockStore()   # a restart keeps what it held
        self.fw: str | None = None
        self.sync_done = 0
        self.bad_lines = 0
        self.conflicts = 0
        self._link: Link | None = None
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None

    def start(self) -> None:
        self._link = Link(self.settings, "logger-" + secrets.token_hex(4))
        self._link.start(subscribe=("log", "stat", "evt"))
        self._thread = threading.Thread(target=self._run, name="logger", daemon=True)
        self._thread.start()

    def _run(self):
        retry_at = 0.0
        while not self._stop.is_set():
            if self._link.lost.is_set():
                if time.monotonic() >= retry_at:
                    retry_at = time.monotonic() + 1.0
                    print("logger: lost the broker connection; retrying", file=sys.stderr)
                    if self._link.reconnect(1.0):
                        print("logger: connected again", file=sys.stderr)
                time.sleep(0.1)
                continue
            m = self._link.get(0.1)
            if m is not None:
                self.handle(*m)

    def handle(self, name: str, line: str) -> None:
        if name == "log":
            try:
                seq, hdr, words = parse_log(line)
                result = self.store.add(seq, hdr, words)
            except ValueError:
                self.bad_lines += 1
                return
            if result == "conflict":
                self.conflicts += 1
                print(f"logger: block {seq} arrived again with different content; the first copy is kept",
                      file=sys.stderr)
            if result == "new" and self.fw is not None:
                try:
                    self.store.write(self.out_dir, self.fw)     # on disk before it is acknowledged
                except ValueError as e:
                    print(f"logger: files not written: {e}", file=sys.stderr)
            self._link.publish("in", f"A;{self.store.ack()}")
        elif name == "stat":
            try:
                kv = parse_kv(line)
            except ValueError:
                return
            if "fw" in kv:
                self.fw = kv["fw"]
            if kv.get("lo", "").isdigit():
                self.store.set_lo(int(kv["lo"]))
            if kv.get("src") == "R" and kv.get("ts") == "0":
                self._link.publish("in", f"C;time={int(self.now())}")
        elif name == "evt":
            try:
                if parse_kv(line).get("code") == "SYNC_DONE":
                    self.sync_done += 1
            except ValueError:
                pass

    def stop(self) -> None:
        self._stop.set()
        if self._thread is not None:
            self._thread.join(5.0)
            self._thread = None
        if self._link is not None:
            self._link.stop()
            self._link = None
        if self.fw is not None:
            self.store.write(self.out_dir, self.fw)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="CoolHerd log receiver. Settings from COOLHERD_MQTT_*.")
    ap.add_argument("--out", required=True, help="directory for blocks.csv and records_<src>.csv")
    ap.add_argument("--verify", action="store_true", help="check blocks.csv in --out and exit")
    ap.add_argument("--slots", nargs=2, type=int, metavar=("A", "B"), help="with --verify: slots that must all be present")
    ap.add_argument("--src", default="R", choices=("R", "S"), help="with --slots: source to check (default R)")
    a = ap.parse_args(argv)
    if a.verify:
        s = read_blocks(os.path.join(a.out, "blocks.csv"))
        missing, lost = s.missing(), s.lost()
        slots = s.missing_slots(a.slots[0], a.slots[1], a.src) if a.slots else []
        print(f"missing sequences: {missing or 'none'}")
        print(f"overwritten on the device before they were received: {lost or 'none'}")
        if a.slots:
            print(f"missing slots {a.slots[0]}..{a.slots[1]} ({a.src}): {slots or 'none'}")
        return 1 if missing or slots else 0
    try:
        settings = from_env()
    except LinkError as e:
        print(e, file=sys.stderr)
        return 2
    lg = Logger(settings, a.out)

    def _term(_sig, _frame):
        raise KeyboardInterrupt

    signal.signal(signal.SIGTERM, _term)
    lg.start()
    print(f"logger on {settings.host}:{settings.port} as {settings.user}, writing to {a.out} on exit; Ctrl-C stops it")
    try:
        while True:
            time.sleep(1.0)
    except KeyboardInterrupt:
        pass
    finally:
        lg.stop()
        print(f"held up to {lg.store.ack()}, missing {lg.store.missing() or 'none'}, "
              f"bad lines {lg.bad_lines}, conflicts {lg.conflicts}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
