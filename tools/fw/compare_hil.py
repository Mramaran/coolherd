#!/usr/bin/env python3
"""Compare a lock-step twin trace (host.link.twin --out, board in the loop) with the SIL run of the same arguments.

The SIL rows come from host.sil.run.run with the arguments the twin used, as host/tests/test_twin.py does
(config_default with the controller set, weather start, days, seed); the trace is read with host.sil.run.read_csv.
Prints the rows compared; the first row where zone, fan, fog or reason (why) differ; and for every other column
the number of differing rows and the largest difference. Exit 0 when the decision columns agree on every row and
both have the same number of rows, 1 otherwise, 2 on bad input. Edits nothing under host/.
"""
import argparse
import dataclasses
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from host import coolherd_ffi as ch  # noqa: E402
from host.sil import run as sil  # noqa: E402

DECISION = ("zone", "fan", "fog", "why")
COLUMNS = [f.name for f in dataclasses.fields(sil.Row)]


def sil_rows(weather: str, shed: str, ctl: str, days: float, seed: int, delta_d=None, no_learn=False):
    from host.twin.weather import load
    wx = load(weather)
    cfg = ch.config_default()
    cfg.ctl = sil._CTL[ctl]
    if delta_d is not None:
        cfg.delta_d = delta_d
    if no_learn:
        cfg.learn = 0
    return sil.run(wx, sil._SHED[shed], cfg, wx.start, days, seed)


def compare(trace: list, ref: list, out=None) -> int:
    """Print the comparison of trace rows against reference rows; return the exit code."""
    out = sys.stdout if out is None else out
    n = min(len(trace), len(ref))
    print(f"rows compared: {n} (trace {len(trace)}, SIL {len(ref)})", file=out)
    status = 0
    if len(trace) != len(ref):
        print("FAIL: the trace and the SIL run have different numbers of rows", file=out)
        status = 1
    first = None
    for i in range(n):
        a, b = trace[i], ref[i]
        diff = [k for k in DECISION if getattr(a, k) != getattr(b, k)]
        if diff:
            first = (i, diff)
            break
    if first is None:
        print("decisions (zone, fan, fog, why): equal on every compared row", file=out)
    else:
        i, diff = first
        a, b = trace[i], ref[i]
        print(f"FAIL: first decision difference at row {i} (n={a.n}, t={a.t}): "
              + ", ".join(f"{k} trace={getattr(a, k)} SIL={getattr(b, k)}" for k in diff), file=out)
        status = 1
    print("other columns: differing rows, largest difference", file=out)
    for k in COLUMNS:
        if k in DECISION:
            continue
        count, largest = 0, 0
        for i in range(n):
            x, y = getattr(trace[i], k), getattr(ref[i], k)
            if x != y:
                count += 1
                largest = max(largest, abs(x - y))
        print(f"  {k:<11} {count:6d}  {largest!r}", file=out)
    return status


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--trace", required=True, help="CSV written by host.link.twin --out")
    ap.add_argument("--weather", required=True)
    ap.add_argument("--shed", choices=sorted(sil._SHED), required=True)
    ap.add_argument("--ctl", choices=sorted(sil._CTL), required=True)
    ap.add_argument("--days", type=float, required=True)
    ap.add_argument("--seed", type=int, required=True)
    ap.add_argument("--delta-d", type=int, help="only if the twin was run with --delta-d")
    ap.add_argument("--no-learn", action="store_true", help="only if the twin was run with --no-learn")
    a = ap.parse_args(argv)
    try:
        with open(a.trace) as fh:
            head = fh.readline().rstrip("\r\n")
        trace = sil.read_csv(a.trace)
    except (OSError, ValueError) as e:
        print(f"{a.trace}: {e}", file=sys.stderr)
        return 2
    print(f"trace: {a.trace}", flush=True)
    print(f"label: {head}")
    try:
        ref = sil_rows(a.weather, a.shed, a.ctl, a.days, a.seed, a.delta_d, a.no_learn)
    except Exception as e:  # any failure of the weather file or the SIL run is bad input, not a comparison result
        print(f"SIL run failed ({a.weather}): {type(e).__name__}: {e}".splitlines()[0], file=sys.stderr)
        return 2
    return compare(trace, ref)


if __name__ == "__main__":
    raise SystemExit(main())
