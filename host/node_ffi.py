"""ctypes binding for core/ring.c and core/node.c (Plan 2)."""
import ctypes

from host import coolherd_ffi as ch
from host.link.flash import Flash

lib = ch.lib
P = ctypes.POINTER
BLANK = 0xFFFFFFFF
RECS = 14

IS_BLANK = ctypes.CFUNCTYPE(ctypes.c_int, ctypes.c_void_p, ctypes.c_uint8, ctypes.c_uint8)
READ_WORD = ctypes.CFUNCTYPE(ctypes.c_int, ctypes.c_void_p, ctypes.c_uint8, ctypes.c_uint8, P(ctypes.c_uint32))
PROG_WORD = ctypes.CFUNCTYPE(ctypes.c_int, ctypes.c_void_p, ctypes.c_uint8, ctypes.c_uint8, ctypes.c_uint32)
ERASE_BLOCK = ctypes.CFUNCTYPE(ctypes.c_int, ctypes.c_void_p, ctypes.c_uint8)


class Store(ctypes.Structure):
    _fields_ = [("ctx", ctypes.c_void_p), ("is_blank", IS_BLANK), ("read_word", READ_WORD),
                ("prog_word", PROG_WORD), ("erase_block", ERASE_BLOCK)]


class RingT(ctypes.Structure):
    _fields_ = [("st", P(Store)), ("top", ctypes.c_uint32), ("lo", ctypes.c_uint32), ("hi", ctypes.c_uint32),
                ("last_slot", ctypes.c_uint32), ("open", ctypes.c_uint8), ("count", ctypes.c_uint8),
                ("synced", ctypes.c_uint8), ("sim", ctypes.c_uint8)]


lib.ring_init.argtypes = [P(RingT), P(Store)]
lib.ring_init.restype = None
lib.ring_append.argtypes = [P(RingT), ctypes.c_uint32, ctypes.c_uint32, ctypes.c_uint8, ctypes.c_uint8]
lib.ring_append.restype = ctypes.c_int
lib.ring_close.argtypes = [P(RingT)]
lib.ring_close.restype = None
lib.ring_read.argtypes = [P(RingT), ctypes.c_uint32, P(ctypes.c_uint32), P(ctypes.c_uint32)]
lib.ring_read.restype = ctypes.c_int


def make_store(flash: Flash) -> tuple[Store, tuple]:
    """A ch_store_t whose callbacks call the Flash object. Keep the returned tuple alive with the store."""
    def is_blank(_ctx, b, w):
        try:
            return 1 if flash.is_blank(b, w) else 0
        except IndexError:
            return -1

    def read_word(_ctx, b, w, out):
        try:
            out[0] = flash.read(b, w)
            return 0
        except IndexError:
            return -1

    def prog_word(_ctx, b, w, v):
        try:
            return 0 if flash.prog(b, w, v) else -1
        except IndexError:
            return -1

    def erase_block(_ctx, b):
        try:
            flash.erase(b)
            return 0
        except IndexError:
            return -1

    cbs = (IS_BLANK(is_blank), READ_WORD(read_word), PROG_WORD(prog_word), ERASE_BLOCK(erase_block))
    return Store(None, *cbs), cbs


class Ring:
    def __init__(self, flash: Flash):
        self.flash = flash
        self._store, self._cbs = make_store(flash)
        self._r = RingT()
        lib.ring_init(ctypes.byref(self._r), ctypes.byref(self._store))

    @property
    def lo(self) -> int: return self._r.lo

    @property
    def hi(self) -> int: return self._r.hi

    @property
    def top(self) -> int: return self._r.top

    def append(self, slot: int, rec: int, synced: int, sim: int) -> int:
        return lib.ring_append(ctypes.byref(self._r), slot, rec, synced, sim)

    def close(self) -> None:
        lib.ring_close(ctypes.byref(self._r))

    def read(self, seq: int) -> "tuple[int, list[int]] | None":
        hdr = ctypes.c_uint32()
        rec = (ctypes.c_uint32 * RECS)()
        if lib.ring_read(ctypes.byref(self._r), seq, ctypes.byref(hdr), rec) != 0:
            return None
        return hdr.value, list(rec)


# ------------------------------------------------------------------ node.c

TOPICS = ("tel", "evt", "log", "stat", "lwt")
PAT_FOG_REFUSED, PAT_ALERT, PAT_FAILSAFE = 1, 2, 4
RESET_POWER, RESET_WDT = 0, 1

