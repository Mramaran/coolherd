"""Double-precision psychrometrics for the twin. Independent of core/ and of host.coolherd_ffi."""
import math

P_KPA = 101.325
GAMMA = 0.000662 * P_KPA


def es(t):
    return 0.61094 * math.exp(17.625 * t / (t + 243.04))


def thi(t, rh):
    return (1.8 * t + 32.0) - (0.55 - 0.0055 * rh) * (1.8 * t - 26.0)


def tw(t, rh):
    rh = min(99.0, max(5.0, rh))
    return (t * math.atan(0.151977 * math.sqrt(rh + 8.313659)) + math.atan(t + rh)
            - math.atan(rh - 1.676331) + 0.00391838 * rh ** 1.5 * math.atan(0.023101 * rh)
            - 4.686035)


def w_from(t, rh):
    e = rh / 100.0 * es(t)
    return 0.622 * e / (P_KPA - e)


def rh_from(t, w):
    e = w * P_KPA / (0.622 + w)
    return min(100.0, 100.0 * e / es(t))


def tw_iter(t, rh, p_kpa):
    """Thermodynamic wet bulb at pressure p_kpa: e = es(Tw) - 0.000662*p*(t - Tw), by bisection."""
    e = rh / 100.0 * es(t)
    g = 0.000662 * p_kpa
    lo, hi = t - 60.0, t
    for _ in range(100):
        mid = 0.5 * (lo + hi)
        if es(mid) - g * (t - mid) - e > 0.0:
            hi = mid
        else:
            lo = mid
    return 0.5 * (lo + hi)
