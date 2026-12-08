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
