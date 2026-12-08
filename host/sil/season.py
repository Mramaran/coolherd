"""Ten-city 2022 hot-season weather set (pre-registered). Fetch subcommand only; simulation comes later."""
import os
import sys
from dataclasses import dataclass

from host.sil.compare import week_start
from host.twin.weather import (WeatherError, check_season_coverage, fetch, geocode,
                               grid_cell, load)

SEASON_START = "2022-03-01"
SEASON_DAYS = 122
FETCH_END = "2022-07-01"
SEASON_CONTROLLERS = ("timer", "thermostat", "thi_only", "coolherd")
HEAT_TOLERANCE = 0.02


@dataclass(frozen=True)
class City:
    key: str
    town: str
    state: str
    lat: float | None   # None = geocode
    lon: float | None


SEASON_CITIES = (
    City("bikaner", "Bikaner", "Rajasthan", None, None),
    City("ludhiana", "Ludhiana", "Punjab", None, None),
    City("karnal", "Karnal", "Haryana", None, None),
    City("anand", "Anand", "Gujarat", None, None),
    City("mathura", "Mathura", "Uttar Pradesh", None, None),
    City("bhopal", "Bhopal", "Madhya Pradesh", None, None),
    City("nagpur", "Nagpur", "Maharashtra", None, None),
    City("guntur", "Guntur", "Andhra Pradesh", None, None),
    City("raichur", "Raichur", "Karnataka", 16.2012, 77.3245),
    City("chennai", "Chennai", "Tamil Nadu", 13.08, 80.27),
)


def season_path(city: City) -> str:
    return f"data/weather/{city.key}_2022-03-01_season.csv"


def _fixed(city: City) -> bool:
    return city.lat is not None


def readme_rows(cities, geocoded: dict[str, tuple[float, float]] | None = None) -> list[str]:
    rows = []
    for c in cities:
        path = season_path(c)
        glat, glon = grid_cell(path)
        if _fixed(c):
            requested, origin = f"{c.lat} N, {c.lon} E", "existing"
        else:
            got = (geocoded or {}).get(c.key)
            requested = f"{got[0]} N, {got[1]} E" if got else "geocoded (not recorded)"
            origin = "geocoded (Open-Meteo)"
        rows.append(f"| {os.path.basename(path)} | {c.town} | {c.state} | {requested} | {origin} "
                    f"| {glat} N, {glon} E | {SEASON_START} to {FETCH_END} |")
    return rows


def fetch_all() -> None:
    geocoded: dict[str, tuple[float, float]] = {}
    for c in SEASON_CITIES:
        path = season_path(c)
        if os.path.exists(path):
            continue
        lat, lon = (c.lat, c.lon) if _fixed(c) else geocode(c.town, c.state)
        if not _fixed(c):
            geocoded[c.key] = (lat, lon)
        print(f"{c.key}: {lat}, {lon}", flush=True)
        fetch(lat, lon, SEASON_START, FETCH_END, path)
        w = load(path)
        check_season_coverage(w, week_start(w, SEASON_START), SEASON_DAYS, path)
    print("\n".join(readme_rows(SEASON_CITIES, geocoded)))


def main(argv: list[str]) -> int:
    if argv != ["fetch"]:
        print("usage: python -m host.sil.season fetch", file=sys.stderr)
        return 2
    try:
        fetch_all()
    except WeatherError as e:
        print(f"error: {e}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
