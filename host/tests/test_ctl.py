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

def test_zone_is_held_during_a_sensor_fault():
    outs = feed(ch.Controller(), at(13), [(4000, 2000)] * 3 + [(4000, 2000, False)] * 2 + [(4000, 2000)])
    assert [o.zone for o in outs] == [2] * 6
    assert [(o.fan, o.fog, o.why, o.fault) for o in outs[3:5]] == [(1, 0, ch.WHY_FAILSAFE, 1)] * 2

def test_first_sync_reset_keeps_learning_zone_and_pulse_and_clears_clocked_state():
    cfg = ch.config_default(); cfg.severe_thih_d = 1              # any hot spell counts as a severe day
    c = ch.Controller(cfg)
    before = hold(c, 0, 4000, 2000, 40)[-1]                       # boot-relative time; pulse cycle at k = 9
    c.time_sync_reset()
    o = c.step(40, at(13), 4000, 2000)
    assert o.events & ch.EVT_YIELD_ADVISORY == 0                  # no advisory for the unsynced "day"
    assert (o.zone, o.eps_c, o.mu_c) == (before.zone, before.eps_c, before.mu_c)
    assert (o.fog, o.why) == (0, ch.WHY_OFF_PHASE)                # the cycle carried on: k = 10, not a new pulse
    assert o.thih_today_d <= 1 and o.log_ready == 0               # counters restarted; the partial slot is dropped

def test_without_the_reset_the_same_jump_raises_a_bogus_advisory():
    cfg = ch.config_default(); cfg.severe_thih_d = 1
    c = ch.Controller(cfg); hold(c, 0, 4000, 2000, 40)
    o = c.step(40, at(13), 4000, 2000)
    assert o.events & ch.EVT_YIELD_ADVISORY and o.advisory_day == 3

# Known limitation, pinned on purpose (design section 2 and open question 3). A sensor fault cancels the fog
# cycle, so the next good sample starts a new pulse at once and the 24-sample off phase is skipped.
# Do not "fix" these numbers here: changing fogctl.c is a separate, labelled decision.
def test_known_limitation_fault_recovery_restarts_the_fog_cycle():
    def fog_on(bad_every):
        c = ch.Controller()
        return sum(c.step(k, at(13) + 10 * k, 4000, 2000, bad_every == 0 or k % bad_every != bad_every - 1).fog
                   for k in range(120))
    assert fog_on(0) == 24 and fog_on(8) == 90

def test_known_limitation_the_fan_follows_every_fault_in_cool_air():
    c = ch.Controller()
    assert [c.step(k, at(13) + 10 * k, 2200, 5000, k % 2 == 0).fan for k in range(8)] == [0, 1] * 4
