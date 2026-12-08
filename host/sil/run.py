"""Lock-step SIL runner: the C controller against the independent Python shed twin.

This package and host/twin/calibrate.py (which drives the controller for its step-3 CoolHerd runs)
import both the controller binding and the shed model; the plant modules host/twin/plant.py,
psychro.py, weather.py and sheds.py never import the binding.
Label on every trace: "SIL: same C source on PC, shed simulated".
"""
import argparse
import dataclasses
import os
from dataclasses import dataclass
from typing import Callable, Iterator

from host import coolherd_ffi as ch
from host.twin.plant import Sensor, Shed, ShedParams, thi_adj
from host.twin.sheds import CAL_SHED, DEMO_SHED

LABEL = "SIL: same C source on PC, shed simulated"
SAMPLE_S = 10
SAMPLES_PER_DAY = 8640


@dataclass(frozen=True)
class Row:
    n: int
    t: int
    t_out: float
    rh_out: float
    wind: float
    t_in: float
    rh_in: float
    t_c: int
    rh_c: int
    thi_d: int
    thp_d: int
    fc_d: int
    gain_d: int
    eps_c: int
    mu_c: int
    zone: int
    fan: int
    fog: int
    why: int
    events: int
    sprayed_kg: float
    evap_kg: float
    waste_kg: float
    thi_adj: float


def iter_run(weather, shed: ShedParams, cfg, start: int, days: float, seed: int,
             schedule: Callable[[int], tuple[bool, bool]] | None = None,
             stepper: Callable | None = None) -> Iterator[Row]:
    """Yield rows one at a time. Validation happens on the first next(), before any row.

    stepper(n, t, t_c, rh_c) replaces the in-process controller (Plan 2: the MQTT round trip); it returns
    any object with thi_d, thp_d, fc_d, gain_d, eps_c, mu_c, zone, fan, fog, why and events."""
    count = round(days * SAMPLES_PER_DAY)
    if start < weather.start:
        raise ValueError(f"start {start} is before the weather file begins at {weather.start}")
    if count > 0 and start + SAMPLE_S * (count - 1) > weather.end:
        raise ValueError(
            f"run needs weather up to {start + SAMPLE_S * (count - 1)} "
            f"({count} samples from {start}) but the weather file ends at {weather.end}")
    wx0 = weather.at(start)
    plant = Shed(shed, wx0.t_out, wx0.rh_out)
    sensor = Sensor(seed)
    if stepper is None:
        stepper = ch.Controller(cfg).step
    for n in range(count):
        t = start + SAMPLE_S * n
        wx = weather.at(t)
        t_c, rh_c = sensor.read(plant.t_in, plant.rh_in)
        out = stepper(n, t, t_c, rh_c)
        fan, fog = schedule(t) if schedule else (bool(out.fan), bool(out.fog))
        so = plant.step(wx, bool(fan), bool(fog))
        yield Row(
            n=n, t=t, t_out=wx.t_out, rh_out=wx.rh_out, wind=wx.wind,
            t_in=plant.t_in, rh_in=plant.rh_in, t_c=int(t_c), rh_c=int(rh_c),
            thi_d=out.thi_d, thp_d=out.thp_d, fc_d=out.fc_d, gain_d=out.gain_d,
            eps_c=out.eps_c, mu_c=out.mu_c, zone=out.zone,
            fan=out.fan, fog=out.fog, why=out.why, events=out.events,
            sprayed_kg=so.sprayed_kg, evap_kg=so.evap_kg, waste_kg=so.waste_kg,
            thi_adj=thi_adj(plant.t_in, plant.rh_in, wx.wind, bool(fan), shed.wind_factor))


def run(weather, shed: ShedParams, cfg, start: int, days: float, seed: int,
        schedule: Callable[[int], tuple[bool, bool]] | None = None,
        stepper: Callable | None = None) -> list[Row]:
    return list(iter_run(weather, shed, cfg, start, days, seed, schedule, stepper))


_FIELDS = dataclasses.fields(Row)
_NAMES = [f.name for f in _FIELDS]


def _kind(f) -> type:
    t = f.type
    if isinstance(t, str):
        t = {"int": int, "float": float}[t]
    if t not in (int, float):
        raise TypeError(f"Row.{f.name}: unsupported type {f.type!r}")
    return t


def write_csv(rows: list[Row], path: str, label: str = LABEL) -> None:
    with open(path, "w", newline="") as fh:
        fh.write(f"# {label}\n")
        fh.write(",".join(_NAMES) + "\n")
        for r in rows:
            fh.write(",".join(repr(getattr(r, k)) for k in _NAMES) + "\n")


def read_csv(path: str) -> list[Row]:
    kinds = [(f.name, _kind(f)) for f in _FIELDS]
    rows: list[Row] = []
    header = None
    with open(path) as fh:
        for line in fh:
            line = line.rstrip("\r\n")
            if not line or line.startswith("#"):
                continue
            cells = line.split(",")
            if header is None:
                if cells != _NAMES:
                    raise ValueError(f"{path}: unexpected header {cells}")
                header = cells
                continue
            if len(cells) != len(kinds):
                raise ValueError(f"{path}: row has {len(cells)} fields, expected {len(kinds)}")
            rows.append(Row(**{k: kind(c) for (k, kind), c in zip(kinds, cells)}))
    return rows


_CTL = {"coolherd": ch.CTL_COOLHERD, "timer": ch.CTL_TIMER,
        "thermo": ch.CTL_THERMO, "thi": ch.CTL_THI}
_SHED = {"cal": CAL_SHED, "demo": DEMO_SHED}


def main(argv=None) -> int:
    from host.twin.weather import load
    ap = argparse.ArgumentParser(description=LABEL)
    ap.add_argument("--weather", required=True)
    ap.add_argument("--shed", choices=sorted(_SHED), required=True)
    ap.add_argument("--ctl", choices=sorted(_CTL), required=True)
    ap.add_argument("--days", type=float, required=True)
    ap.add_argument("--seed", type=int, required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--delta-d", type=int)
    ap.add_argument("--no-forecast", action="store_true")
    ap.add_argument("--no-learn", action="store_true")
    a = ap.parse_args(argv)
    wx = load(a.weather)
    cfg = ch.config_default()
    cfg.ctl = _CTL[a.ctl]
    if a.delta_d is not None:
        cfg.delta_d = a.delta_d
    if a.no_forecast:
        cfg.use_forecast = 0
    if a.no_learn:
        cfg.learn = 0
    rows = run(wx, _SHED[a.shed], cfg, wx.start, a.days, a.seed)
    d = os.path.dirname(a.out)
    if d:
        os.makedirs(d, exist_ok=True)
    write_csv(rows, a.out)
    print(f"{len(rows)} rows -> {a.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
