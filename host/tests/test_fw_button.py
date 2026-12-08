import ctypes

from host import fw_ffi as fw


def new():
    b = fw.Button(); fw.fwlib.button_init(ctypes.byref(b)); return b

def step(b, raw, now):
    return fw.fwlib.button_step(ctypes.byref(b), raw, now & 0xFFFFFFFF)

def run(b, samples, t0=0):
    """samples: string of 0/1, one raw sample every 100 ms starting at t0; returns the list of return values."""
    return [step(b, int(c), t0 + 100 * i) for i, c in enumerate(samples)]

# Every test starts with "00": two released samples at t=0 and t=100 (the switch is seen released, button armed).
# A press given as raw 1 at t=200 and t=300 becomes stable at t=300; the 2000 ms are counted from t=300.


def test_a_100ms_press_gives_nothing():
    assert run(new(), "00" + "11" + "000000") == [0] * 10

def test_1900ms_hold_gives_nothing():
    # stable at t=300, last sample at t=2200 is 1900 ms later
    assert run(new(), "00" + "1" * 21) == [0] * 23

def test_2000ms_hold_gives_exactly_one_fire_at_2000ms():
    # sample index 23 is t=2300, 2000 ms after stable at t=300
    assert run(new(), "00" + "1" * 22) == [0] * 23 + [1]

def test_10s_hold_fires_once():
    r = run(new(), "00" + "1" * 100)
    assert sum(r) == 1 and r.index(1) == 23

def test_second_hold_after_release_fires_again():
    r = run(new(), "00" + "1" * 30 + "00" + "1" * 30)
    assert sum(r) == 2 and r.index(1) == 23 and r[32 + 23] == 1

def test_bounce_then_held_counts_from_the_first_stable_sample():
    # raw 1,0,1 at t=200..400 (never two equal in a row), then held: first stable at t=500, fire at t=2500
    r = run(new(), "00" + "101" + "1" * 30)
    assert r.index(1) == 25 and sum(r) == 1

def test_a_single_glitch_does_not_change_state():
    r = run(new(), "00" + "1" + "0" + "1" * 30)      # 1,0,1,1: stable only at the second 1 of the run, t=500
    assert r.index(1) == 25 and sum(r) == 1

def test_release_glitch_during_a_hold_does_not_restart_it():
    r = run(new(), "00" + "1" * 10 + "0" + "1" * 20)
    assert sum(r) == 1 and r.index(1) == 23

def test_held_at_power_on_never_fires():
    assert run(new(), "1" * 51) == [0] * 51

def test_held_at_power_on_then_released_then_held_2s_fires_once():
    # 51 pressed samples, released at idx 51-52 (armed at 52), pressed idx 53-54 (stable at 54, t=5400), fire at t=7400 = idx 74
    r = run(new(), "1" * 51 + "00" + "1" * 30)
    assert sum(r) == 1 and r.index(1) == 74

def test_press_straight_after_init_without_a_released_sample_does_not_fire():
    assert run(new(), "1" * 40) == [0] * 40

def test_time_wraps_at_32_bits():
    # t0 = 2^32 - 1024: stable at idx 3 (t0+300, before the wrap), the wrap falls between idx 10 (t0+1000) and
    # idx 11 (t0+1100 = 76), and the fire at idx 23 (t0+2300 = 1276) is after it
    r = run(new(), "00" + "1" * 30, t0=0xFFFFFC00)
    assert sum(r) == 1 and r.index(1) == 23
