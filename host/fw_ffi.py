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
