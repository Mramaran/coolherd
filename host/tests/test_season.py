import inspect
import os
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

def fake(cw, tw, thw, qw, ch_heat=100.0, base_heat=100.0, n=3, ch_h78=0.0):
    return {("x", "coolherd"): [day(cw, ch_heat, ch_h78)] * n, ("x", "timer"): [day(tw, base_heat)] * n,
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


def test_report_states_cooling_cost_from_data(tmp_path):
    p = tmp_path / "s.md"
    season.write_season_report(fake(5, 20, 30, 40, ch_heat=101.0, ch_h78=2.0), {"x": 30.0}, str(p))
    text = p.read_text()
    assert ("CoolHerd cools slightly less than the best baseline: its season heat_load_adj is above the best "
            "baseline in 1 of 1 cities (1.0 % to 1.0 %), with 6 to 6 extra hours above THI 78 over the season "
            "in those cities. The verdict rule accepts up to 2 %.") in text
    assert "measured" not in text.lower()

def test_report_cooling_cost_when_not_above(tmp_path):
    p = tmp_path / "s.md"
    season.write_season_report(fake(5, 20, 30, 40), {"x": 30.0}, str(p))
    assert "In none of 1 cities" in p.read_text()

def test_report_pins_gate_and_shipped_default_note(tmp_path):
    p = tmp_path / "s.md"
    season.write_season_report(fake(5, 20, 30, 40), {"x": 30.0}, str(p))
    text = p.read_text()
    assert "`delta_d` = 20, `delta_max_d` = 10" in text and "not run at that setting" in text
    assert "Δ = 2.0 THI points in zone 2, 1.0 in zone 3" in text

def test_report_markdown_is_well_formed(tmp_path):
    p = tmp_path / "s.md"
    season.write_season_report(fake(5, 20, 30, 40), {"x": 30.0}, str(p))
    lines = p.read_text().splitlines()
    ctl = next(l for l in lines if l.startswith("- Controllers:"))
    assert ctl.count("(") == ctl.count(")")
    i = next(k for k, l in enumerate(lines) if l.startswith("- `fig_season_rh.png`"))
    assert lines[i + 1] == ""                      # the RH sentence is its own paragraph, not part of the bullet

def test_report_states_timer_overspray_and_rh_relation(tmp_path):
    p = tmp_path / "s.md"
    season.write_season_report(fake(25, 20, 30, 40), {"x": 30.0}, str(p))
    text = p.read_text()
    assert "On some days CoolHerd sprays more than the timer" in text and "-5.0 L (x)" in text
    assert "Too few cities" in text

def test_rh_relation_sentence_monotone():
    r = {}
    for i, k in enumerate("abcd"):
        for v, w in (("coolherd", 10 + 5 * i), ("timer", 50), ("thermostat", 50), ("thi_only", 50)):
            r[(k, v)] = [day(w, 100.0)] * 2
    s = season.rh_relation_sentence(r, {"a": 20.0, "b": 30.0, "c": 40.0, "d": 50.0}, list("abcd"))
    assert "is monotone" in s and "-1.00" in s and "driest city (a, 20 % RH) saves 80 %" in s

def test_savings_pairs_days_strictly():
    r = fake(5, 20, 30, 40)
    r[("x", "timer")] = r[("x", "timer")][:2]
    with pytest.raises(ValueError):
        season.savings(r, "x")

def test_every_season_city_file_is_documented_and_covers_the_season():
    readme = open("data/weather/README.md", encoding="utf-8").read()
    for c in season.SEASON_CITIES:
        path = season.season_path(c)
        assert os.path.basename(path) in readme and os.path.exists(path)
        w = wx.load(path)
        wx.check_season_coverage(w, compare.week_start(w, season.SEASON_START), season.SEASON_DAYS, path)

def test_figure_notes_say_twin_not_accepted(tmp_path, monkeypatch):
    notes = []
    from host.sil import plots
    orig = plots.save
    monkeypatch.setattr(plots, "save", lambda fig, path: (notes.extend(t.get_text() for t in fig.texts),
                                                           orig(fig, path)))
    r = fake(5, 20, 30, 40)
    season.fig_savings(r, str(tmp_path / "a.png"))
    season.fig_rh(r, {"x": 30.0}, str(tmp_path / "b.png"))
    assert notes.count("twin not accepted; model result") == 2


# ---------------------------------------------------------------- post-hoc Δ = 1 / 1 season study

from host.sil import season_delta1 as sd1

def test_simulate_city_runs_the_post_hoc_gate_and_rejects_unknown_variants():
    daily = season.simulate_city("host/tests/fixtures/wx_small.csv", None, "coolherd_1_1", DEMO_SHED, 2 / 24)
    assert len(daily) == 1
    with pytest.raises(KeyError, match="nope"):
        season.simulate_city("host/tests/fixtures/wx_small.csv", None, "nope", DEMO_SHED, 2 / 24)

def two_gates(w2, w1, heat2=100.0, heat1=100.0):
    r = {k: v for k, v in fake(w2, 20, 30, 40, ch_heat=heat2).items() if k[1] != "coolherd"}
    r[("x", "coolherd_d2")] = [day(w2, heat2)] * 3
    r[("x", "coolherd_1_1")] = [day(w1, heat1)] * 3
    return r

def test_as_coolherd_picks_one_gate_and_keeps_baselines():
    m = sd1.as_coolherd(two_gates(5, 8), "coolherd_1_1")
    assert set(m) == {("x", v) for v in season.SEASON_CONTROLLERS}
    assert season.season_totals(m[("x", "coolherd")])["water_l"] == 24

def test_comparison_lines_show_both_gates_per_city():
    text = "\n".join(sd1.comparison_lines(two_gates(5, 8, heat1=103.0), ["x"]))
    assert "| x | 15 | 24 | +60 % | 100.0 / 103.0 |" in text
    assert "saves / does not save" in text
    assert "passes the water rule in 0 of 1 cities at Δ = 1 / 1 and 1 of 1 at Δ = 2" in text

def test_post_hoc_report_is_labelled_and_never_claims_pre_registration(tmp_path):
    p = tmp_path / "d1.md"
    sd1.write_report(two_gates(5, 8), {"x": 30.0}, str(p))
    text = p.read_text()
    assert text.splitlines()[0] == "SIL: same C source on PC, shed simulated"
    assert "post hoc" in text.splitlines()[2] and "**Post hoc:**" in text
    assert "`delta_d` = 10, `delta_max_d` = 10" in text and "pinned by" not in text
    assert "## Δ = 1 / 1 against the pre-registered Δ = 2" in text
    assert "fig_season_delta1_savings.png" in text and "measured" not in text.lower()
