import pytest
from host.twin import weather as wx
from host.sil import season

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
