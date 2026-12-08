"""Shed parameter sets, from the spec's table (section 3.2, "Parameters")."""
import dataclasses
import json

from host.twin.plant import ShedParams

CAL_SHED = ShedParams(
    n_cows=8, mass_kg=375.0, milk_kg_d=8.0,
    volume_m3=144.0, roof_m2=55.0,
    u_roof=6.0, alpha=0.65, h_o=20.0,
    q_inf=0.5, cv=0.3, a_open=14.0,
    q_fan=0.0,
    m_fog=66.0 / 3600.0,
    d0=65e-6, t_res=6.0,
    k_surf=0.0, k_mass=3.0,
)

DEMO_SHED = ShedParams(
    n_cows=20, mass_kg=400.0, milk_kg_d=10.0,
    volume_m3=350.0, roof_m2=110.0,
    u_roof=6.0, alpha=0.65, h_o=20.0,
    q_inf=1.0, cv=0.3, a_open=30.0,
    q_fan=10.0,
    m_fog=110.0 / 3600.0,
    d0=65e-6, t_res=6.0,
    k_surf=0.0, k_mass=3.0,
)


def with_fit(p: ShedParams, path: str = "host/twin/calibration.json") -> ShedParams:
    """Replace k_surf and k_mass with the calibrated values; raises FileNotFoundError if not calibrated yet."""
    with open(path, encoding="utf-8") as f:
        fit = json.load(f)
    k_surf, k_mass = float(fit["k_surf"]), float(fit["k_mass"])
    if not (k_surf >= 0.0) or not (k_mass > 0.0):
        raise ValueError(f"{path}: need k_surf >= 0 and k_mass > 0, got k_surf={k_surf}, k_mass={k_mass}")
    return dataclasses.replace(p, k_surf=k_surf, k_mass=k_mass)
