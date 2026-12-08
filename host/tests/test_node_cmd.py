import pytest
from host import coolherd_ffi as ch
from host.node_ffi import Node
from host.link.lines import parse_tel
from host.tests.util import at, kv, lines, last, S, tel_line

def test_a_setup_line_is_applied_whole_and_answered_with_one_stat():
    n = Node(); n.connect(0); k = len(lines(n, "stat"))
    n.line("C;src=sim;ctl=thermo;thr=70:76:82;delta=25;learn=0;persist=1;reset=1", 10)
    st = kv(last(n, "stat"))
    assert len(lines(n, "stat")) == k + 1
    assert (st["src"], st["ctl"], st["thr"], st["delta"], st["learn"], st["persist"], st["rej"]) == ("S", "H", "70:76:82", "25", "0", "1", "0")

@pytest.mark.parametrize("line", ["C;thr=50:52:110;delta=0", "C;delta=100", "C;thr=72:74:76"])
def test_boundary_values_are_accepted(line):
    n = Node(); n.connect(0); n.line(line, 1)
    assert kv(last(n, "stat"))["rej"] == "0"

@pytest.mark.parametrize("line", ["C;thr=78:72:84", "C;thr=72:73:84", "C;thr=72:72:84", "C;thr=49:78:84", "C;thr=72:78:111",
                                  "C;delta=101", "C;src=demo", "C;time=1599999999", "C;ctl=timer;thr=72:73:84",
                                  "C;persist=1;delta=101", "C;bogus=1", "C;reset=0"])
def test_an_invalid_command_changes_nothing_and_is_counted(line):                 # Review Focus 3
    n = Node(); n.connect(0); before = kv(last(n, "stat")); k = len(lines(n, "stat"))
    n.line(line, 10)
    after = kv(last(n, "stat"))
    assert len(lines(n, "stat")) == k + 1 and after.pop("rej") == "1" and before.pop("rej") == "0" and after == before

def test_settings_survive_a_source_change_and_the_controller_state_does_not():
    n = Node(real=(4000, 2000)); n.connect(0)
    n.line("C;src=sim;thr=70:76:82;delta=25;reset=1", 0)
    for k in range(40): n.line(S(k), 1 + k)
    assert parse_tel(last(n, "tel")).eps_c != 50
    n.line("C;src=real", 100); n.tick(200)
    st = kv(last(n, "stat"))
    assert (st["src"], st["thr"], st["delta"], st["learn"]) == ("R", "70:76:82", "25", "1")
    assert (parse_tel(last(n, "tel")).eps_c, parse_tel(last(n, "tel")).n) == (50, 0)

def test_the_commanded_controller_and_gate_reach_the_core():
    n = Node(); n.connect(0); n.line("C;src=sim;ctl=thi;delta=40;reset=1", 0)
    cfg = ch.config_default(); cfg.ctl = ch.CTL_THI; cfg.delta_d = 40
    c = ch.Controller(cfg); want = []
    for k in range(40):
        n.line(S(k), 1 + k); want.append(tel_line(c, k, at(13) + 10 * k, 4000, 2000, ctl_ch=b"I"))
    assert lines(n, "tel") == want

def test_a_controller_change_forgets_the_last_sample():
    n = Node(); n.connect(0); n.line("C;src=sim;reset=1", 0); n.line(S(0), 1); n.line(S(1), 2)
    n.line("C;ctl=timer", 3); n.line(S(1), 4)
    cfg = ch.config_default(); cfg.ctl = ch.CTL_TIMER
    assert last(n, "tel") == tel_line(ch.Controller(cfg), 1, at(13) + 10, 4000, 2000, ctl_ch=b"T")

def test_time_sync_in_real_sets_the_clock():
    n = Node(real=(2500, 5000)); n.connect(0); n.tick(100)
    assert parse_tel(last(n, "tel")).t == 0
    n.line("C;time=1651390200", 5000)                       # at(13)
    assert kv(last(n, "stat"))["ts"] == "1"
    n.tick(10100); assert parse_tel(last(n, "tel")).t == 1651390205
    n.line("C;time=1651393800", 12000)                      # a later correction moves the clock again
    n.tick(20100); assert parse_tel(last(n, "tel")).t == 1651393808

def test_time_sync_during_sim_does_not_disturb_the_run():
    n = Node(); n.connect(0); n.line("C;src=sim;reset=1", 0); c = ch.Controller(); want = []
    for k in range(20):
        if k == 10: n.line("C;time=1651390200", 2 * k)
        n.line(S(k), 2 * k + 1); want.append(tel_line(c, k, at(13) + 10 * k, 4000, 2000))
    assert lines(n, "tel") == want and kv(last(n, "stat"))["ts"] == "1"

def test_fault_command_makes_six_samples_invalid_then_clears():
    n = Node(); n.connect(0); n.line("C;src=sim;reset=1", 0); n.line("C;fault=sensor", 1)
    for k in range(8): n.line(S(k), 2 + k)
    assert [parse_tel(l).fault for l in lines(n, "tel")] == [1] * 6 + [0] * 2

def test_hang_is_reported_after_the_stat():
    n = Node(); n.connect(0); k = len(lines(n, "stat"))
    n.line("C;hang=1", 5)
    assert n.hung and len(lines(n, "stat")) == k + 1
