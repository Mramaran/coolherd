"""Parse the board's key=value lines (design 4.3)."""
import re
from dataclasses import dataclass

LINE_RE = re.compile(r"^[A-Za-z0-9=;:._-]+$")
EVENT_BITS = ("ZONE", "FOG_BLOCKED", "HEAT_SEVERE", "SENSOR_FAULT", "FAILSAFE_ON",
              "NIGHT_NO_RECOVERY", "YIELD_ADVISORY")            # bit i of the mask
NODE_EVENTS = ("BOOT", "WDT_RESET", "SIM_TIMEOUT", "SYNC_DONE")
CTL_CHAR = {0: "C", 1: "T", 2: "H", 3: "I"}
CTL_NAME = {0: "coolherd", 1: "timer", 2: "thermo", 3: "thi"}

_INT = re.compile(r"^-?[0-9]+$")
_HEX8 = re.compile(r"^[0-9A-Fa-f]{8}$")


def parse_kv(line: str) -> dict[str, str]:
    if not isinstance(line, str) or not LINE_RE.match(line):
        raise ValueError(f"bad character or empty line: {line!r}")
    out: dict[str, str] = {}
    for field in line.split(";"):
        if not field:
            raise ValueError(f"empty field in {line!r}")
        key, eq, value = field.partition("=")
        if not eq or not key:
            raise ValueError(f"field without key=value: {field!r}")
        if key in out:
            raise ValueError(f"repeated key {key!r}")
        out[key] = value
    return out


def events_to_codes(mask: int) -> list[str]:
    return [name for i, name in enumerate(EVENT_BITS) if mask >> i & 1]


@dataclass(frozen=True)
class Tel:
    n: int; t: int; src: str; ctl: str; t_c: int; rh_c: int; thi_d: int; tw_c: int; thp_d: int; fc_d: int
    zone: int; fan: int; fog: int; why: int; eps_c: int; mu_c: int; fault: int; gain_d: int; events: int


_TEL_INTS = (("n", "n"), ("t", "t"), ("t_c", "T"), ("rh_c", "H"), ("thi_d", "thi"), ("tw_c", "tw"),
             ("thp_d", "thp"), ("fc_d", "fc"), ("zone", "z"), ("fan", "fan"), ("fog", "fog"), ("why", "why"),
             ("eps_c", "eps"), ("mu_c", "mu"), ("fault", "flt"), ("gain_d", "g"), ("events", "ev"))


def _int(kv: dict[str, str], key: str) -> int:
    if key not in kv:
        raise ValueError(f"missing key {key!r}")
    if not _INT.match(kv[key]):
        raise ValueError(f"{key}={kv[key]!r} is not an integer")
    return int(kv[key])


def parse_tel(line: str) -> Tel:
    kv = parse_kv(line)
    for key in ("src", "ctl"):
        if key not in kv:
            raise ValueError(f"missing key {key!r}")
    vals = {attr: _int(kv, key) for attr, key in _TEL_INTS}
    return Tel(src=kv["src"], ctl=kv["ctl"], **vals)


def parse_log(line: str) -> tuple[int, int, list[int]]:
    kv = parse_kv(line)
    seq = _int(kv, "seq")
    if seq < 0:
        raise ValueError("negative sequence")
    hdr = kv.get("hdr")
    if hdr is None or not _HEX8.match(hdr):
        raise ValueError("hdr must be 8 hex digits")
    rec = kv.get("rec")
    if rec is None or len(rec) != 112 or not re.fullmatch(r"[0-9A-Fa-f]{112}", rec):
        raise ValueError("rec must be 112 hex digits")
    return seq, int(hdr, 16), [int(rec[i:i + 8], 16) for i in range(0, 112, 8)]
