import ctypes

from host import fw_ffi as fw

PAT_FOG_REFUSED, PAT_ALERT, PAT_FAILSAFE = 1, 2, 4      # core/include/coolherd.h
SRC_REAL, SRC_SIM, SRC_DEMO = 0, 1, 2


def new():
    l = fw.Leds(); fw.fwlib.leds_init(ctypes.byref(l)); return l

def setp(l, fan, fog, pattern, now):
    fw.fwlib.leds_set(ctypes.byref(l), fan, fog, pattern, now)

def show(l, src, now):
    fw.fwlib.leds_show_source(ctypes.byref(l), src, now)

def step(l, now):
    a, b = ctypes.c_uint8(), ctypes.c_uint8()
    fw.fwlib.leds_step(ctypes.byref(l), now, ctypes.byref(a), ctypes.byref(b))
    return (a.value, b.value)

def run(l, t0, n=12):
    return [step(l, t0 + 100 * i) for i in range(n)]

# Phases at now = 1000, 1100, ..., 2100 (12 steps), worked out by hand:
#   fast phase (now/100 even):  1 0 1 0 1 0 1 0 1 0 1 0
#   slow phase (now/500 even):  1 1 1 1 1 0 0 0 0 0 1 1
# leds_set is called at 0, so the heartbeat (first 100 ms) is long over at 1000.


def test_struct_layout_matches_the_c_declaration():
    assert fw.Leds.beat_ms.offset == 0 and fw.Leds.show_ms.offset == 4 and fw.Leds.fan.offset == 8
    assert ctypes.sizeof(fw.Leds) == 16
    assert ctypes.sizeof(fw.Button) == 8 and fw.Button.stable.offset == 4

def test_init_state_is_dark():
    assert run(new(), 1000) == [(0, 0)] * 12

def test_row1_show_source_real_is_led1_only_and_beats_failsafe():
    l = new(); setp(l, 1, 1, PAT_FAILSAFE, 0); show(l, SRC_REAL, 1000)
    assert run(l, 1000) == [(1, 0)] * 12

def test_row1_show_source_sim_is_led2_only():
    l = new(); setp(l, 1, 0, 0, 0); show(l, SRC_SIM, 1000)
    assert run(l, 1000) == [(0, 1)] * 12

def test_row1_show_source_demo_is_both():
    l = new(); setp(l, 0, 0, 0, 0); show(l, SRC_DEMO, 1000)
    assert run(l, 1000) == [(1, 1)] * 12

def test_row1_show_source_lasts_2000_ms_exactly():
    l = new(); setp(l, 1, 0, 0, 0); show(l, SRC_SIM, 0)
    # steps at 1000..2100: elapsed 1000..1900 show SIM, elapsed 2000 and 2100 are back to normal
    assert run(l, 1000) == [(0, 1)] * 10 + [(1, 0)] * 2

def test_row2_failsafe_both_leds_follow_the_fast_phase():
    l = new(); setp(l, 1, 1, PAT_FAILSAFE, 0)
    assert run(l, 1000) == [(1, 1), (0, 0), (1, 1), (0, 0), (1, 1), (0, 0),
                            (1, 1), (0, 0), (1, 1), (0, 0), (1, 1), (0, 0)]

def test_row2_failsafe_ignores_fan_fog_and_alert():
    l = new(); setp(l, 0, 0, PAT_FAILSAFE | PAT_ALERT | PAT_FOG_REFUSED, 0)
    assert run(l, 1000) == [(1, 1), (0, 0), (1, 1), (0, 0), (1, 1), (0, 0),
                            (1, 1), (0, 0), (1, 1), (0, 0), (1, 1), (0, 0)]

def test_row3_alert_with_fan_blinks_led1_fast():
    l = new(); setp(l, 1, 0, PAT_ALERT, 0)
    assert run(l, 1000) == [(1, 0), (0, 0), (1, 0), (0, 0), (1, 0), (0, 0),
                            (1, 0), (0, 0), (1, 0), (0, 0), (1, 0), (0, 0)]

