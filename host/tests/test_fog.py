import pytest
from host import coolherd_ffi as ch
from host.twin import psychro as py
from host.tests.util import at, hold, feed

def cfg(**kw):
    c = ch.config_default()
    for k, v in kw.items(): setattr(c, k, v)
    return c

def test_dry_air_is_fogged_in_pulses():
    outs = hold(ch.Controller(cfg(learn=0)), at(13), 4000, 2000, 90)   # THI 83.8, zone 2, gain 4.6
    assert [o.fog for o in outs] == [1 if k % 30 < 6 else 0 for k in range(90)]
    assert outs[0].why == ch.WHY_FOGGING and outs[6].why == ch.WHY_OFF_PHASE

def test_humid_air_is_refused_and_reported_once():
    outs = hold(ch.Controller(cfg(learn=0)), at(13), 3300, 8000, 90)   # THI 87.7, zone 3, gain 0.8 < 1.0
    assert all(o.fog == 0 and o.why == ch.WHY_BLOCKED and o.fan == 1 for o in outs)
    assert outs[0].gain_d in (8, 9)
    assert [bool(o.events & ch.EVT_FOG_BLOCKED) for o in outs[:3]] == [True, False, False]

def test_thi_only_controller_fogs_humid_air_anyway():
    outs = hold(ch.Controller(cfg(ctl=ch.CTL_THI, learn=0)), at(13), 3300, 8000, 60)
    assert [o.fog for o in outs] == [1 if k % 30 < 6 else 0 for k in range(60)]

def trough(depth, mu, t0=40.0, rh0=20.0, drift=0.0):
    """13 samples from pulse start: T falls `depth` by k=6 and recovers by k=12."""
    e0 = rh0 / 100 * py.es(t0)
    out = []
    for k in range(13):
        resp = depth * (k / 6 if k <= 6 else (12 - k) / 6)
        t = t0 + drift * k - resp
        e = e0 + mu * py.GAMMA * resp
        out.append((round(t * 100), round(100 * e / py.es(t) * 100)))
    return out

def test_epsilon_and_mu_are_learned_from_one_pulse():
    o = feed(ch.Controller(), at(13), trough(5.0, 2.0))[-1]
    # eps_obs = 5 / (40 - 22.704) = 0.289 -> 0.5 + 0.25*(0.289 - 0.5) = 0.447 ; mu_obs = 2 -> 1.25
    assert abs(o.eps_c - 45) <= 1 and abs(o.mu_c - 125) <= 4

def test_drift_before_the_pulse_is_removed():
    c = ch.Controller(cfg(delta_d=400))                                # gate held shut while the air warms
    feed(c, at(13), [(round((39.7 + 0.05 * k) * 100), 2000) for k in range(6)])   # +0.05 degC per sample
    c.set_config(cfg())                                                # gate opens; learned state is kept
    o = feed(c, at(13, 1, 0), trough(5.0, 1.0, t0=40.0, drift=0.05))[-1]
    assert abs(o.eps_c - 45) <= 2                                      # same 5 degC response, drift removed

def test_learning_without_a_response_decays_epsilon_until_fog_is_refused():
    # the reason learning is frozen in REAL mode on the kit: no fogger, no response
    # delta_d=20 pinned: written against the pre-registered 2.0 zone-2 gate (default is 10 since 2026-12-08)
    outs = hold(ch.Controller(cfg(delta_d=20)), at(13), 4000, 2000, 100)
    assert [outs[k].fog for k in (0, 30, 60)] == [1, 1, 1]
    assert outs[90].fog == 0 and outs[90].why == ch.WHY_BLOCKED        # gain 1.85 < 2.0
    assert abs(outs[90].eps_c - 21) <= 1 and outs[90].mu_c == 100

def test_default_gate_fogs_zone2_when_predicted_gain_is_between_1_and_2():
    # same dry air as the test above, default config: the 1.0 zone-2 gate passes where 2.0 refused
    outs = hold(ch.Controller(), at(13), 4000, 2000, 100)
    o = outs[90]
    assert o.zone == 2 and 10 <= o.gain_d < 20                          # gain 1.85
    assert o.fog == 1 and o.why == ch.WHY_FOGGING

def test_probe_pulse_after_a_long_refusal():
    outs = hold(ch.Controller(cfg(eps0_c=5)), at(10), 4000, 2000, 370)  # gain 0.44, depression 17.3
    assert all(o.fog == 0 for o in outs[:360])
    assert [o.fog for o in outs[360:367]] == [1] * 6 + [0] and outs[360].why == ch.WHY_PROBE
    quiet = hold(ch.Controller(cfg(eps0_c=5, learn=0)), at(10), 4000, 2000, 800)
    assert not any(o.fog for o in quiet)

def test_zone_drop_cancels_the_pulse():
    c = ch.Controller(cfg(learn=0))
    assert hold(c, at(13), 4000, 2000, 3)[-1].fog == 1
    assert hold(c, at(13, 0, 30), 2000, 5000, 1)[0].fog == 0

def test_saturated_air_never_divides_by_zero():                         # Review Focus 2
    outs = hold(ch.Controller(), at(13), 3300, 10000, 80)               # THI 91.4, zone 3
    assert all(o.fog == 0 and o.eps_c == 50 and o.mu_c == 100 for o in outs)


def test_turning_learning_off_mid_pulse_freezes_eps_and_mu():
    c = ch.Controller(cfg())
    assert hold(c, at(13), 4000, 2000, 4)[0].fog == 1              # pulse starts with learn=1, k=0..3
    c.set_config(cfg(learn=0))                                     # learning frozen from k=4 on
    outs = hold(c, at(13, 0, 40), 4000, 2000, 12)                  # k=4..15, past CH_SETTLE
    assert all(o.eps_c == 50 and o.mu_c == 100 for o in outs)
