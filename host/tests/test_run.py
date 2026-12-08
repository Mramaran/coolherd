from host import coolherd_ffi as ch
from host.sil import run as sil
from host.twin.sheds import DEMO_SHED
from host.twin.weather import load

WX = load("host/tests/fixtures/wx_small.csv")

def go(ctl, seed=1, **kw):
    cfg = ch.config_default(); cfg.ctl = ctl
    return sil.run(WX, DEMO_SHED, cfg, WX.start, 2 / 24, seed, **kw)

def test_runs_one_row_per_sample_and_is_repeatable():
    a, b = go(ch.CTL_COOLHERD), go(ch.CTL_COOLHERD)
    assert len(a) == 720 and a == b
    assert [r.t for r in a[:3]] == [WX.start, WX.start + 10, WX.start + 20]
    assert go(ch.CTL_COOLHERD, seed=2) != a

def test_every_controller_sees_the_same_weather():
    a, b = go(ch.CTL_TIMER), go(ch.CTL_THERMO)
    assert [(r.t_out, r.rh_out, r.wind) for r in a] == [(r.t_out, r.rh_out, r.wind) for r in b]

def test_actuators_drive_the_shed_one_interval_later():
    rows = go(ch.CTL_TIMER)                       # 12:00-14:00: timer fans on, fog pulsing from sample 0
    assert rows[0].fog == 1 and rows[0].sprayed_kg > 0 and rows[6].sprayed_kg == 0
    still = go(ch.CTL_TIMER, schedule=lambda t: (False, False))
    assert rows[0].t_c == still[0].t_c            # first sample is taken before anything acts
    assert rows[5].t_in < still[5].t_in and still[0].fog == 1 and still[0].sprayed_kg == 0

def test_csv_round_trip_carries_the_label(tmp_path):
    rows = go(ch.CTL_COOLHERD)[:10]; p = tmp_path / "t.csv"
    sil.write_csv(rows, str(p))
    assert p.read_text().splitlines()[0] == "# SIL: same C source on PC, shed simulated"
    assert sil.read_csv(str(p)) == rows

def test_a_stepper_replaces_the_controller_and_the_label_can_be_given(tmp_path):
    c = ch.Controller(ch.config_default())
    assert sil.run(WX, DEMO_SHED, ch.config_default(), WX.start, 1 / 24, 1, stepper=c.step) == go(ch.CTL_COOLHERD)[:360]
    p = tmp_path / "t.csv"; sil.write_csv(go(ch.CTL_COOLHERD)[:3], str(p), label="HIL: controller on RA6E2, shed simulated")
    assert p.read_text().splitlines()[0] == "# HIL: controller on RA6E2, shed simulated"