PUBLISH = ctypes.CFUNCTYPE(ctypes.c_int, ctypes.c_void_p, ctypes.c_uint8, ctypes.c_char_p, ctypes.c_uint8)
READ_REAL = ctypes.CFUNCTYPE(ctypes.c_int, ctypes.c_void_p, P(ctypes.c_int16), P(ctypes.c_uint16))
SET_OUTPUTS = ctypes.CFUNCTYPE(None, ctypes.c_void_p, ctypes.c_uint8, ctypes.c_uint8, ctypes.c_uint8)
HANG = ctypes.CFUNCTYPE(None, ctypes.c_void_p)


class Boot(ctypes.Structure):
    _fields_ = [("boot_count", ctypes.c_uint32), ("wdt_count", ctypes.c_uint32), ("reset_cause", ctypes.c_uint8)]


class NodeIO(ctypes.Structure):
    _fields_ = [("ctx", ctypes.c_void_p), ("publish", PUBLISH), ("read_real", READ_REAL),
                ("set_outputs", SET_OUTPUTS), ("hang", HANG), ("store", Store), ("fw", ctypes.c_char_p)]


lib.node_size.argtypes = []
lib.node_size.restype = ctypes.c_uint32
lib.node_init.argtypes = [ctypes.c_void_p, P(NodeIO), P(Boot), ctypes.c_uint32]
lib.node_init.restype = None
lib.node_on_connect.argtypes = [ctypes.c_void_p, ctypes.c_uint32]
lib.node_on_connect.restype = None
lib.node_on_disconnect.argtypes = [ctypes.c_void_p]
lib.node_on_disconnect.restype = None
lib.node_on_line.argtypes = [ctypes.c_void_p, ctypes.c_char_p, ctypes.c_uint32]
lib.node_on_line.restype = None
lib.node_tick.argtypes = [ctypes.c_void_p, ctypes.c_uint32]
lib.node_tick.restype = None

_M32 = 0xFFFFFFFF


class Node:
    """node.c with a Flash model, a list of published lines and the last outputs."""

    def __init__(self, flash=None, fw="emu-0.2", real=None, boot=(1, 0, RESET_POWER), now_ms=0):
        self.flash = flash if flash is not None else Flash()
        self.real = real
        self.pub: list[tuple[str, str, bool]] = []
        self.outputs: tuple[int, int, int] = (0, 0, 0)
        self.hung = False
        self.fail_publish = False
        self.on_publish = None
        self.connected_flag = False             # kept by the emulator: whether node.connect() is in force
        self._fw = fw.encode("ascii")
        store, store_cbs = make_store(self.flash)
        self._cbs = (PUBLISH(self._publish), READ_REAL(self._read_real), SET_OUTPUTS(self._set_outputs),
                     HANG(self._hang)) + store_cbs
        self._io = NodeIO(None, *self._cbs[:4], store, self._fw)
        self._mem = (ctypes.c_uint64 * (lib.node_size() // 8))()
        b = Boot(*boot)
        lib.node_init(self._mem, ctypes.byref(self._io), ctypes.byref(b), now_ms & _M32)

    # callbacks from C
    def _publish(self, _ctx, topic, line, retain):
        if self.fail_publish:
            return -1
        item = (TOPICS[topic], line.decode("ascii"), bool(retain))
        self.pub.append(item)
        if self.on_publish is not None:
            self.on_publish(*item)
        return 0

    def _read_real(self, _ctx, t_c, rh_c):
        v = self.real() if callable(self.real) else self.real
        if v is None:
            return -1
        t_c[0], rh_c[0] = v
        return 0

    def _set_outputs(self, _ctx, fan, fog, pattern):
        self.outputs = (fan, fog, pattern)

    def _hang(self, _ctx):
        self.hung = True

    # the five calls
    def connect(self, now_ms):
        lib.node_on_connect(self._mem, now_ms & _M32)

    def disconnect(self):
        lib.node_on_disconnect(self._mem)

    def line(self, text: str, now_ms):
        # A NUL would end the C string early and could turn garbage into a valid prefix; DEL is never valid,
        # so the parser rejects the whole line instead.
        lib.node_on_line(self._mem, text.replace("\x00", "\x7f").encode("ascii", "replace"), now_ms & _M32)

    def tick(self, now_ms):
        lib.node_tick(self._mem, now_ms & _M32)
