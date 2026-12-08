"""Print live HS4001 readings from the RAM test program, without halting or resetting it.

Usage: python3 -I watch.py [seconds]   (start ./run.sh first if the board was replugged)
"""
import subprocess
import sys
import tempfile
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from decode import FIELDS, dumps, s32  # noqa: E402

JLINK = ["JLinkExe", "-NoGui", "1", "-device", "R7FA6E2BB", "-if", "SWD",
         "-speed", "4000", "-autoconnect", "1", "-CommandFile"]


def read_block(cmdfile: str) -> dict | None:
    out = subprocess.run(JLINK + [cmdfile], capture_output=True, text=True, timeout=30).stdout
    ds = dumps(out)
    return dict(zip(FIELDS, ds[0])) if ds else None


def main() -> int:
    seconds = float(sys.argv[1]) if len(sys.argv) > 1 else 60.0
    with tempfile.NamedTemporaryFile("w", suffix=".jlink", delete=False) as f:
        f.write("connect\nmem32 0x20000000 23\nexit\n")
        cmdfile = f.name
    t0 = time.monotonic()
    last_ok = None
    print("time_s   T_degC   RH_pct   reads_ok  note", flush=True)
    while time.monotonic() - t0 < seconds:
        r = read_block(cmdfile)
        el = time.monotonic() - t0
        if r is None or r["magic"] != 0xC0011E01:
            print(f"{el:6.1f}   test program not running; run ./run.sh first", flush=True)
            return 1
        if r["stage"] != 4:
            print(f"{el:6.1f}   stage={r['stage']} (not measuring)", flush=True)
        elif r["n_ok"] != last_ok:
            note = "" if last_ok is not None else "first"
            print(f"{el:6.1f}   {s32(r['t_c100']) / 100:6.2f}   {s32(r['rh_100']) / 100:6.2f}   "
                  f"{r['n_ok']:8d}  {note} nack={r['n_nack']} crc_err={r['n_crc_err']}", flush=True)
            last_ok = r["n_ok"]
        time.sleep(1.0)
    return 0


if __name__ == "__main__":
    sys.exit(main())
