import pytest
from host import coolherd_ffi as ch
from host.tests.util import at, hold, feed

CASES = [  # zone, thi_up, thi_now, expected
    (0, 72.9, 72.9, 0), (0, 73.0, 73.0, 1), (1, 71.0, 71.0, 1), (1, 70.9, 70.9, 0),
    (0, 79.0, 79.0, 2), (0, 85.0, 85.0, 3), (3, 83.0, 83.0, 3), (3, 82.9, 82.9, 2),
    (2, 76.9, 76.9, 1), (3, 60.0, 60.0, 0),
    (0, 73.5, 70.0, 1),      # entered on the forecast alone
    (1, 73.5, 70.0, 1),      # held by the forecast
    (1, 72.5, 70.0, 0),      # forecast no longer asks, air is below the leave level
]

@pytest.mark.parametrize("zone,up,now,want", CASES)
def test_zone_next(zone, up, now, want):
    cfg = ch.config_default()
    assert ch.lib.zone_next(zone, up, now, cfg) == want

def test_fans_follow_zone_with_hysteresis():
    c = ch.Controller()
    assert hold(c, at(9), 2500, 5000, 1)[0].fan == 0                 # THI 71.8
    o = hold(c, at(9, 0, 10), 2600, 5000, 1)[0]                      # THI 73.1
    assert (o.zone, o.fan) == (1, 1) and o.events & ch.EVT_ZONE
    assert hold(c, at(9, 0, 20), 2500, 5000, 1)[0].fan == 1          # 71.8 is not below 71
    assert hold(c, at(9, 0, 30), 2400, 5000, 1)[0].fan == 0          # THI 70.5

def test_severe_zone_raises_alert_once():
    outs = hold(ch.Controller(), at(13), 3600, 5000, 3)               # THI 86.1
    assert (outs[0].zone, outs[0].alert) == (3, 1)
    assert outs[0].events & ch.EVT_HEAT_SEVERE and not outs[1].events & ch.EVT_HEAT_SEVERE

def test_forecast_enters_the_zone_early_and_can_be_switched_off():
    ramp = [(2500 + k, 5000) for k in range(60)]                      # ends at THI 72.5, forecast above 73
    on = feed(ch.Controller(), at(9), ramp)[-1]
    assert (on.zone, on.fan, on.why) == (1, 1, ch.WHY_PRECOOL)
    cfg = ch.config_default(); cfg.use_forecast = 0
    off = feed(ch.Controller(cfg), at(9), ramp)[-1]
    assert (off.zone, off.fan) == (0, 0)
