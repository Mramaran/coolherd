"""Shed twin: air temperature, humidity ratio and water on wet surfaces (spec 3.2, "Plant model in the twin").

Written independently of core/ and of host.coolherd_ffi; it never calls the controller's prediction.
SI units throughout; explicit Euler in 1-second sub-steps.
"""
import math
import random
from dataclasses import dataclass

from host.twin import psychro
from host.twin.weather import Wx

RHO = 1.15        # kg/m3 air
CP = 1006.0       # J/(kg K)
HFG = 2.43e6      # J/kg
K_AIR = 0.026     # W/(m K)
RHO_W = 1000.0    # kg/m3 water
K0 = 8.0 * K_AIR / (RHO_W * HFG)   # m2/(s K), d2-law evaporation constant


@dataclass(frozen=True)
class ShedParams:
    n_cows: int
    mass_kg: float
    milk_kg_d: float
    volume_m3: float
    roof_m2: float
    u_roof: float
    alpha: float
    h_o: float
    q_inf: float
    cv: float
    a_open: float
    q_fan: float
    m_fog: float            # kg/s while spraying
    d0: float               # m
    t_res: float            # s
    k_surf: float
    k_mass: float
    wind_factor: float = 0.5


@dataclass(frozen=True)
class StepOut:
    sprayed_kg: float
    evap_kg: float
    waste_kg: float


def _f_evap(p: ShedParams, t_in: float, rh_in: float, saturated: bool) -> float:
    # Stull's fit caps RH at 99, so at saturation it leaves a spurious wet-bulb depression; saturated air evaporates nothing.
    # Saturation is judged on w (the clamp's own quantity): RH recomputed from w_sat can round to 99.99999999999999.
    if saturated:
        return 0.0
    d_in = max(0.0, t_in - psychro.tw(t_in, rh_in))
    if d_in <= 0.0:
        return 0.0
    t_life = p.d0 * p.d0 / (K0 * d_in)
    return 1.0 - (1.0 - min(1.0, p.t_res / t_life)) ** 1.5


class Shed:
    def __init__(self, p: ShedParams, t0: float, rh0: float):
        self.p = p
        self.t_in = float(t0)
        self.w_in = psychro.w_from(t0, rh0)
        self.wet_kg = 0.0

    @property
    def rh_in(self) -> float:
        return psychro.rh_from(self.t_in, self.w_in)

    def step(self, wx: Wx, fan: bool, fog: bool, dt_s: int = 10) -> StepOut:
        p = self.p
        q = p.q_inf + p.cv * p.a_open * (wx.wind * p.wind_factor) + (p.q_fan if fan else 0.0)
        m_air = RHO * q
        n_hpu = p.n_cows * (5.6 * p.mass_kg ** 0.75 + 22.0 * p.milk_kg_d) / 1000.0
        w_out = psychro.w_from(wx.t_out, wx.rh_out)
        t_sa = wx.t_out + p.alpha * wx.g / p.h_o
        m_spray = p.m_fog if fog else 0.0
        sprayed = evap = waste = 0.0
        for _ in range(int(dt_s)):
            t_in, w_in, wet = self.t_in, self.w_in, self.wet_kg
            rh_in = psychro.rh_from(t_in, w_in)
            base = 1000.0 + 4.0 * (20.0 - t_in)
            phi_tot = n_hpu * base
            phi_s = max(0.0, n_hpu * (0.8 * base - 0.38 * t_in * t_in))
            phi_l = phi_tot - phi_s          # >= 0 whenever base > 0, i.e. T_in < 270 degC
            q_roof = p.u_roof * p.roof_m2 * (t_sa - t_in)
            saturated = w_in >= psychro.w_from(t_in, 100.0) * (1.0 - 1e-12)
            m_evap = m_spray * _f_evap(p, t_in, rh_in, saturated) if m_spray > 0.0 else 0.0
            m_waste = m_spray - m_evap
            m_surf = min(p.k_surf * wet * (1.0 - rh_in / 100.0), wet)   # dt = 1 s
            dt = (m_air * CP * (wx.t_out - t_in) + phi_s + q_roof - m_evap * HFG) / (
                RHO * p.volume_m3 * CP * p.k_mass)
            dw = (m_air * (w_out - w_in) + phi_l / HFG + m_evap + m_surf) / (RHO * p.volume_m3)
            self.t_in = t_in + dt
            self.w_in = min(w_in + dw, psychro.w_from(self.t_in, 100.0))
            self.wet_kg = max(0.0, wet + m_waste - m_surf)
            sprayed += m_spray
            evap += m_evap
            waste += m_waste
        return StepOut(sprayed, evap, waste)


class Sensor:
    """HS4001 stand-in: first-order lag, seeded Gaussian noise, integers x100."""

    def __init__(self, seed: int, lag_s: float = 4.0, sd_t: float = 0.1, sd_rh: float = 0.5):
        self._rng = random.Random(seed)
        self.lag_s = lag_s
        self.sd_t = sd_t
        self.sd_rh = sd_rh
        self._t = None
        self._rh = None

    def read(self, t_in: float, rh_in: float, dt_s: int = 10) -> tuple[int, int]:
        if self._t is None:
            self._t, self._rh = float(t_in), float(rh_in)
        else:
            k = 1.0 - math.exp(-dt_s / self.lag_s)
            self._t += (t_in - self._t) * k
            self._rh += (rh_in - self._rh) * k
        n_t = self._rng.gauss(0.0, self.sd_t)
        n_rh = self._rng.gauss(0.0, self.sd_rh)
        t = self._t + n_t
        rh = min(100.0, max(0.0, self._rh + n_rh))
        return int(round(t * 100.0)), int(round(rh * 100.0))


def thi_adj(t: float, rh: float, wind_10m: float, fan: bool, wind_factor: float = 0.5) -> float:
    """Mader, Davis & Brown-Brandl (2006) wind- and sun-adjusted THI; G_cow = 0 under the roof."""
    thi_m = 0.8 * t + (rh / 100.0) * (t - 14.3) + 46.4
    v_cow = 0.5 * wind_10m * wind_factor + (1.5 if fan else 0.0)
    return 4.51 + thi_m - 1.992 * v_cow + 0.0068 * 0.0
