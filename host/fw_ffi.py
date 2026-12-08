"""ctypes binding for the firmware-facing core/ functions (Plan 3).

Loads the same libcoolherd.so as host/node_ffi.py. build/libchfw.so (fw/app/) is loaded below as fwlib."""
import ctypes
from pathlib import Path

from host.node_ffi import Node, lib

# --- libcoolherd.so: persisted acknowledged sequence (design 4.6) ---
lib.node_ack.argtypes = [ctypes.c_void_p]
lib.node_ack.restype = ctypes.c_uint32
lib.node_restore_ack.argtypes = [ctypes.c_void_p, ctypes.c_uint32]
lib.node_restore_ack.restype = None


def node_ack(node: Node) -> int:
    return int(lib.node_ack(node._mem))


def node_restore_ack(node: Node, ack: int) -> None:
    lib.node_restore_ack(node._mem, ack & 0xFFFFFFFF)


# --- build/libchfw.so: the portable application layer, fw/app/ ---
fwlib = ctypes.CDLL(str(Path(__file__).resolve().parents[1] / "build" / "libchfw.so"))

OUTQ_SLOTS = 6
CH_OUT_MAX = 224                                  # core/include/coolherd.h


class OutqItem(ctypes.Structure):                 # outq_item_t
    _fields_ = [("line", ctypes.c_char * CH_OUT_MAX), ("topic", ctypes.c_uint8), ("retain", ctypes.c_uint8)]


class Outq(ctypes.Structure):                     # outq_t
    _fields_ = [("item", OutqItem * OUTQ_SLOTS), ("head", ctypes.c_uint8), ("count", ctypes.c_uint8),
                ("dropped", ctypes.c_uint32)]


fwlib.outq_init.argtypes = [ctypes.POINTER(Outq)]
fwlib.outq_init.restype = None
fwlib.outq_push.argtypes = [ctypes.POINTER(Outq), ctypes.c_uint8, ctypes.c_char_p, ctypes.c_uint8]
fwlib.outq_push.restype = ctypes.c_int
fwlib.outq_peek.argtypes = [ctypes.POINTER(Outq)]
fwlib.outq_peek.restype = ctypes.POINTER(OutqItem)
fwlib.outq_pop.argtypes = [ctypes.POINTER(Outq)]
fwlib.outq_pop.restype = None


# --- fw/app/leds, fw/app/button ---
class Leds(ctypes.Structure):                     # leds_t
    _fields_ = [("beat_ms", ctypes.c_uint32), ("show_ms", ctypes.c_uint32),
                ("fan", ctypes.c_uint8), ("fog", ctypes.c_uint8), ("pattern", ctypes.c_uint8),
                ("have_beat", ctypes.c_uint8), ("showing", ctypes.c_uint8), ("show_src", ctypes.c_uint8)]


fwlib.leds_init.argtypes = [ctypes.POINTER(Leds)]
fwlib.leds_init.restype = None
fwlib.leds_set.argtypes = [ctypes.POINTER(Leds), ctypes.c_uint8, ctypes.c_uint8, ctypes.c_uint8, ctypes.c_uint32]
fwlib.leds_set.restype = None
fwlib.leds_show_source.argtypes = [ctypes.POINTER(Leds), ctypes.c_uint8, ctypes.c_uint32]
fwlib.leds_show_source.restype = None
fwlib.leds_step.argtypes = [ctypes.POINTER(Leds), ctypes.c_uint32,
                            ctypes.POINTER(ctypes.c_uint8), ctypes.POINTER(ctypes.c_uint8)]
fwlib.leds_step.restype = None


class Button(ctypes.Structure):                   # button_t
    _fields_ = [("down_ms", ctypes.c_uint32), ("stable", ctypes.c_uint8), ("last", ctypes.c_uint8),
                ("armed", ctypes.c_uint8), ("fired", ctypes.c_uint8)]


fwlib.button_init.argtypes = [ctypes.POINTER(Button)]
fwlib.button_init.restype = None
fwlib.button_step.argtypes = [ctypes.POINTER(Button), ctypes.c_uint8, ctypes.c_uint32]
fwlib.button_step.restype = ctypes.c_int


