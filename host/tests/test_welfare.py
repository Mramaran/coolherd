from host import coolherd_ffi as ch
from host.tests.util import at, hold, MIDNIGHT

DAY0 = (MIDNIGHT + 19800) // 86400

def test_thi_hours_accumulate_and_reset_at_local_midnight():   # Review Focus 5
    c = ch.Controller()
    o = hold(c, at(22), 2600, 5000, 360)[-1]                    # one hour at THI 73.08
    assert 10 <= o.thih_today_d <= 12                            # 1.08 THI-hours
    o = hold(c, at(23), 2600, 5000, 361)[-1]                    # runs to 00:00:00 next day
    assert o.thih_today_d <= 1

def run_day_and_night(day_tc, night_tc):
    c = ch.Controller()
    hold(c, at(6), day_tc, 5000, 14 * 360)                       # 06:00-20:00
    return hold(c, at(20), night_tc, 5000, 10 * 360 + 1)         # 20:00 to 06:00:00 next day

def test_warm_night_is_reported_at_six():
    outs = run_day_and_night(3100, 3000)                         # day THI 79.6, night 78.3
    flags = [bool(o.events & ch.EVT_NIGHT_NO_RECOVERY) for o in outs]
    assert flags[-1] and not any(flags[:-1])

def test_cool_night_is_not_reported():
    outs = run_day_and_night(3100, 2500)                         # night THI 71.8, 7.8 below
    assert not any(o.events & ch.EVT_NIGHT_NO_RECOVERY for o in outs)

def test_severe_day_raises_advisory_for_three_days_later():
    c = ch.Controller()
    hold(c, at(12), 3600, 5000, 721)                             # THI 86.1 for just over two hours
    outs = hold(c, at(14, 0, 10), 2000, 5000, 3600)              # cool until 00:00:00
    hits = [o for o in outs if o.events & ch.EVT_YIELD_ADVISORY]
    assert len(hits) == 1 and hits[0] is not outs[0] and hits[0].advisory_day == DAY0 + 3

def test_mild_day_raises_no_advisory():
    c = ch.Controller()
    outs = hold(c, at(12), 2600, 5000, 12 * 360 + 1)
    assert not any(o.events & ch.EVT_YIELD_ADVISORY for o in outs)


def test_night_after_a_time_gap_is_not_judged():                # day mean would be stale
    c = ch.Controller()
    hold(c, at(6), 3100, 5000, 6 * 360)                          # day D 06:00-12:00, THI 79.6
    outs = hold(c, at(24 + 20), 3000, 5000, 10 * 360 + 1)        # jump to D+1 20:00, run to D+2 06:00:00
    assert not any(o.events & ch.EVT_NIGHT_NO_RECOVERY for o in outs)


def test_welfare_thresholds_do_not_follow_the_zone_thresholds():  # spec 4: THI-hours above 72, severe at 84
    moved = ch.config_default()
    moved.thr_d[0], moved.thr_d[1], moved.thr_d[2] = 740, 800, 870
    o = hold(ch.Controller(moved), at(22), 2600, 5000, 360)[-1]  # one hour at THI 73.08
    assert 10 <= o.thih_today_d <= 12
    c = ch.Controller(moved)
    hold(c, at(12), 3600, 5000, 721)                             # THI 86.1 for just over two hours
    outs = hold(c, at(14, 0, 10), 2000, 5000, 3600)
    assert sum(1 for o in outs if o.events & ch.EVT_YIELD_ADVISORY) == 1
