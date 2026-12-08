import dataclasses, pytest
from host.sil import metrics
from host.sil.run import Row

BASE = Row(n=0, t=0, t_out=30, rh_out=50, wind=1, t_in=30, rh_in=50, t_c=3000, rh_c=5000,
           thi_d=700, thp_d=700, fc_d=700, gain_d=0, eps_c=50, mu_c=100, zone=0, fan=0, fog=0,
           why=0, events=0, sprayed_kg=0.0, evap_kg=0.0, waste_kg=0.0, thi_adj=70.0)

def day(**first_hour):
    rows = [dataclasses.replace(BASE, n=k, t=10 * k) for k in range(8640)]
    for k in range(360): rows[k] = dataclasses.replace(rows[k], **first_hour)
    return rows

def test_heat_load_and_hours():
    m = metrics.summarise(day(thi_d=740, thi_adj=75.0))
    assert m["days"] == 1.0 and m["heat_load"] == pytest.approx(2.0) and m["heat_load_adj"] == pytest.approx(3.0)
    assert (m["hours_above_72"], m["hours_above_78"]) == (pytest.approx(1.0), 0.0)

def test_water_and_energy_are_on_time_times_rating():
    m = metrics.summarise(day(fan=1, fog=1, waste_kg=0.01))
    assert m["fan_kwh"] == pytest.approx(0.90) and m["pump_kwh"] == pytest.approx(0.084)
    assert m["water_sprayed_l"] == pytest.approx(110.0) and m["water_wasted_l"] == pytest.approx(3.6)

def test_pulses_and_their_effect():
    rows = day()
    for start, low in ((100, 790), (200, 770)):                 # drops of 1.0 and 3.0 THI
        for k in range(start, start + 13): rows[k] = dataclasses.replace(rows[k], thi_d=800)
        for k in range(start, start + 6): rows[k] = dataclasses.replace(rows[k], fog=1, thp_d=775)
        rows[start + 8] = dataclasses.replace(rows[start + 8], thi_d=low)
    m = metrics.summarise(rows)
    assert (m["pulses"], m["ineffective_pulses"]) == (2.0, 1.0)
    assert m["pred_abs_err"] == pytest.approx((1.5 + 0.5) / 2)

def test_no_pulses_and_humidity_hours():
    m = metrics.summarise(day(rh_c=9100))
    assert m["pred_abs_err"] == 0.0 and m["hours_rh_above_90"] == pytest.approx(1.0)
