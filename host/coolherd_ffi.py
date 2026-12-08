"""ctypes binding to build/libcoolherd.so. Layouts mirror core/include/coolherd.h."""
import ctypes
from pathlib import Path

LIB_PATH = Path(__file__).resolve().parent.parent / "build" / "libcoolherd.so"


class Sample(ctypes.Structure):
    _fields_ = [("n", ctypes.c_uint32), ("t", ctypes.c_uint32),
                ("t_c", ctypes.c_int16), ("rh_c", ctypes.c_uint16),
                ("valid", ctypes.c_uint8)]


class Config(ctypes.Structure):
    _fields_ = [("ctl", ctypes.c_uint8), ("learn", ctypes.c_uint8),
                ("use_forecast", ctypes.c_uint8), ("reserved", ctypes.c_uint8),
                ("thr_d", ctypes.c_int16 * 3),
                ("hyst_d", ctypes.c_int16), ("delta_d", ctypes.c_int16),
                ("delta_max_d", ctypes.c_int16),
                ("eps0_c", ctypes.c_uint16), ("mu0_c", ctypes.c_uint16),
                ("severe_thih_d", ctypes.c_uint16),
                ("tz_offset_s", ctypes.c_int32)]


class Out(ctypes.Structure):
    _fields_ = [("n", ctypes.c_uint32), ("log_slot", ctypes.c_uint32),
                ("log_record", ctypes.c_uint32), ("advisory_day", ctypes.c_uint32),
                ("thi_d", ctypes.c_int16), ("tw_c", ctypes.c_int16),
                ("thp_d", ctypes.c_int16), ("fc_d", ctypes.c_int16),
                ("gain_d", ctypes.c_int16),
                ("eps_c", ctypes.c_uint16), ("mu_c", ctypes.c_uint16),
                ("events", ctypes.c_uint16), ("thih_today_d", ctypes.c_uint16),
                ("zone", ctypes.c_uint8), ("why", ctypes.c_uint8),
                ("fan", ctypes.c_uint8), ("fog", ctypes.c_uint8),
                ("fault", ctypes.c_uint8), ("alert", ctypes.c_uint8),
                ("log_ready", ctypes.c_uint8), ("reserved", ctypes.c_uint8)]


def _load():
    lib = ctypes.CDLL(str(LIB_PATH))
    P = ctypes.POINTER
    lib.ctl_config_default.argtypes = [P(Config)]
    lib.ctl_config_default.restype = None
    lib.ctl_state_size.argtypes = []
    lib.ctl_state_size.restype = ctypes.c_uint32
    lib.ctl_abi_sizes.argtypes = [P(ctypes.c_uint16)]
    lib.ctl_abi_sizes.restype = None
    lib.ctl_init.argtypes = [ctypes.c_void_p, P(Config)]
    lib.ctl_init.restype = None
    lib.ctl_set_config.argtypes = [ctypes.c_void_p, P(Config)]
    lib.ctl_set_config.restype = None
    lib.ctl_step.argtypes = [ctypes.c_void_p, P(Sample), P(Out)]
    lib.ctl_step.restype = None
    return lib


lib = _load()


def config_default() -> Config:
    c = Config()
    lib.ctl_config_default(ctypes.byref(c))
    return c


def _copy(struct):
    r = type(struct)()
    ctypes.memmove(ctypes.byref(r), ctypes.byref(struct), ctypes.sizeof(r))
    return r


class Controller:
    def __init__(self, cfg: "Config | None" = None):
        self._state = (ctypes.c_uint32 * (lib.ctl_state_size() // 4))()
        self.cfg = _copy(cfg) if cfg is not None else config_default()
        lib.ctl_init(self._state, ctypes.byref(self.cfg))

    def reset(self, cfg: "Config | None" = None):
        if cfg is not None:
            self.cfg = _copy(cfg)
        lib.ctl_init(self._state, ctypes.byref(self.cfg))

    def set_config(self, cfg: Config):
        self.cfg = _copy(cfg)
        lib.ctl_set_config(self._state, ctypes.byref(self.cfg))

    def step(self, n: int, t: int, t_c: int, rh_c: int, valid: bool = True) -> Out:
        s = Sample(n, t, t_c, rh_c, 1 if valid else 0)
        o = Out()
        lib.ctl_step(self._state, ctypes.byref(s), ctypes.byref(o))
        return _copy(o)
