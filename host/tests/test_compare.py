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
