"""Comparison metrics for a SIL trace. SIL: same C source on PC, shed simulated."""
from host.sil.run import Row

RATINGS = {"fog_l_per_h": 110.0, "pump_kw": 0.084, "fan_kw": 0.90}

_SAMPLES_PER_DAY = 8640
_SAMPLE_H = 10 / 3600
_LOOK_AHEAD = 12


def summarise(rows: list[Row], delta: float = 2.0, ratings: dict = RATINGS) -> dict[str, float]:
    """Metrics per day (sample = 10 s, days = len(rows) / 8640).

    A pulse starts at k when fog[k] == 1 and (k == 0 or fog[k-1] == 0). The effect window is
    samples k+1..k+12, truncated at the end of the run; a pulse with no sample after it is
    still counted in `pulses` but skipped for `ineffective_pulses` and `pred_abs_err`.
    """
    if not rows:
        raise ValueError("summarise: empty trace")
    days = len(rows) / _SAMPLES_PER_DAY

    def hours_where(pred) -> float:
        return sum(1 for r in rows if pred(r)) * _SAMPLE_H / days

    def load(values) -> float:
        return sum(max(v - 72.0, 0.0) for v in values) * _SAMPLE_H / days

    pulses = ineffective = 0
    errs: list[float] = []
    for k, r in enumerate(rows):
        if r.fog != 1 or (k > 0 and rows[k - 1].fog == 1):
            continue
        pulses += 1
        window = rows[k + 1:k + 1 + _LOOK_AHEAD]
        if not window:
            continue
        low = min(w.thi_d for w in window)
        if r.thi_d - low < delta * 10:
            ineffective += 1
        errs.append(abs(r.thp_d - low) / 10)

    fog_h = sum(1 for r in rows if r.fog) * _SAMPLE_H
    fan_h = sum(1 for r in rows if r.fan) * _SAMPLE_H
    return {
        "days": float(days),
        "heat_load": float(load(r.thi_d / 10 for r in rows)),
        "hours_above_72": float(hours_where(lambda r: r.thi_d / 10 > 72)),
        "hours_above_78": float(hours_where(lambda r: r.thi_d / 10 > 78)),
        "hours_above_84": float(hours_where(lambda r: r.thi_d / 10 > 84)),
        "heat_load_adj": float(load(r.thi_adj for r in rows)),
        "water_sprayed_l": float(fog_h * ratings["fog_l_per_h"] / days),
        "water_wasted_l": float(sum(r.waste_kg for r in rows) / days),
        "fan_kwh": float(fan_h * ratings["fan_kw"] / days),
        "pump_kwh": float(fog_h * ratings["pump_kw"] / days),
        "pulses": float(pulses / days),
        "ineffective_pulses": float(ineffective / days),
        "hours_rh_above_90": float(hours_where(lambda r: r.rh_c > 9000)),
        "pred_abs_err": float(sum(errs) / len(errs)) if errs else 0.0,
    }
