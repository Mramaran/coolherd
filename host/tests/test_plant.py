import dataclasses, pytest
from host.twin import plant, psychro as py
from host.twin.sheds import CAL_SHED, DEMO_SHED
from host.twin.weather import Wx

BARE = dataclasses.replace(DEMO_SHED, n_cows=0, u_roof=0.0, q_inf=5.0, cv=0.0, q_fan=0.0,
                           m_fog=0.01, d0=1e-6, k_surf=0.0, k_mass=1.0)

def settle(p, wx, fan, fog, steps=720, t0=None):
    s = plant.Shed(p, wx.t_out if t0 is None else t0, wx.rh_out)
    tot = [0.0, 0.0, 0.0]
    for _ in range(steps):
        o = s.step(wx, fan, fog)
        tot = [a + b for a, b in zip(tot, (o.sprayed_kg, o.evap_kg, o.waste_kg))]
    return s, tot

def test_empty_shed_relaxes_to_outdoor_air():
    wx = Wx(35.0, 40.0, 0.0, 0.0)
    s, _ = settle(dataclasses.replace(BARE, m_fog=0.0), wx, False, False, t0=25.0)
    assert s.t_in == pytest.approx(35.0, abs=0.05) and s.rh_in == pytest.approx(40.0, abs=0.5)

def test_full_evaporation_matches_the_energy_balance():
    # steady state: dT = m_fog*HFG / (RHO*Q*CP) = 0.01*2.43e6 / (1.15*5*1006) = 4.20 K
    s, tot = settle(BARE, Wx(40.0, 10.0, 0.0, 0.0), False, True)
    assert 40.0 - s.t_in == pytest.approx(4.20, abs=0.05)
    assert tot[0] == pytest.approx(0.01 * 7200, rel=1e-6) and tot[2] == pytest.approx(0.0, abs=1e-6)

def test_water_is_conserved_and_air_never_supersaturates():
    p = dataclasses.replace(DEMO_SHED, m_fog=0.2, k_surf=0.002)
    s, tot = settle(p, Wx(33.0, 85.0, 300.0, 0.5), True, True)
    assert tot[0] == pytest.approx(tot[1] + tot[2], rel=1e-9)
    assert s.rh_in <= 100.0 and s.wet_kg >= 0.0 and tot[2] > tot[1]     # most of it is wasted

def test_cows_and_sun_warm_a_still_shed_and_fans_help():
    wx = Wx(35.0, 40.0, 800.0, 0.2)
    still, _ = settle(DEMO_SHED, wx, False, False)
    fanned, _ = settle(DEMO_SHED, wx, True, False)
    assert still.t_in > fanned.t_in > 35.0

def test_wet_surfaces_add_humidity_without_cooling():
    wx = Wx(36.6, 30.0, 600.0, 0.6)                                    # near-still air, the trial's milder day
    dry, _ = settle(CAL_SHED, wx, False, True)
    wet, _ = settle(dataclasses.replace(CAL_SHED, k_surf=0.002), wx, False, True)
    assert wet.rh_in > dry.rh_in + 1.0 and wet.t_in >= dry.t_in - 0.05
    assert py.thi(wet.t_in, wet.rh_in) > py.thi(dry.t_in, dry.rh_in)

def test_fogging_saturated_air_evaporates_nothing():
    s, tot = settle(BARE, Wx(30.0, 100.0, 0.0, 0.0), False, True, steps=60)
    assert tot[1] == pytest.approx(0.0, abs=1e-6)

def test_sensor_is_repeatable_lagged_and_integer():
    a, b = plant.Sensor(seed=7), plant.Sensor(seed=7)
    assert [a.read(30.0, 50.0) for _ in range(5)] == [b.read(30.0, 50.0) for _ in range(5)]
    s = plant.Sensor(seed=1, sd_t=0.0, sd_rh=0.0)
    s.read(30.0, 50.0, dt_s=1)
    t_c, rh_c = s.read(40.0, 50.0, dt_s=4)                              # one time constant
    assert isinstance(t_c, int) and 3600 <= t_c <= 3660                 # about 63 % of the step

def test_adjusted_thi_formula():
    # THI_M = 0.8*30 + 0.5*(30-14.3) + 46.4 = 78.25 ; v_cow = 0.5*2*0.5 + 1.5 = 2.0
    assert plant.thi_adj(30.0, 50.0, 2.0, True) == pytest.approx(4.51 + 78.25 - 1.992 * 2.0, abs=1e-6)

@pytest.mark.parametrize("t", [20.02, 20.03, 25.37, 30.0, 41.11])
def test_saturation_guard_survives_round_off(t):
    s, tot = settle(BARE, Wx(t, 100.0, 0.0, 0.0), False, True, steps=60)
    assert tot[1] == pytest.approx(0.0, abs=1e-6)
