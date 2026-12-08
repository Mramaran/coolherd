import dataclasses, pytest
from host.twin import calibrate as cal
from host.sil import plots
from host.tests.test_metrics import BASE

def rows_for(t_out, rh_out, t_in, rh_in):
    start = 1651343400                                           # 00:00 IST
    return [dataclasses.replace(BASE, n=k, t=start + 10 * k, t_out=t_out, rh_out=rh_out,
                                t_in=t_in, rh_in=rh_in) for k in range(8640)]

def test_afternoon_means_use_the_papers_three_quantities():
    d = cal.afternoon(rows_for(39.8, 19.0, 30.6, 66.0))          # the trial's best case
    assert len(d) == 1
    assert d[0]["cooling"] == pytest.approx(9.2) and d[0]["rh_rise"] == pytest.approx(47.0)
    assert d[0]["thi_drop"] == pytest.approx(1.67, abs=0.01)     # just outside the published 1.5

def test_score_counts_days_inside_all_three_ranges():
    inside = {"cooling": 5.0, "rh_rise": 30.0, "thi_drop": 1.0}
    outside = {"cooling": 5.0, "rh_rise": 30.0, "thi_drop": 2.7}  # one range-width above
    assert cal.score([inside, inside]) == (2, 0.0)
    n, dist = cal.score([inside, outside])
    assert n == 1 and dist == pytest.approx(1.0)

def test_fog_schedule_is_local_time_and_duty():
    s = cal.fog_schedule(0.5); ten = 1651343400 + 10 * 3600
    assert s(ten - 10) == (False, False) and s(ten) == (False, True)
    assert s(ten + 110) == (False, True) and s(ten + 120) == (False, False)
    assert s(1651343400 + 17 * 3600) == (False, False)

def test_every_figure_carries_the_label(tmp_path):
    fig, _ = plots.labelled("x")
    assert any(t.get_text() == plots.LABEL for t in fig.texts)
    plots.save(fig, str(tmp_path / "f.png")); assert (tmp_path / "f.png").stat().st_size > 0
