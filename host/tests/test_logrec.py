import ctypes
from host import coolherd_ffi as ch
from host.tests.util import at, hold, feed

def test_pack_matches_the_documented_layout():
    assert ch.lib.logrec_pack(87.7, 88.2, 80.0, 15, 3, 0) == 0x1FD09997
    assert ch.lib.loghdr_pack(1834874, 1, 1) == 0xCC1BFF7A        # 1651386600 // 900

def test_clamps_and_round_trip():
    r = ch.LogRec(); ch.lib.logrec_unpack(ch.lib.logrec_pack(40.0, 200.0, 130.0, 20, 9, 1), ctypes.byref(r))
    assert (r.thi_mean, r.thi_max, r.rh_mean) == (50.0, 113.75, 100.0)
    assert (r.fan_min, r.fog_pulses, r.fault, r.written) == (15, 7, 1, 1)
    assert ch.lib.logrec_pack(200.0, 200.0, 100.0, 15, 7, 1) >> 31 == 0

def test_a_finished_slot_is_emitted_on_the_next_sample():
    cfg = ch.config_default(); cfg.learn = 0
    outs = hold(ch.Controller(cfg), at(13), 4000, 2000, 91)         # 13:00:00 .. 13:15:00
    assert not any(o.log_ready for o in outs[:90]) and outs[90].log_ready == 1
    assert outs[90].log_slot == at(13) // 900
    r = ch.LogRec(); ch.lib.logrec_unpack(outs[90].log_record, ctypes.byref(r))
    assert abs(r.thi_mean - 83.75) <= 0.25 and r.rh_mean == 20.0
    assert (r.fan_min, r.fog_pulses, r.fault) == (15, 3, 0)

def test_a_time_gap_closes_the_slot_and_a_fault_is_recorded():     # Review Focus 1
    c = ch.Controller()
    feed(c, at(13), [(2500, 5000), (2500, 5000, False), (2500, 5000)])
    o = hold(c, at(18), 2500, 5000, 1)[0]
    assert o.log_ready == 1 and o.log_slot == at(13) // 900
    r = ch.LogRec(); ch.lib.logrec_unpack(o.log_record, ctypes.byref(r))
    assert r.fault == 1
    back = hold(c, at(9), 2500, 5000, 1)[0]                         # backwards in time
    assert back.log_ready == 1 and back.log_slot == at(18) // 900
