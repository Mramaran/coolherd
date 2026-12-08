from host.sil import delta_choice
from host.twin.sheds import DEMO_SHED

SMALL = {"fixture": ("host/tests/fixtures/wx_small.csv", None)}      # None = start at the file's first hour


def test_post_hoc_report_is_labelled_and_never_says_measured(tmp_path):
    data = delta_choice.collect(SMALL, DEMO_SHED, days=2 / 24, sens_week="fixture", processes=1)
    p = tmp_path / "d.md"
    delta_choice.write_report(data, str(p))
    text = p.read_text()
    assert text.splitlines()[0] == "SIL: same C source on PC, shed simulated"
    assert "post-hoc" in text and "pre-registered" in text
    assert "measured" not in text.lower()
    for v in delta_choice.VARIANTS: assert v in text
    for label, _ in delta_choice.SENSITIVITY: assert label in text
    delta_choice.fig_bars(data, str(tmp_path / "a.png"))
    delta_choice.fig_pulses(data, str(tmp_path / "b.png"))
    delta_choice.fig_sensitivity(data, str(tmp_path / "c.png"))
    assert all((tmp_path / f).stat().st_size > 0 for f in ("a.png", "b.png", "c.png"))


def test_variants_pin_both_gates():
    from host.sil.compare import make_config
    new = make_config(delta_choice.VARIANTS["coolherd_1_1"])
    old = make_config(delta_choice.VARIANTS["coolherd_d2"])
    assert (new.delta_d, new.delta_max_d) == (10, 10)
    assert (old.delta_d, old.delta_max_d) == (20, 10)
