import pytest
from host import coolherd_ffi as ch
from host.node_ffi import Node, PAT_FOG_REFUSED, PAT_ALERT, PAT_FAILSAFE, RESET_WDT
from host.link.lines import parse_tel, events_to_codes
from host.tests.util import at, kv, lines, last, codes, S, tel_line

def sim(n, now=0): n.line("C;src=sim;reset=1", now)

def test_boot_is_real_and_fail_safe_and_announces_itself_on_connect():
    n = Node()
    assert n.outputs == (1, 0, PAT_FAILSAFE) and n.pub == []
    n.connect(0)
    assert n.pub[0] == ("lwt", "online", True) and n.pub[1][0] == "stat" and n.pub[1][2] is True
    st = kv(last(n, "stat"))
    assert (st["fw"], st["src"], st["ctl"], st["ts"], st["boot"], st["wdt"], st["rej"]) == ("emu-0.2", "R", "C", "0", "1", "0", "0")
    assert (st["thr"], st["delta"], st["learn"], st["persist"], st["lo"], st["hi"], st["ack"]) == ("72:78:84", "10", "1", "0", "0", "0", "0")
    assert codes(n) == ["BOOT"]

def test_a_watchdog_boot_says_so():
    n = Node(boot=(4, 1, RESET_WDT)); n.connect(0)
    assert codes(n) == ["BOOT", "WDT_RESET"] and (kv(last(n, "stat"))["boot"], kv(last(n, "stat"))["wdt"]) == ("4", "1")

def test_real_without_a_sensor_is_a_fault_every_10_s():
    n = Node(real=None); n.connect(0); n.tick(100)
    t = parse_tel(last(n, "tel"))
    assert (t.src, t.fault, t.fan, t.fog, t.why, t.n, t.t) == ("R", 1, 1, 0, 5, 0, 0)
    assert {"SENSOR_FAULT", "FAILSAFE_ON"} <= set(codes(n))
    for ms in range(200, 10100, 100): n.tick(ms)
    assert len(lines(n, "tel")) == 1
    n.tick(10100)
    t = parse_tel(last(n, "tel"))
    assert (t.n, t.t) == (1, 10) and n.outputs == (1, 0, PAT_FAILSAFE)

def test_real_never_learns_and_sim_does():
    r = Node(real=(4000, 2000)); r.connect(0)
    for k in range(40): r.tick(100 + 10000 * k)
    assert {parse_tel(l).eps_c for l in lines(r, "tel")} == {50}
    s = Node(); s.connect(0); sim(s)
    for k in range(40): s.line(S(k), 1 + k)
    assert parse_tel(last(s, "tel")).eps_c != 50

def test_sim_samples_give_exactly_the_controllers_lines():
    n = Node(); n.connect(0); sim(n)
    c = ch.Controller(); want = []
    for k in range(40):
        n.line(S(k), 50 + k); want.append(tel_line(c, k, at(13) + 10 * k, 4000, 2000))
    assert lines(n, "tel") == want

def test_events_come_before_their_telemetry_and_outputs_follow_it():
    n = Node(); n.connect(0); sim(n); mark = len(n.pub)
    for k, (t_c, rh_c) in enumerate([(2200, 5000), (4000, 2000), (3300, 9500), (3300, 9500), (2200, 5000)] * 20):
        n.line(S(k, t_c, rh_c), 1 + k)
        new, mark = n.pub[mark:], len(n.pub)
        assert new[-1][0] == "tel" and all(p[0] == "evt" for p in new[:-1])
        t = parse_tel(new[-1][1])
        assert [kv(p[1])["code"] for p in new[:-1]] == events_to_codes(t.events)
        want = (PAT_FOG_REFUSED if t.why == 2 else 0) | (PAT_ALERT if t.zone == 3 else 0) | (PAT_FAILSAFE if t.fault else 0)
        assert n.outputs == (t.fan, t.fog, want)

def test_a_repeated_sample_is_answered_from_memory_and_not_stepped_again():      # Review Focus 1
    n = Node(); n.connect(0); sim(n)
    n.line(S(0), 1); n.line(S(1), 2); first = last(n, "tel")
    n.line(S(1), 3)
    assert last(n, "tel") == first and len(lines(n, "tel")) == 3
    n.line(S(2), 4)
    c = ch.Controller(); c.step(0, at(13), 4000, 2000); c.step(1, at(13) + 10, 4000, 2000)
    assert last(n, "tel") == tel_line(c, 2, at(13) + 20, 4000, 2000)

def test_a_failed_publish_is_not_fatal_and_the_resend_recovers_it():             # Review Focus 1
    n = Node(); n.connect(0); sim(n)
    n.fail_publish = True; n.line(S(0), 1); n.fail_publish = False
    assert lines(n, "tel") == []
    n.line(S(0), 2)
    assert lines(n, "tel") == [tel_line(ch.Controller(), 0, at(13), 4000, 2000)]

def test_reset_forgets_the_last_sample():
    n = Node(); n.connect(0); sim(n); n.line(S(0), 1); n.line(S(1), 2)
    n.line("C;reset=1", 3); n.line(S(1), 4)
    assert last(n, "tel") == tel_line(ch.Controller(), 1, at(13) + 10, 4000, 2000)

def test_a_sample_outside_sim_is_ignored_and_counted():
    n = Node(); n.connect(0); n.line(S(0), 1)
    assert lines(n, "tel") == []
    n.line("C;reset=1", 2); assert kv(last(n, "stat"))["rej"] == "1"

def test_sim_timeout_falls_back_to_real():
    n = Node(); n.connect(0); sim(n, 1000)
    n.line(S(0), 20000)
    n.tick(49900); assert kv(last(n, "stat"))["src"] == "S"
    n.tick(50000)
    assert codes(n)[-1] == "SIM_TIMEOUT" and kv(lines(n, "evt")[-1])["src"] == "S" and kv(last(n, "stat"))["src"] == "R"
    n.tick(50100); assert (parse_tel(last(n, "tel")).src, parse_tel(last(n, "tel")).n) == ("R", 0)

def test_the_millisecond_clock_may_wrap():                                       # Review Focus 4
    base = 0xFFFFF000; M = 0xFFFFFFFF
    n = Node(real=None, now_ms=base); n.connect(base); n.tick((base + 100) & M)
    n.tick((base + 10000) & M); assert len(lines(n, "tel")) == 1
    n.tick((base + 10100) & M)
    assert (parse_tel(last(n, "tel")).n, parse_tel(last(n, "tel")).t) == (1, 10)
    sim(n, (base + 11000) & M)
    n.tick((base + 40900) & M); assert kv(last(n, "stat"))["src"] == "S"
    n.tick((base + 41000) & M); assert kv(last(n, "stat"))["src"] == "R"

@pytest.mark.parametrize("junk", ["", "hello", "S;1;2", "A;x", "Q;1", "S;" + "1" * 300])
def test_garbage_is_counted_and_otherwise_ignored(junk):                         # Review Focus 3
    n = Node(); n.connect(0); sim(n); before = len(n.pub)
    n.line(junk, 5)
    assert len(n.pub) == before
    n.line("C;reset=1", 6); assert kv(last(n, "stat"))["rej"] == "1"

def test_a_nul_byte_does_not_shorten_a_line_into_a_valid_one():   # final review, minor 9
    n = Node(); n.connect(0); sim(n)
    n.line(S(0) + "\x00junk", 1)
    assert lines(n, "tel") == []
    n.line("C;reset=1", 2); assert kv(last(n, "stat"))["rej"] == "1"
