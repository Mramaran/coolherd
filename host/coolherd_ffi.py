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


class Pred(ctypes.Structure):
    _fields_ = [("t2", ctypes.c_float), ("rh2", ctypes.c_float),
                ("thi2", ctypes.c_float), ("gain", ctypes.c_float)]


class LogRec(ctypes.Structure):
    _fields_ = [("thi_mean", ctypes.c_float), ("thi_max", ctypes.c_float),
                ("rh_mean", ctypes.c_float), ("fan_min", ctypes.c_uint8),
                ("fog_pulses", ctypes.c_uint8), ("fault", ctypes.c_uint8),
                ("written", ctypes.c_uint8)]


class Cmd(ctypes.Structure):
    _fields_ = [("time", ctypes.c_uint32), ("present", ctypes.c_uint16),
                ("thr_d", ctypes.c_int16 * 3), ("delta_d", ctypes.c_int16),
                ("src", ctypes.c_uint8), ("ctl", ctypes.c_uint8),
                ("learn", ctypes.c_uint8), ("persist", ctypes.c_uint8)]


class Msg(ctypes.Structure):
    _fields_ = [("sample", Sample), ("cmd", Cmd),
                ("ack_seq", ctypes.c_uint32), ("type", ctypes.c_uint8)]


class Stat(ctypes.Structure):
    _fields_ = [("fw", ctypes.c_char_p),
                ("boot", ctypes.c_uint32), ("wdt", ctypes.c_uint32), ("rej", ctypes.c_uint32),
                ("lo", ctypes.c_uint32), ("hi", ctypes.c_uint32), ("ack", ctypes.c_uint32),
                ("thr_d", ctypes.c_int16 * 3), ("delta_d", ctypes.c_int16),
                ("eps_c", ctypes.c_uint16), ("mu_c", ctypes.c_uint16),
                ("src", ctypes.c_char), ("ctl", ctypes.c_char),
                ("learn", ctypes.c_uint8), ("persist", ctypes.c_uint8), ("ts", ctypes.c_uint8)]


LINE_MAX = 160
OUT_MAX = 224
MSG_BAD, MSG_SAMPLE, MSG_CMD, MSG_ACK = range(4)
SRC_REAL, SRC_SIM, SRC_DEMO = range(3)
CMD_SRC = 1 << 0
CMD_CTL = 1 << 1
CMD_TIME = 1 << 2
CMD_THR = 1 << 3
CMD_DELTA = 1 << 4
CMD_RESET = 1 << 5
CMD_LEARN = 1 << 6
CMD_PERSIST = 1 << 7
CMD_SYNC = 1 << 8
CMD_FAULT = 1 << 9
CMD_HANG = 1 << 10

CTL_COOLHERD, CTL_TIMER, CTL_THERMO, CTL_THI = range(4)
WHY_NONE, WHY_FOGGING, WHY_BLOCKED, WHY_OFF_PHASE, WHY_PROBE, WHY_FAILSAFE, WHY_PRECOOL = range(7)
EVT_ZONE = 1 << 0
EVT_FOG_BLOCKED = 1 << 1
EVT_HEAT_SEVERE = 1 << 2
EVT_SENSOR_FAULT = 1 << 3
EVT_FAILSAFE_ON = 1 << 4
EVT_NIGHT_NO_RECOVERY = 1 << 5
EVT_YIELD_ADVISORY = 1 << 6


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
    lib.ctl_time_sync_reset.argtypes = [ctypes.c_void_p]
    lib.ctl_time_sync_reset.restype = None
    F = ctypes.c_float
    for name in ("psy_es",):
        getattr(lib, name).argtypes = [F]
        getattr(lib, name).restype = F
    for name in ("psy_thi", "psy_tw"):
        getattr(lib, name).argtypes = [F, F]
        getattr(lib, name).restype = F
    lib.logrec_pack.argtypes = [F, F, F, ctypes.c_uint8, ctypes.c_uint8, ctypes.c_uint8]
    lib.logrec_pack.restype = ctypes.c_uint32
    lib.logrec_unpack.argtypes = [ctypes.c_uint32, P(LogRec)]
    lib.logrec_unpack.restype = None
    lib.loghdr_pack.argtypes = [ctypes.c_uint32, ctypes.c_uint8, ctypes.c_uint8]
    lib.loghdr_pack.restype = ctypes.c_uint32
    lib.zone_next.argtypes = [ctypes.c_uint8, F, F, P(Config)]
    lib.zone_next.restype = ctypes.c_uint8
    lib.psy_predict.argtypes = [F, F, F, F, P(Pred)]
    lib.psy_predict.restype = None
    lib.proto_parse.argtypes = [ctypes.c_char_p, P(Msg)]
    lib.proto_parse.restype = ctypes.c_uint8
    lib.proto_format_tel.argtypes = [ctypes.c_char_p, ctypes.c_uint16, P(Sample), P(Out),
                                     ctypes.c_char, ctypes.c_char]
    lib.proto_format_tel.restype = ctypes.c_int
    lib.proto_format_evt.argtypes = [ctypes.c_char_p, ctypes.c_uint16, ctypes.c_uint32,
                                     ctypes.c_char, ctypes.c_char_p, ctypes.c_int16, ctypes.c_int16]
    lib.proto_format_evt.restype = ctypes.c_int
    lib.proto_format_log.argtypes = [ctypes.c_char_p, ctypes.c_uint16, ctypes.c_uint32,
                                     ctypes.c_uint32, P(ctypes.c_uint32), ctypes.c_uint8]
    lib.proto_format_log.restype = ctypes.c_int
    lib.proto_abi_size.argtypes = []
    lib.proto_abi_size.restype = ctypes.c_uint16
    lib.proto_format_stat.argtypes = [ctypes.c_char_p, ctypes.c_uint16, P(Stat)]
    lib.proto_format_stat.restype = ctypes.c_int
    lib.proto_format_evt_day.argtypes = [ctypes.c_char_p, ctypes.c_uint16, ctypes.c_uint32, ctypes.c_char,
                                         ctypes.c_char_p, ctypes.c_int16, ctypes.c_int16, ctypes.c_uint32]
    lib.proto_format_evt_day.restype = ctypes.c_int
    lib.proto_stat_size.argtypes = []
    lib.proto_stat_size.restype = ctypes.c_uint16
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

    def time_sync_reset(self):
        lib.ctl_time_sync_reset(self._state)

    def step(self, n: int, t: int, t_c: int, rh_c: int, valid: bool = True) -> Out:
        for name, v, lo, hi in (("n", n, 0, 0xFFFFFFFF), ("t", t, 0, 0xFFFFFFFF),
                                ("t_c", t_c, -32768, 32767), ("rh_c", rh_c, 0, 0xFFFF)):
            if not lo <= v <= hi:
                raise ValueError(f"{name}={v} does not fit ch_sample_t ({lo}..{hi})")
        s = Sample(n, t, t_c, rh_c, 1 if valid else 0)
        o = Out()
        lib.ctl_step(self._state, ctypes.byref(s), ctypes.byref(o))
        return _copy(o)
