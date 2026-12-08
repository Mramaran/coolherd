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
