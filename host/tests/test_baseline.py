from host import coolherd_ffi as ch
from host.tests.util import at, hold, feed

def timer():
    c = ch.config_default(); c.ctl = ch.CTL_TIMER; return ch.Controller(c)

def thermo():
    c = ch.config_default(); c.ctl = ch.CTL_THERMO; return ch.Controller(c)

def test_timer_follows_the_local_clock_not_the_air():          # Review Focus 5
    c = timer()
    assert [o.fan for o in hold(c, at(8, 59, 50), 2000, 5000, 2)] == [0, 1]
    assert [o.fan for o in hold(c, at(18, 59, 50), 2000, 5000, 2)] == [1, 0]
    fog = [o.fog for o in hold(c, at(10, 59, 50), 2000, 5000, 32)]
    assert fog == [0] + [1] * 6 + [0] * 24 + [1]
    assert [o.fog for o in hold(c, at(16, 59, 50), 2000, 5000, 3)][1:] == [0, 0]

def test_timer_fogs_humid_air():
    assert hold(timer(), at(11), 3300, 9500, 1)[0].fog == 1

def test_thermostat_hysteresis_and_pulses():
    c = thermo()
    seq = [(2690, 5000), (2700, 5000), (2610, 5000), (2590, 5000)]
    assert [o.fan for o in feed(c, at(10), seq)] == [0, 1, 1, 0]
    outs = hold(c, at(12), 3200, 5000, 31)
    assert [o.fog for o in outs] == [1] * 6 + [0] * 24 + [1]
    assert hold(c, at(13), 3090, 5000, 1)[0].fog == 0

def test_thermostat_ignores_humid_warm_nights():
    o = hold(thermo(), at(2), 2590, 9500, 5)[-1]                 # THI 78.1, below 27 degC
    assert (o.fan, o.fog) == (0, 0) and o.thi_d > 770

def test_fail_safe_overrides_every_controller():
    for make in (timer, thermo):
        o = feed(make(), at(3), [(2000, 5000, False)])[0]
        assert (o.fan, o.fog, o.why) == (1, 0, ch.WHY_FAILSAFE)
