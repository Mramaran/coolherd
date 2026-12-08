import math, ctypes, pytest
from host import coolherd_ffi as ch
from host.twin import psychro as py
from host.tests.util import at, hold, feed

REF = [  # t, rh, thi, tw
    (25.0, 50.0, 71.775, 17.998), (40.0, 20.0, 83.760, 22.704),
    (33.0, 80.0, 87.726, 30.010), (28.0, 90.0, 81.058, 26.650),
    (20.0, 50.0, 65.250, 13.699),   # Stull's own worked example: 13.7
]

@pytest.mark.parametrize("t,rh,thi,tw", REF)
def test_thi_and_wet_bulb(t, rh, thi, tw):
    assert ch.lib.psy_thi(t, rh) == pytest.approx(thi, abs=0.01)
    assert ch.lib.psy_tw(t, rh) == pytest.approx(tw, abs=0.01)
    assert py.thi(t, rh) == pytest.approx(thi, abs=0.001)
    assert py.tw(t, rh) == pytest.approx(tw, abs=0.001)

def test_es():
    assert ch.lib.psy_es(20.0) == pytest.approx(2.3334, abs=0.001)
    assert ch.lib.psy_es(40.0) == pytest.approx(7.3747, abs=0.001)

PRED = [  # t, rh, eps, mu, t2, rh2, thi2, gain
    (40.0, 20.0, 0.6, 1.0, 29.622, 52.37, 78.163, 5.597),
    (33.0, 80.0, 0.6, 1.0, 31.206, 91.20, 86.710, 1.016),
    (39.8, 19.0, 0.5, 1.0, 31.002, 44.05, 78.632, 4.675),
    (39.8, 19.0, 0.5, 2.4, 31.002, 62.46, 81.651, 1.657),   # the field trial's moisture factor
]

@pytest.mark.parametrize("t,rh,eps,mu,t2,rh2,thi2,gain", PRED)
def test_fog_prediction(t, rh, eps, mu, t2, rh2, thi2, gain):
    p = ch.Pred(); ch.lib.psy_predict(t, rh, eps, mu, ctypes.byref(p))
    assert (p.t2, p.rh2, p.thi2, p.gain) == pytest.approx((t2, rh2, thi2, gain), abs=0.03)

def test_zero_effectiveness_returns_the_measured_air():
    p = ch.Pred(); ch.lib.psy_predict(40.0, 20.0, 0.0, 1.0, ctypes.byref(p))
    assert (p.t2, p.rh2, p.gain) == pytest.approx((40.0, 20.0, 0.0), abs=1e-4)

def test_saturated_air_is_safe():           # Review Focus 2
    p = ch.Pred(); ch.lib.psy_predict(30.0, 100.0, 0.5, 1.0, ctypes.byref(p))
    assert all(math.isfinite(v) for v in (p.t2, p.rh2, p.thi2, p.gain))
    assert 29.9 <= p.t2 <= 30.0 and p.rh2 <= 100.0 and abs(p.gain) < 0.2   # wet bulb with RH clamped to 99 is 29.94
    assert ch.lib.psy_tw(30.0, 100.0) <= 30.0
    assert ch.lib.psy_tw(30.0, 0.0) == pytest.approx(10.772, abs=0.01)        # RH clamped to 5

def test_step_reports_psychrometrics():
    o = hold(ch.Controller(), at(12), 4000, 2000, 1)[0]
    assert o.thi_d == 838 and abs(o.tw_c - 2270) <= 1
    assert abs(o.thp_d - 792) <= 1 and o.gain_d in (45, 46)
    assert (o.eps_c, o.mu_c, o.fault) == (50, 100, 0)

@pytest.mark.parametrize("bad", [(4000, 2000, False), (-1001, 5000, True), (6001, 5000, True), (3000, 10001, True)])
def test_fail_safe_on_bad_sample(bad):      # Review Focus 2
    c = ch.Controller()
    good = hold(c, at(12), 2000, 5000, 3)[-1]
    outs = feed(c, at(12, 0, 30), [bad, bad])
    for o in outs:
        assert (o.fan, o.fog, o.why, o.fault) == (1, 0, ch.WHY_FAILSAFE, 1)
        assert o.thi_d == good.thi_d
    both = ch.EVT_SENSOR_FAULT | ch.EVT_FAILSAFE_ON
    assert outs[0].events & both == both and outs[1].events & both == 0