# --- fw/app/stateblk: two-copy state block (design 4.6) ---
from host.node_ffi import Store                   # noqa: E402  (ch_store_t)

SB_WORDS = 16
SB_MAGIC = 0xC57A
SB_VERSION = 1


class SbData(ctypes.Structure):                   # sb_data_t
    _fields_ = [("generation", ctypes.c_uint32), ("boot_count", ctypes.c_uint32),
                ("wdt_count", ctypes.c_uint32), ("ack", ctypes.c_uint32)]


_SbWords = ctypes.c_uint32 * SB_WORDS
fwlib.sb_crc32.argtypes = [ctypes.POINTER(ctypes.c_uint32), ctypes.c_uint8]
fwlib.sb_crc32.restype = ctypes.c_uint32
fwlib.sb_pack.argtypes = [ctypes.POINTER(SbData), ctypes.POINTER(ctypes.c_uint32)]
fwlib.sb_pack.restype = None
fwlib.sb_unpack.argtypes = [ctypes.POINTER(ctypes.c_uint32), ctypes.POINTER(SbData)]
fwlib.sb_unpack.restype = ctypes.c_int
fwlib.sb_load.argtypes = [ctypes.POINTER(Store), ctypes.POINTER(SbData)]
fwlib.sb_load.restype = ctypes.c_int
fwlib.sb_save.argtypes = [ctypes.POINTER(Store), ctypes.POINTER(SbData)]
fwlib.sb_save.restype = ctypes.c_int


# --- fw/app/at: DA16600 AT layer (Task 5) ---
AT_BYTES = 1024
AT_ST_PROBE, AT_ST_RESET, AT_ST_WIFI, AT_ST_MQTT_CFG, AT_ST_CONNECTING, AT_ST_UP, AT_ST_BACKOFF = range(7)
AT_WRITE = ctypes.CFUNCTYPE(ctypes.c_int, ctypes.c_void_p, ctypes.POINTER(ctypes.c_char), ctypes.c_uint16)
AT_EVENT = ctypes.CFUNCTYPE(None, ctypes.c_void_p)
AT_LINE = ctypes.CFUNCTYPE(None, ctypes.c_void_p, ctypes.c_char_p)


class AtIo(ctypes.Structure):                     # at_io_t
    _fields_ = [("ctx", ctypes.c_void_p), ("write", AT_WRITE), ("reset_pulse", AT_EVENT),
                ("on_up", AT_EVENT), ("on_down", AT_EVENT), ("on_line", AT_LINE),
                ("user", ctypes.c_char_p), ("broker", ctypes.c_char_p)]


class At(ctypes.Structure):                       # at_t (opaque)
    _fields_ = [("w", ctypes.c_uint32 * (AT_BYTES // 4))]


_PAt = ctypes.POINTER(At)
fwlib.at_size.argtypes = []
fwlib.at_size.restype = ctypes.c_uint32
fwlib.at_init.argtypes = [_PAt, ctypes.POINTER(AtIo), ctypes.c_uint32]
fwlib.at_init.restype = None
fwlib.at_rx.argtypes = [_PAt, ctypes.c_char_p, ctypes.c_uint16, ctypes.c_uint32]
fwlib.at_rx.restype = None
fwlib.at_step.argtypes = [_PAt, ctypes.c_uint32]
fwlib.at_step.restype = None
fwlib.at_is_up.argtypes = [_PAt]
fwlib.at_is_up.restype = ctypes.c_int
fwlib.at_can_send.argtypes = [_PAt]
fwlib.at_can_send.restype = ctypes.c_int
fwlib.at_publish.argtypes = [_PAt, ctypes.c_uint8, ctypes.c_char_p, ctypes.c_uint8]
fwlib.at_publish.restype = ctypes.c_int
fwlib.at_state.argtypes = [_PAt]
fwlib.at_state.restype = ctypes.c_uint8
fwlib.at_rx_dropped.argtypes = [_PAt]
fwlib.at_rx_dropped.restype = ctypes.c_uint32
