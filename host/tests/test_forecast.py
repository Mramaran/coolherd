from host import coolherd_ffi as ch
from host.tests.util import at, hold, feed

def test_no_history_means_forecast_equals_now():
    o = hold(ch.Controller(), at(9), 2500, 5000, 12)[-1]      # two minutes
    assert o.fc_d == o.thi_d

def test_steady_air_forecasts_itself():
    o = hold(ch.Controller(), at(9), 2500, 5000, 240)[-1]     # forty minutes
    assert abs(o.fc_d - o.thi_d) <= 1

def test_ramp_is_extrapolated_thirty_minutes():
    # +0.01 degC per sample at 50 %RH is +0.0783 THI per minute, +2.35 over 30 minutes
    outs = feed(ch.Controller(), at(9), [(2500 + k, 5000) for k in range(210)])
    assert 21 <= outs[-1].fc_d - outs[-1].thi_d <= 26

def test_time_jump_clears_the_window():                        # Review Focus 1
    c = ch.Controller()
    feed(c, at(9), [(2500 + k, 5000) for k in range(210)])
    o = hold(c, at(15), 2710, 5000, 1)[0]                      # six hours later
    assert o.fc_d == o.thi_d
    o = hold(c, at(8), 2710, 5000, 1)[0]                       # backwards
    assert o.fc_d == o.thi_d

def test_daily_profile_adds_the_expected_rise():
    # every day: 25.00 degC until noon (THI 71.8), 35.00 degC after (THI 84.8), 50 %RH
    c = ch.Controller()
    day = [(2500 if k < 4320 else 3500, 5000) for k in range(8640)]
    d1 = feed(c, at(0), day)
    assert d1[4229].fc_d == d1[4229].thi_d                     # day 1, 11:45: no profile yet
    feed(c, at(24), day)
    d3 = feed(c, at(48), day[:4230])
    # day 3, 11:45: slope 0, profile rises by half of 13.05 over the next 30 minutes, weight 0.5
    assert 30 <= d3[-1].fc_d - d3[-1].thi_d <= 36
