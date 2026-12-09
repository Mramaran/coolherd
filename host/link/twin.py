"""Lock-step twin over MQTT (design 4.7). The shed, sensor, weather and rows are host/sil/run.py's own code;
only the controller step becomes a round trip to the board or the emulator."""
import argparse
import math
import os
import re
import secrets
import statistics
import sys
import time
from collections import deque
from dataclasses import dataclass

from host import coolherd_ffi as ch
from host.link.labels import label_for
from host.link.lines import CTL_NAME, parse_kv, parse_tel
from host.link.mqtt import Link, LinkError, Settings, from_env
from host.sil import metrics
from host.sil import run as sil
from host.sil.run import Row

_FIXED = ("use_forecast", "hyst_d", "delta_max_d", "eps0_c", "mu0_c", "severe_thih_d", "tz_offset_s")


@dataclass
class Result:
    rows: list[Row]
    label: str
    fw: str
    complete: bool
    resends: int
    rtt_ms: list[float]
    ctx_failures: int = 0


def setup_line(cfg, persist: bool = False) -> str:
    d = ch.config_default()
    for f in _FIXED:
        if getattr(cfg, f) != getattr(d, f):
            raise ValueError(f"{f}={getattr(cfg, f)} cannot be set over MQTT (default {getattr(d, f)})")
    thr = list(cfg.thr_d)
    if any(x % 10 for x in thr):
        raise ValueError(f"thresholds {thr} are not whole THI points")
    if cfg.ctl not in CTL_NAME:
        raise ValueError(f"unknown controller {cfg.ctl}")
    return (f"C;src=sim;ctl={CTL_NAME[cfg.ctl]};thr={thr[0] // 10}:{thr[1] // 10}:{thr[2] // 10};"
            f"delta={cfg.delta_d};learn={1 if cfg.learn else 0};persist={1 if persist else 0};reset=1")


_CITY_RE = re.compile(r"[a-z]+")


def city_key(path: str) -> str:
    base = os.path.basename(path)
    if "_" not in base:
        return "unknown"
    key = base.split("_", 1)[0]
    return key if _CITY_RE.fullmatch(key) else "unknown"


def ctx_line(city: str, row: Row, speed: float, dm_d: int, sprayed_l: float, wasted_l: float) -> str:
    if not _CITY_RE.fullmatch(city):
        raise ValueError(f"bad city {city!r}")
    for name, v in (("sprayed_l", sprayed_l), ("wasted_l", wasted_l)):
        if not math.isfinite(v) or v < 0:
            raise ValueError(f"{name}={v} must be finite and non-negative")
    return (f"city={city};t={row.t};n={row.n};x={max(0, round(speed))};dm={dm_d};"
            f"wl={round(sprayed_l * 10)};ww={round(wasted_l * 10)}")


def measured_speed(stamps: list[float]) -> int | None:
    """Real speed-up over the last steps, from the monotonic times they completed at (oldest first); None until known."""
    if len(stamps) < 10:
        return None
    span = stamps[-1] - stamps[0]
    if span <= 0:
        return None
    return math.floor(10.0 * (len(stamps) - 1) / span + 1e-9)   # 1e-9: 0.1 s steps must give 100, not 99.999…


def _expected_stat(cfg, persist: bool) -> dict[str, str]:
    thr = list(cfg.thr_d)
    return {"src": "S", "ctl": "CTHI"[cfg.ctl], "thr": f"{thr[0] // 10}:{thr[1] // 10}:{thr[2] // 10}",
            "delta": str(cfg.delta_d), "learn": "1" if cfg.learn else "0", "persist": "1" if persist else "0"}


def _stat(line: str) -> dict[str, str] | None:
    try:
        kv = parse_kv(line)
    except ValueError:
        return None
    return kv if "fw" in kv and "src" in kv and "rej" in kv else None


class _Board:
    """The board seen through the broker: setup, then one round trip per sample."""

    def __init__(self, link: Link, speed: float, resend_s: float, max_resend: int):
        self.link, self.speed, self.resend_s, self.max_resend = link, speed, resend_s, max_resend
        self.resends = 0
        self.rtt_ms: list[float] = []
        self._last_pub: float | None = None

    def _check_link(self):
        if self.link.lost.is_set():
            raise LinkError("lost the connection to the broker")

    def setup(self, line: str, want: dict[str, str], timeout: float) -> str:
        end = time.monotonic() + timeout
        first = None
        while first is None:
            m = self.link.get(max(0.0, end - time.monotonic()))
            self._check_link()
            if m is None:
                raise LinkError("no stat from the board")
            if m[0] == "stat":
                first = _stat(m[1])
        rej0 = int(first["rej"])
        self.link.publish("in", line)
        end = time.monotonic() + timeout
        seen = 0
        while True:
            m = self.link.get(max(0.0, end - time.monotonic()))
            self._check_link()
            if m is None:
                if seen == 0:
                    raise LinkError("no stat from the board in answer to the setup line")
                raise LinkError(f"the board's stat does not show the setup {want}")
            if m[0] != "stat":
                continue
            st = _stat(m[1])
            if st is None:
                continue
            seen += 1
            if int(st["rej"]) > rej0:
                raise LinkError("the board rejected the setup line")
            if all(st.get(k) == v for k, v in want.items()):
                return st["fw"]

    def step(self, n: int, t: int, t_c: int, rh_c: int):
        if self.speed > 0 and self._last_pub is not None:
            wait = self._last_pub + 10.0 / self.speed - time.monotonic()
            if wait > 0:
                time.sleep(wait)
        line = f"S;{n};{t};{t_c};{rh_c}"
        t0 = self._last_pub = time.monotonic()
        self.link.publish("in", line)
        sent_at, resends = t0, 0
        while True:
            m = self.link.get(max(0.0, sent_at + self.resend_s - time.monotonic()))
            self._check_link()
            if m is None:
                if resends >= self.max_resend:
                    raise LinkError(f"no telemetry for sample {n} after {resends} resends")
                resends += 1
                self.resends += 1
                self.link.publish("in", line)
                sent_at = time.monotonic()
                continue
            name, text = m
            if name == "stat":
                st = _stat(text)
                if st is not None and st["src"] != "S":
                    raise LinkError("the board left SIM (SIM_TIMEOUT or a src command)")
                continue
            if name != "tel":
                continue
            try:
                tel = parse_tel(text)
            except ValueError:
                continue
            if tel.src != "S":
                raise LinkError("the board left SIM (SIM_TIMEOUT or a src command)")
            if tel.n == n and tel.t == t:
                self.rtt_ms.append((time.monotonic() - t0) * 1000.0)
                return tel


