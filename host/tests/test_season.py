import inspect
import pytest
from host.twin import weather as wx
from host.sil import season, run as sil_run, compare
from host.twin.sheds import DEMO_SHED

SMALL = {"fixture": ("host/tests/fixtures/wx_small.csv", None)}

def test_pick_place_requires_state_match():
    res = [{"latitude": 1.0, "longitude": 2.0, "country_code": "IN", "admin1": "Bihar"},
           {"latitude": 22.55, "longitude": 72.95, "country_code": "IN", "admin1": "Gujarat"}]
    assert wx.pick_place(res, "Gujarat") == (22.55, 72.95)
    with pytest.raises(wx.WeatherError, match="Kerala"):
        wx.pick_place(res, "Kerala")

def test_check_season_coverage_rejects_short_file():
    w = wx.load("host/tests/fixtures/wx_small.csv")          # 3 hourly rows
    wx.check_season_coverage(w, w.start, 0, "x.csv")
    with pytest.raises(wx.WeatherError, match="x.csv"):
        wx.check_season_coverage(w, w.start, 1, "x.csv")

def test_city_table_matches_spec():
    assert [c.key for c in season.SEASON_CITIES] == ["bikaner", "ludhiana", "karnal", "anand", "mathura",
                                                    "bhopal", "nagpur", "guntur", "raichur", "chennai"]
    fixed = {c.key: (c.lat, c.lon) for c in season.SEASON_CITIES if c.lat is not None}
    assert fixed == {"raichur": (16.2012, 77.3245), "chennai": (13.08, 80.27)}
    assert season.SEASON_DAYS == 122 and season.HEAT_TOLERANCE == 0.02


def test_iter_run_is_a_generator_and_matches_run():
    w = wx.load("host/tests/fixtures/wx_small.csv")
    it = sil_run.iter_run(w, DEMO_SHED, compare.make_config(compare.VARIANTS["coolherd"]), w.start, 1 / 24, 1)
    assert inspect.isgenerator(it)
    assert list(it) == sil_run.run(w, DEMO_SHED, compare.make_config(compare.VARIANTS["coolherd"]),
                                   w.start, 1 / 24, 1)

def test_simulate_city_returns_one_summary_per_day():
    daily = season.simulate_city("host/tests/fixtures/wx_small.csv", None, "timer", DEMO_SHED, 2 / 24)
    assert len(daily) == 1 and daily[0]["days"] == pytest.approx(2 / 24)

def test_run_season_covers_every_controller():
    r = season.run_season(SMALL, season.SEASON_CONTROLLERS, DEMO_SHED, 2 / 24)
    assert set(r) == {("fixture", v) for v in season.SEASON_CONTROLLERS}


def day(water, heat, h78=0.0, wasted=0.0):
    return {"days": 1.0, "water_sprayed_l": water, "water_wasted_l": wasted,
            "heat_load_adj": heat, "hours_above_78": h78}

def fake(cw, tw, thw, qw, ch_heat=100.0, base_heat=100.0, n=3):
    return {("x", "coolherd"): [day(cw, ch_heat)] * n, ("x", "timer"): [day(tw, base_heat)] * n,
            ("x", "thermostat"): [day(thw, base_heat)] * n, ("x", "thi_only"): [day(qw, base_heat)] * n}

def test_season_totals_sum_water_and_average_heat():
    t = season.season_totals([day(10, 100), day(20, 200)])
    assert t["water_l"] == 30 and t["heat_load_adj"] == 150 and t["days"] == 2

def test_savings_percent_is_none_when_baseline_sprays_nothing():
    s = season.savings(fake(5, 20, 0, 40), "x")
    assert s["thermostat"]["percent"] is None and s["thermostat"]["litres"] == -15
    assert s["thi_only"]["percent"] == pytest.approx(87.5) and s["thi_only"]["daily_median"] == 35

def test_verdict_passes_within_tolerance_and_fails_beyond_it():
    assert season.verdict(fake(5, 20, 30, 40, ch_heat=101.9), "x")[0] is True
    ok, why = season.verdict(fake(5, 20, 30, 40, ch_heat=103.0), "x")
    assert ok is False and "heat" in why

def test_verdict_fails_when_a_baseline_uses_less_water():
    ok, why = season.verdict(fake(25, 20, 30, 40), "x")
    assert ok is False and "timer" in why

def test_report_names_failing_cities_and_is_labelled(tmp_path):
    p = tmp_path / "s.md"
    season.write_season_report(fake(25, 20, 30, 40), {"x": 30.0}, str(p))
    text = p.read_text()
    assert text.splitlines()[0] == "SIL: same C source on PC, shed simulated"
    assert "not accepted" in text and "measured" not in text.lower()
    fails = text.split("## Where the claim fails")[1]
    assert "x" in fails and "timer" in fails

def test_report_states_all_cities_pass_when_none_fail(tmp_path):
    p = tmp_path / "s.md"
    season.write_season_report(fake(5, 20, 30, 40), {"x": 30.0}, str(p))
    assert "CoolHerd saved water in all 1 cities under the rule above." in p.read_text()

def test_figures_write_files(tmp_path):
    r = fake(5, 20, 30, 40)
    season.fig_savings(r, str(tmp_path / "a.png"))
    season.fig_rh(r, {"x": 30.0}, str(tmp_path / "b.png"))
    assert (tmp_path / "a.png").exists() and (tmp_path / "b.png").exists()