def test_row3_alert_without_fan_keeps_led1_dark():
    l = new(); setp(l, 0, 0, PAT_ALERT, 0)
    assert run(l, 1000) == [(0, 0)] * 12

def test_row3_fan_alone_is_a_steady_led1():
    l = new(); setp(l, 1, 0, 0, 0)
    assert run(l, 1000) == [(1, 0)] * 12

def test_row3_fog_is_a_steady_led2_and_beats_fog_refused():
    l = new(); setp(l, 0, 1, 0, 0)
    assert run(l, 1000) == [(0, 1)] * 12
    l = new(); setp(l, 0, 1, PAT_FOG_REFUSED, 0)
    assert run(l, 1000) == [(0, 1)] * 12

def test_row3_fog_refused_without_fog_blinks_led2_slowly():
    l = new(); setp(l, 0, 0, PAT_FOG_REFUSED, 0)
    assert run(l, 1000) == [(0, 1), (0, 1), (0, 1), (0, 1), (0, 1), (0, 0),
                            (0, 0), (0, 0), (0, 0), (0, 0), (0, 1), (0, 1)]

def test_row3_alert_fan_and_fog_refused_together():
    l = new(); setp(l, 1, 0, PAT_ALERT | PAT_FOG_REFUSED, 0)
    assert run(l, 1000) == [(1, 1), (0, 1), (1, 1), (0, 1), (1, 1), (0, 0),
                            (1, 0), (0, 0), (1, 0), (0, 0), (1, 1), (0, 1)]

def test_heartbeat_inverts_led1_for_exactly_one_100ms_step():
    l = new(); setp(l, 1, 0, 0, 5000)
    assert run(l, 5000, 6) == [(0, 0), (1, 0), (1, 0), (1, 0), (1, 0), (1, 0)]
    l = new(); setp(l, 0, 0, 0, 5000)
    assert run(l, 5000, 6) == [(1, 0), (0, 0), (0, 0), (0, 0), (0, 0), (0, 0)]

def test_heartbeat_inverts_the_alert_blink_too():
    l = new(); setp(l, 1, 0, PAT_ALERT, 5000)      # fast phase at 5000 is 1, inverted to 0
    assert run(l, 5000, 6) == [(0, 0), (0, 0), (1, 0), (0, 0), (1, 0), (0, 0)]

def test_heartbeat_does_not_touch_led2():
    l = new(); setp(l, 0, 1, 0, 5000)          # fan 0: LED1 is 0, inverted to 1 for the first step only
    assert run(l, 5000, 3) == [(1, 1), (0, 1), (0, 1)]

def test_heartbeat_is_restarted_by_every_leds_set():
    l = new(); setp(l, 1, 0, 0, 5000)
    first = [step(l, 5000 + 100 * i) for i in range(3)]
    setp(l, 1, 0, 0, 5300)
    second = [step(l, 5300 + 100 * i) for i in range(3)]
    assert first == [(0, 0), (1, 0), (1, 0)] and second == [(0, 0), (1, 0), (1, 0)]

def test_times_wrap_at_32_bits():
    l = new(); setp(l, 1, 0, 0, 0xFFFFFFC0)
    assert step(l, 0xFFFFFFC0) == (0, 0)       # heartbeat step
    assert step(l, 0x00000020) == (0, 0)       # 96 ms later: still inside the 100 ms
    assert step(l, 0x00000024) == (1, 0)       # 100 ms later: over
    l = new(); setp(l, 0, 0, 0, 0); show(l, SRC_DEMO, 0xFFFFFF00)
    assert step(l, 0x00000050) == (1, 1)       # 336 ms later
    assert step(l, 0x000006CF) == (1, 1)       # 1999 ms later
    assert step(l, 0x000006D0) == (0, 0)       # 2000 ms later: fan is 0, so dark
