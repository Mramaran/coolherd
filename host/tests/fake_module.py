"""Scripted stand-in for the DA16600 on the far side of fw/app/at.c (Plan 3 Task 5).

FakeModule.write is the at_io_t write callback (wrapped for ctypes by the test rig). Each command is checked
against the script, and the scripted reply is handed back through take(), which the rig feeds into at_rx at
the scripted time, optionally split into two reads at a byte offset. When the script is exhausted, an
optional respond(cmd, t) function answers instead. Replies come from the board recordings of Task 2
(host/tests/fixtures/da16600/, docs/results/2026-12-plan3-bringup.md "Commands proven").
"""
from pathlib import Path

FIX = Path(__file__).resolve().parent / "fixtures" / "da16600"


def fixture(name: str) -> bytes:
    return (FIX / name).read_bytes()


ATZ_OK = fixture("m0_atz_ok.txt")
ATZ_ERROR = fixture("m0_atz_error.txt")          # the only error form recorded on the board
NWIP_NONE = fixture("m2_nwip_q.txt")
NWIP_ADDR = fixture("m3_04_nwip_q.txt")
CL_Q_0 = fixture("m2_nwmqcl_q.txt")
CL_Q_1 = fixture("m7_nwmqcl_q.txt")
CL_0 = fixture("m5_01_nwmqcl0.txt")
CL_1_OK = fixture("m5_03_nwmqcl1.txt")
CL_1_REFUSED = fixture("m3_11_nwmqcl1.txt")
PUBLISHED = fixture("m4_publish200.txt")
OK = fixture("m3_05_nwmqv311.txt")                # \r\nOK\r\n
assert OK == b"\r\nOK\r\n"

# Unsolicited lines seen in the recordings (Commands proven, last paragraph), framed as the module sends them.
WFJAP_LINE = b"\r\n+WFJAP:1,'SNR',10.20.210.222\r\n"     # m3_02 / m3_03
CL1_LINE = b"\r\n+NWMQCL:1\r\n"                          # m5_03
CL0_LINE = b"\r\n+NWMQCL:0\r\n"                          # m3_11
SND_LINE = b"\r\n+NWMQMSGSND:1\r\n"                      # m4 / m6
INBOUND_M6 = b"\r\n+NWMQMSG:S;n=000,coolherd/ch/in,7\r\n"  # M6 inbound half, recorded line


def config_commands(user: bytes = b"coolherd", broker: bytes = b"10.20.210.163") -> list[bytes]:
    """AT_ST_MQTT_CFG in order (controller ruling R7); every one answered OK on the board."""
    return [b"AT+NWMQCL=0\r", b"AT+NWMQV311=1\r", b"AT+NWMQBR=" + broker + b",1883\r", b"AT+NWMQTLS=0\r",
            b"AT+NWMQCID=coolherd-ra6e2\r", b"AT+NWMQTS=1," + user + b"/ch/in\r",
            b"AT+NWMQWILL=" + user + b"/ch/lwt,offline,0\r"]


CFG_REPLY = {b"AT+NWMQCL=0\r": CL_0, b"AT+NWMQV311=1\r": fixture("m3_05_nwmqv311.txt"),
             b"AT+NWMQTLS=0\r": fixture("m3_08_nwmqtls0.txt"), b"AT+NWMQCID=coolherd-ra6e2\r": fixture("m3_09_nwmqcid.txt")}


def cfg_reply(cmd: bytes) -> bytes:
    if cmd in CFG_REPLY:
        return CFG_REPLY[cmd]
    if cmd.startswith(b"AT+NWMQBR="):
        return fixture("m3_06_nwmqbr.txt")
    if cmd.startswith(b"AT+NWMQTS="):
        return fixture("m3_10_nwmqts.txt")
    return fixture("m5_02_nwmqwill.txt")


def bring_up_script(user: bytes = b"coolherd", broker: bytes = b"10.20.210.163") -> list[tuple]:
    """The clean bring-up, every reply a board recording: (expected command, reply, delay_ms[, split])."""
    s = [(b"ATZ\r", ATZ_OK, 20),
         (b"AT+NWIP=?\r", NWIP_NONE, 6),
         (b"AT+NWIP=?\r", NWIP_ADDR, 6)]
    s += [(c, cfg_reply(c), 60) for c in config_commands(user, broker)]
    s += [(b"AT+NWMQCL=1\r", CL_1_OK, 10),
          (b"AT+NWMQCL=?\r", CL_Q_0, 8),
          (b"AT+NWMQCL=?\r", CL_Q_1, 8)]
    return s


def proven_reply(cmd: bytes, t: int = 0) -> bytes | None:
    """The recorded success reply to any proven command; None (silence) for anything else."""
    if cmd == b"ATZ\r":
        return ATZ_OK
    if cmd == b"AT+NWIP=?\r":
        return NWIP_ADDR
    if cmd == b"AT+NWMQCL=1\r":
        return CL_1_OK
    if cmd == b"AT+NWMQCL=?\r":
        return CL_Q_1
    if cmd.startswith(b"AT+NWMQMSG="):
        return PUBLISHED
    if cmd.startswith((b"AT+NWMQCL=0", b"AT+NWMQV311", b"AT+NWMQBR=", b"AT+NWMQTLS", b"AT+NWMQCID",
                       b"AT+NWMQTS=", b"AT+NWMQWILL=")):
        return cfg_reply(cmd)
    return None


class FakeModule:
    def __init__(self, script=(), respond=None, delay_ms: int = 10):
        self.script = list(script)
        self.respond = respond            # fn(cmd: bytes, t: int) -> reply bytes or None (silence)
        self.delay_ms = delay_ms
        self.sent: list[tuple[int, bytes]] = []
        self.mismatch: list[tuple[int, bytes, bytes]] = []
        self.unexpected: list[tuple[int, bytes]] = []
        self.write_result = 0
        self._due: list[tuple[int, int, bytes]] = []
        self._seq = 0

    def schedule(self, t: int, data: bytes, split: int | None = None) -> None:
        parts = [data] if split is None else [data[:split], data[split:]]
        for p in parts:
            self._due.append((t, self._seq, p)); self._seq += 1

    def write(self, data: bytes, t: int) -> int:
        self.sent.append((t, data))
        if self.script:
            item = self.script.pop(0)
            exp, reply, delay = item[0], item[1], item[2]
            split = item[3] if len(item) > 3 else None
            if data != exp:
                self.mismatch.append((t, exp, data))
            if reply is not None:
                self.schedule(t + delay, reply, split)
        elif self.respond is not None:
            reply = self.respond(data, t)
            if reply is not None:
                self.schedule(t + self.delay_ms, reply)
        else:
            self.unexpected.append((t, data))
        return self.write_result

    def take(self, t: int) -> list[bytes]:
        ready = sorted(d for d in self._due if d[0] <= t)
        self._due = [d for d in self._due if d[0] > t]
        return [d[2] for d in ready]

    def commands(self) -> list[bytes]:
        return [c for _, c in self.sent]
