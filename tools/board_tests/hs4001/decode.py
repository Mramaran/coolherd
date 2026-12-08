"""Decode the g_res block from a J-Link Commander log written by run.sh."""
import re
import sys

FIELDS = ["magic", "stage", "idle_levels"] + [f"found{o}_{w}" for o in (0, 1) for w in range(4)] + [
    "order", "addr", "n_ok", "n_crc_err", "n_nack", "n_timeout", "raw_lo", "raw_hi",
    "t_c100", "rh_100", "polls_last", "heartbeat"]
STAGES = {1: "started", 2: "scanned", 3: "NO DEVICE FOUND", 4: "measuring"}
ORDERS = {0: "SCL=P100 SDA=P101", 1: "SCL=P101 SDA=P100", 0xFF: "none"}


def dumps(log: str) -> list[list[int]]:
    """Return each `mem32 0x20000000` dump as a list of words."""
    out, cur = [], None
    for line in log.splitlines():
        if line.startswith("J-Link>mem32 0x20000000"):
            cur = []
            out.append(cur)
            continue
        m = re.match(r"^([0-9A-F]{8}) = ((?:[0-9A-F]{8} ?)+)$", line.strip())
        if cur is not None and m:
            cur.extend(int(w, 16) for w in m.group(2).split())
        elif cur is not None and line.startswith("J-Link>"):
            cur = None
    return [d for d in out if len(d) >= len(FIELDS)]


def s32(v: int) -> int:
    return v - (1 << 32) if v & 0x80000000 else v


def show(words: list[int]) -> dict:
    r = dict(zip(FIELDS, words))
    if r["magic"] != 0xC0011E01:
        print(f"  program did not start (magic={r['magic']:#010x})")
        return r
    print(f"  stage      : {STAGES.get(r['stage'], r['stage'])}")
    print(f"  idle lines : P100={'high' if r['idle_levels'] & 1 else 'LOW'}  "
          f"P101={'high' if r['idle_levels'] & 2 else 'LOW'}")
    for o in (0, 1):
        found = [a for a in range(0x08, 0x78) if r[f"found{o}_{a >> 5}"] >> (a & 31) & 1]
        print(f"  scan {ORDERS[o]:18}: {', '.join(f'{a:#04x}' for a in found) or 'nothing'}")
    print(f"  using      : {ORDERS.get(r['order'], r['order'])}, address {r['addr']:#04x}")
    print(f"  reads      : ok={r['n_ok']} crc_err={r['n_crc_err']} nack={r['n_nack']} "
          f"timeout={r['n_timeout']} polls_last={r['polls_last']} heartbeat={r['heartbeat']}")
    raw = r["raw_lo"].to_bytes(4, "little") + bytes([r["raw_hi"] & 0xFF])
    print(f"  last bytes : {raw.hex(' ')}  (computed crc {(r['raw_hi'] >> 8) & 0xFF:#04x})")
    if r["n_ok"]:
        print(f"  RESULT     : T = {s32(r['t_c100']) / 100:.2f} degC   RH = {s32(r['rh_100']) / 100:.2f} %")
    return r


def main() -> int:
    log = open(sys.argv[1], encoding="utf-8", errors="replace").read()
    iw = re.findall(r"^40083204 = ([0-9A-F]{4})", log, re.M)
    if len(iw) >= 2:
        state = "counting (IWDT running)" if iw[0] != iw[1] else "not counting"
        print(f"IWDT counter after reset: {iw[0]} -> {iw[1]}  {state}")
    ds = dumps(log)
    if not ds:
        print("no result dump found; see build/run.log")
        return 1
    rs = []
    for i, d in enumerate(ds):
        print(f"read {i + 1}:")
        rs.append(show(d))
    if len(rs) == 2 and rs[1].get("heartbeat", 0) <= rs[0].get("heartbeat", 0):
        print("WARNING: heartbeat did not advance between reads; the program stopped or faulted")
    return 0


if __name__ == "__main__":
    sys.exit(main())
