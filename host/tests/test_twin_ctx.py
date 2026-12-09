import math, pytest
from host import coolherd_ffi as ch
from host.link import twin
from host.link.lines import parse_kv
from host.link.mqtt import topic
from host.sil import run as sil
from host.twin.sheds import DEMO_SHED
from host.twin.weather import load

WX = load("host/tests/fixtures/wx_small.csv")
ROW = sil.run(WX, DEMO_SHED, ch.config_default(), WX.start, 3 / 8640, 1)[-1]

def test_city_key():
    assert twin.city_key("data/weather/chennai_2022-05-01.csv") == "chennai"
    assert twin.city_key("/abs/raichur_2022-03-01_season.csv") == "raichur"
    assert twin.city_key("host/tests/fixtures/wx_small.csv") == "wx"
    for odd in ("Chennai_2022.csv", "2022_chennai.csv", "_x.csv", "weather.csv", "chen-nai_1.csv"):
        assert twin.city_key(odd) == "unknown", odd

def test_ctx_line_fields_and_scaling():
    line = twin.ctx_line("chennai", ROW, 360.0, 10, 123.44, 5.66)
    assert line == f"city=chennai;t={ROW.t};n={ROW.n};x=360;dm=10;wl=1234;ww=57"
    assert parse_kv(line)["city"] == "chennai"

def test_ctx_line_speed_is_a_non_negative_integer():                          # Review Focus 5
    assert ";x=0;" in twin.ctx_line("wx", ROW, 0.0, 10, 0, 0)
    assert ";x=2;" in twin.ctx_line("wx", ROW, 1.5, 10, 0, 0)
    assert ";x=0;" in twin.ctx_line("wx", ROW, -3.0, 10, 0, 0)

def test_ctx_line_refuses_bad_values():
    for bad in (dict(city="Chennai"), dict(sprayed_l=-0.1), dict(wasted_l=math.nan), dict(sprayed_l=math.inf)):
        args = dict(city="wx", row=ROW, speed=1.0, dm_d=10, sprayed_l=0.0, wasted_l=0.0) | bad
        with pytest.raises(ValueError): twin.ctx_line(**args)

def test_ctx_is_a_topic():
    assert topic("u1", "ctx") == "u1/ch/ctx"

def test_measured_speed_from_step_completion_times():
    assert twin.measured_speed([i * 0.1 for i in range(30)]) == 100
    assert twin.measured_speed([i * 10.0 for i in range(30)]) == 1
    assert twin.measured_speed([i * 0.1 for i in range(9)]) is None
    assert twin.measured_speed([5.0] * 30) is None