def run(settings: Settings, weather, shed, cfg, start: int, days: float, seed: int, speed: float = 0.0,
        persist: bool = False, resend_s: float = 2.0, max_resend: int = 5, stat_timeout_s: float = 5.0,
        out: str | None = None, city: str | None = None) -> Result:
    line = setup_line(cfg, persist)
    count = round(days * sil.SAMPLES_PER_DAY)
    if out is not None:                       # an old trace at this path never survives a run that fails early
        _write([], out, f"INCOMPLETE after 0 of {count} samples; the run did not start")
    link = Link(settings, "twin-" + secrets.token_hex(4))
    link.start(subscribe=("tel", "stat"))
    rows: list[Row] = []
    sprayed = wasted = 0.0
    ctx_failures = 0
    done_at: deque[float] = deque(maxlen=30)
    try:
        board = _Board(link, speed, resend_s, max_resend)
        fw = board.setup(line, _expected_stat(cfg, persist), stat_timeout_s)
        label = label_for(fw, "S")
        try:
            for r in sil.iter_run(weather, shed, cfg, start, days, seed, stepper=board.step):
                rows.append(r)
                done_at.append(time.monotonic())
                if city is not None:
                    sprayed += r.fog * metrics._SAMPLE_H * metrics.RATINGS["fog_l_per_h"]
                    wasted += r.waste_kg
                    x = measured_speed(list(done_at))     # the board's round trip caps the speed actually reached
                    if x is None:
                        x = max(0, round(speed))
                    try:                      # a bad value or a publish error must never stop the run
                        link.publish("ctx", ctx_line(city, r, x, cfg.delta_max_d, sprayed, wasted))
                    except Exception:
                        ctx_failures += 1
        except BaseException:                 # LinkError, ValueError, Ctrl-C: the trace says it is incomplete
            if out is not None and rows:
                _write(rows, out, f"INCOMPLETE after {len(rows)} of {count} samples; {label}")
            raise
    finally:
        link.stop()
    if out is not None:
        _write(rows, out, label)
    return Result(rows, label, fw, True, board.resends, board.rtt_ms, ctx_failures)


def _write(rows, path: str, label: str) -> None:
    d = os.path.dirname(path)
    if d:
        os.makedirs(d, exist_ok=True)
    sil.write_csv(rows, path, label=label)


def _pct(xs: list[float], q: float) -> float:
    s = sorted(xs)
    return s[min(len(s) - 1, max(0, round(q * (len(s) - 1))))]


def main(argv=None) -> int:
    from host.twin.weather import load
    ap = argparse.ArgumentParser(description="Lock-step twin over MQTT. Settings from COOLHERD_MQTT_*.")
    ap.add_argument("--weather", required=True)
    ap.add_argument("--shed", choices=sorted(sil._SHED), required=True)
    ap.add_argument("--ctl", choices=sorted(sil._CTL), required=True)
    ap.add_argument("--days", type=float, required=True)
    ap.add_argument("--seed", type=int, required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--speed", type=float, default=0.0)
    ap.add_argument("--delta-d", type=int)
    ap.add_argument("--no-learn", action="store_true")
    ap.add_argument("--persist", action="store_true")
    a = ap.parse_args(argv)
    try:
        settings = from_env()
    except LinkError as e:
        print(e, file=sys.stderr)
        return 2
    wx = load(a.weather)
    cfg = ch.config_default()
    cfg.ctl = sil._CTL[a.ctl]
    if a.delta_d is not None:
        cfg.delta_d = a.delta_d
    if a.no_learn:
        cfg.learn = 0
    try:
        res = run(settings, wx, sil._SHED[a.shed], cfg, wx.start, a.days, a.seed, speed=a.speed,
                  persist=a.persist, out=a.out, city=city_key(a.weather))
    except (LinkError, ValueError) as e:
        print(f"error: {e}", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        print("stopped; the trace says INCOMPLETE", file=sys.stderr)
        return 130
    if res.ctx_failures:
        print(f"ctx publish failures {res.ctx_failures}")
    r = res.rtt_ms
    print(f"{len(res.rows)} rows -> {a.out}  [{res.label}]")
    print(f"resends {res.resends}; round trip median {statistics.median(r):.2f} ms, "
          f"95th percentile {_pct(r, 0.95):.2f} ms, maximum {max(r):.2f} ms (PC to broker to {res.fw})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
