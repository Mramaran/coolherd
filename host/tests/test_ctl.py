import ctypes

import pytest
from host import coolherd_ffi as ch
from host.tests.util import at, hold, feed


def cfg(**kw):
    c = ch.config_default()
    for k, v in kw.items(): setattr(c, k, v)
    return c


def raw(o):
    return bytes(memoryview(o))


def test_controller_change_resets_state_to_defaults():           # spec 3.3: reset on every C;ctl= change
    c = ch.Controller()
    assert hold(c, at(13), 4000, 2000, 3)[-1].fog == 1          # CoolHerd is inside a learning pulse
    c.set_config(cfg(ctl=ch.CTL_TIMER))
    c.set_config(cfg())
    o = c.step(3, at(13, 0, 30), 4000, 2000)
    fresh = ch.Controller().step(3, at(13, 0, 30), 4000, 2000)
    assert raw(o) == raw(fresh)


def test_timezone_change_resets_state_to_defaults():
    c = ch.Controller()
    hold(c, at(13), 4000, 2000, 3)
    c.set_config(cfg(tz_offset_s=0))
    o = c.step(3, at(13, 0, 30), 4000, 2000)
    fresh = ch.Controller(cfg(tz_offset_s=0)).step(3, at(13, 0, 30), 4000, 2000)
    assert raw(o) == raw(fresh)


def test_same_controller_config_change_keeps_learned_state():
    c = ch.Controller()
    hold(c, at(13), 4000, 2000, 100)                            # no response: eps decays
    learned = hold(c, at(13, 16, 40), 4000, 2000, 1)[0]
    assert learned.eps_c < 50
    c.set_config(cfg(learn=0))
    o = hold(c, at(13, 16, 50), 4000, 2000, 1)[0]
    assert (o.eps_c, o.mu_c) == (learned.eps_c, learned.mu_c)


@pytest.mark.parametrize("t_c,rh_c", [(-1000, 5000), (6000, 5000), (3000, 10000)])
def test_range_limits_are_good_samples(t_c, rh_c):
    o = hold(ch.Controller(), at(12), t_c, rh_c, 1)[0]
    assert o.fault == 0 and o.why != ch.WHY_FAILSAFE


def test_second_fault_run_raises_the_events_again():
    c = ch.Controller()
    both = ch.EVT_SENSOR_FAULT | ch.EVT_FAILSAFE_ON
    outs = feed(c, at(12), [(2000, 5000), (2000, 5000, False), (2000, 5000, False),
                            (2000, 5000), (6001, 5000), (6001, 5000)])
    assert [o.events & both == both for o in outs] == [False, True, False, False, True, False]
    assert [o.fault for o in outs] == [0, 1, 1, 0, 1, 1]


def test_zone_enter_level_is_guarded():
    f = ch.lib.zone_enter_level
    f.argtypes = [ctypes.POINTER(ch.Config), ctypes.c_uint8]
    f.restype = ctypes.c_float
    c = ch.config_default()
    assert f(c, 1) == pytest.approx(73.0) and f(c, 3) == pytest.approx(85.0)
    assert f(c, 0) == pytest.approx(73.0)                       # clamped to zone 1
    assert f(c, 7) == pytest.approx(85.0)                       # clamped to zone 3


@pytest.mark.parametrize("args", [(0, 0, 32768, 5000), (0, 0, -32769, 5000), (0, 0, 3000, 65536),
                                  (0, 0, 3000, -1), (-1, 0, 3000, 5000), (0, 2 ** 32, 3000, 5000)])
def test_step_refuses_values_the_sample_cannot_hold(args):
    with pytest.raises(ValueError):
        ch.Controller().step(*args)
