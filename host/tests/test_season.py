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
