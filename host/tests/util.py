MIDNIGHT = 1651343400  # 2022-05-01 00:00 IST


def at(h, m=0, s=0):
    return MIDNIGHT + h * 3600 + m * 60 + s


def feed(ctl, t0, samples):
    outs = []
    for k, smp in enumerate(samples):
        t_c, rh_c = smp[0], smp[1]
        valid = smp[2] if len(smp) > 2 else True
        outs.append(ctl.step(k, t0 + 10 * k, t_c, rh_c, valid))
    return outs


def hold(ctl, t0, t_c, rh_c, count):
    return feed(ctl, t0, [(t_c, rh_c)] * count)


# Plan 2 helpers for node tests.
import ctypes as _ctypes

from host import coolherd_ffi as _ch
from host.link.lines import parse_kv as kv


def lines(node, topic):
    return [line for name, line, _retain in node.pub if name == topic]


def last(node, topic):
    return lines(node, topic)[-1]


def codes(node):
    return [kv(line)["code"] for line in lines(node, "evt")]


def S(k, t_c=4000, rh_c=2000, t0=at(13)):
    return f"S;{k};{t0 + 10 * k};{t_c};{rh_c}"


def tel_line(ctl, n, t, t_c, rh_c, src=b"S", ctl_ch=b"C", valid=True):
    o = ctl.step(n, t, t_c, rh_c, valid)
    s = _ch.Sample(n, t, t_c, rh_c, 1 if valid else 0)
    buf = _ctypes.create_string_buffer(_ch.OUT_MAX)
    if _ch.lib.proto_format_tel(buf, _ch.OUT_MAX, _ctypes.byref(s), _ctypes.byref(o), src, ctl_ch) < 0:
        raise ValueError("telemetry line did not format")
    return buf.value.decode()
