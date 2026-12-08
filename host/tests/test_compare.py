import re
from host.sil import compare
from host.twin.sheds import DEMO_SHED

SMALL = {"fixture": ("host/tests/fixtures/wx_small.csv", None)}      # None = start at the file's first hour

def test_matrix_covers_every_variant_with_identical_weather():
    m = compare.run_matrix(SMALL, compare.VARIANTS, DEMO_SHED, days=2 / 24)
    assert list(compare.VARIANTS) == ["timer", "thermostat", "thi_only", "coolherd",
                                      "coolherd_no_forecast", "coolherd_fixed_model"]
    assert set(m) == {("fixture", v) for v in compare.VARIANTS}
    assert m[("fixture", "timer")]["water_sprayed_l"] > 0

def test_report_is_labelled_and_states_targets_as_hypotheses(tmp_path):
    m = compare.run_matrix(SMALL, compare.VARIANTS, DEMO_SHED, days=2 / 24)
    p = tmp_path / "r.md"
    compare.write_report(m, {}, [], str(p))
    text = p.read_text()
    assert text.splitlines()[0] == "SIL: same C source on PC, shed simulated"
    assert "hypothesis" in text and re.search(r"\b(met|not met)\b", text)
    assert "measured" not in text.lower()          # the report may say "not a measurement", never "measured"
    for v in compare.VARIANTS: assert v in text


def test_mean_on_time_per_pulse_counts_rising_edges():
    assert compare.mean_on_samples([1, 1, 0, 1, 1, 1, 1, 0]) == 3.0
    assert compare.mean_on_samples([0, 0]) is None


def test_report_warns_that_thermostat_pulses_are_cut_short(tmp_path):
    m = compare.run_matrix(SMALL, compare.VARIANTS, DEMO_SHED, days=2 / 24)
    p = tmp_path / "r.md"
    compare.write_report(m, {}, [], str(p), on_time=("raichur_may", {"thermostat": 3.59, "timer": 6.0}))
    text = p.read_text()
    assert "hysteresis" in text and "3.6 samples" in text and "6.0 samples" in text
