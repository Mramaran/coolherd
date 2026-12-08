import ctypes
from host import coolherd_ffi as ch

def test_struct_sizes_match_c():
    sizes = (ctypes.c_uint16 * 3)()
    ch.lib.ctl_abi_sizes(sizes)
    assert list(sizes) == [ctypes.sizeof(ch.Sample), ctypes.sizeof(ch.Config), ctypes.sizeof(ch.Out)]

def test_state_fits_declared_storage():
    assert ch.lib.ctl_state_size() == 512

def test_defaults():
    c = ch.config_default()
    assert (c.ctl, c.learn, c.use_forecast) == (0, 1, 1)
    assert list(c.thr_d) == [720, 780, 840]
    # delta_d 20 -> 10: plan-given expectation changed on the user's explicit post-hoc decision, 2026-12-08
    assert (c.hyst_d, c.delta_d, c.delta_max_d) == (10, 10, 10)
    assert (c.eps0_c, c.mu0_c, c.severe_thih_d, c.tz_offset_s) == (50, 100, 1000, 19800)

def test_msg_size_matches_c():
    assert ch.lib.proto_abi_size() == ctypes.sizeof(ch.Msg)

def test_stat_size_matches_c():
    assert ch.lib.proto_stat_size() == ctypes.sizeof(ch.Stat)
