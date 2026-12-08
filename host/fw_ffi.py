"""ctypes binding for the firmware-facing core/ functions (Plan 3).

Loads the same libcoolherd.so as host/node_ffi.py. Task 4 adds build/libchfw.so below, in its own section."""
import ctypes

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


# --- build/libchfw.so: added by Task 4 ---
