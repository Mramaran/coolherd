"""Open-Meteo hourly reanalysis weather: fetch, strict load, linear interpolation.

Outdoor air from gridded reanalysis, not station data and not shed air.
"""
import calendar
import json
import time as _time
import math
import urllib.parse
import urllib.request
from dataclasses import dataclass

from host.twin import psychro

URL = "https://archive-api.open-meteo.com/v1/archive"
GEO_URL = "https://geocoding-api.open-meteo.com/v1/search"
USER_AGENT = "coolherd-sil/1.0"


class WeatherError(Exception):
    pass


@dataclass(frozen=True)
class Wx:
    t_out: float   # degC
    rh_out: float  # %
    g: float       # W/m2 shortwave
    wind: float    # m/s at 10 m


def fetch(lat: float, lon: float, start: str, end: str, path: str) -> None:
    query = urllib.parse.urlencode({
        "latitude": lat,
        "longitude": lon,
        "start_date": start,
        "end_date": end,
        "hourly": "temperature_2m,relative_humidity_2m,shortwave_radiation,wind_speed_10m",
        "wind_speed_unit": "ms",
        "timezone": "Asia/Kolkata",
        "format": "csv",
    })
    req = urllib.request.Request(URL + "?" + query, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(req, timeout=60) as resp:
        if resp.status != 200:
            raise WeatherError(f"HTTP {resp.status} from {URL}")
        body = resp.read()
    with open(path, "wb") as f:
        f.write(body)


def pick_place(results: list[dict], state: str) -> tuple[float, float]:
    for r in results:
        if r.get("country_code") == "IN" and r.get("admin1") == state:
            return (r["latitude"], r["longitude"])
    cands = [str(r.get("admin1")) for r in results]
    raise WeatherError(f"no Indian place in state {state!r}; candidates' admin1: {cands}")


def geocode(name: str, state: str) -> tuple[float, float]:
    query = urllib.parse.urlencode({"name": name, "count": 10, "language": "en", "format": "json"})
    req = urllib.request.Request(GEO_URL + "?" + query, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(req, timeout=60) as resp:
        if resp.status != 200:
            raise WeatherError(f"HTTP {resp.status} from {GEO_URL}")
        body = json.loads(resp.read())
    if "results" not in body:
        raise WeatherError(f"geocoding found no results for {name!r}")
    return pick_place(body["results"], state)


def grid_cell(path: str) -> tuple[float, float]:
    try:
        with open(path, encoding="utf-8") as f:
            lines = f.read().splitlines()
        lat, lon = lines[1].split(",")[:2]
        return (float(lat), float(lon))
    except (OSError, IndexError, ValueError) as e:
        raise WeatherError(f"{path}: cannot read grid cell from line 2: {e}") from None


_COLUMNS = ("temperature_2m", "relative_humidity_2m", "shortwave_radiation", "wind_speed_10m")


def _number(cell: str, where: str) -> float:
    s = cell.strip()
    if not s:
        raise WeatherError(f"{where}: empty cell")
    try:
        v = float(s)
    except ValueError:
        raise WeatherError(f"{where}: not a number: {cell!r}") from None
    if not math.isfinite(v):
        raise WeatherError(f"{where}: not a finite number: {cell!r}")
    return v


def _epoch(text: str, tz_offset_s: int, where: str) -> int:
    try:
        tm = _time.strptime(text.strip(), "%Y-%m-%dT%H:%M")
    except ValueError:
        raise WeatherError(f"{where}: bad time {text!r}, expected YYYY-MM-DDTHH:MM") from None
    return calendar.timegm(tm) - tz_offset_s


class Weather:
    def __init__(self, epochs, t, w, g, wind):
        self._epochs, self._t, self._w, self._g, self._wind = epochs, t, w, g, wind
        self.start = epochs[0]
        self.end = epochs[-1]

    def at(self, epoch: int) -> Wx:
        if not (self.start <= epoch <= self.end):
            raise WeatherError(f"time {epoch} outside weather range {self.start}..{self.end}")
        i = min((epoch - self.start) // 3600, len(self._epochs) - 2)
        f = (epoch - self._epochs[i]) / 3600.0

        def lerp(a):
            return a[i] + (a[i + 1] - a[i]) * f

        t = lerp(self._t)
        return Wx(t_out=t, rh_out=psychro.rh_from(t, lerp(self._w)),
                  g=lerp(self._g), wind=lerp(self._wind))


def load(path: str, tz_offset_s: int = 19800) -> Weather:
    try:
        with open(path, encoding="utf-8") as f:
            lines = f.read().splitlines()
    except OSError as e:
        raise WeatherError(f"cannot read {path}: {e}") from None
    head = next((k for k, l in enumerate(lines) if l.startswith("time,")), None)
    if head is None:
        raise WeatherError(f"{path}: no header line starting with 'time,'")
    names = [c.strip() for c in lines[head].split(",")]
    col = {}
    for key in _COLUMNS:
        idx = [k for k, n in enumerate(names) if n.startswith(key)]
        if len(idx) != 1:
            raise WeatherError(f"{path}: expected exactly one column starting with {key!r}, found {len(idx)}")
        col[key] = idx[0]
    if "(m/s)" not in names[col["wind_speed_10m"]]:
        raise WeatherError(f"{path}: wind column is {names[col['wind_speed_10m']]!r}, expected unit (m/s)")

    epochs, t, w, g, wind = [], [], [], [], []
    for n, line in enumerate(lines[head + 1:], start=head + 2):
        if not line.strip():
            continue
        where = f"{path}:{n}"
        cells = line.split(",")
        if len(cells) != len(names):
            raise WeatherError(f"{where}: {len(cells)} cells, expected {len(names)}")
        e = _epoch(cells[0], tz_offset_s, where)
        if epochs and e - epochs[-1] != 3600:
            raise WeatherError(f"{where}: rows are {e - epochs[-1]} s apart, expected 3600")
        tv = _number(cells[col["temperature_2m"]], where)
        rh = _number(cells[col["relative_humidity_2m"]], where)
        epochs.append(e)
        t.append(tv)
        w.append(psychro.w_from(tv, rh))
        g.append(_number(cells[col["shortwave_radiation"]], where))
        wind.append(_number(cells[col["wind_speed_10m"]], where))
    if len(epochs) < 2:
        raise WeatherError(f"{path}: need at least 2 rows, found {len(epochs)}")
    return Weather(epochs, t, w, g, wind)


def check_season_coverage(weather: Weather, start: int, days: int, path: str) -> None:
    need_end = start + days * 86400 - 10
    if weather.start > start or weather.end < need_end:
        raise WeatherError(f"{path}: covers {weather.start}..{weather.end}, season needs {start}..{need_end}")
