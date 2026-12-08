"""fw/app/at.c driven by a scripted DA16600 (host/tests/fake_module.py) with a fake clock in 100 ms steps.

The clock starts 4 s before now_ms wraps, so every bring-up crosses the wrap."""
import ctypes

import pytest

from host import fw_ffi as fw
from host.tests import fake_module as fm

START = 0xFFFFFFFF - 4000
TICK = 100
USER = b"coolherd"
BROKER = b"10.20.210.163"
TOPIC = [b"tel", b"evt", b"log", b"stat", b"lwt"]          # CH_TOPIC_* order
CL1_CMD, CLQ_CMD, CL0_CMD = b"AT+NWMQCL=1\r", b"AT+NWMQCL=?\r", b"AT+NWMQCL=0\r"
ALL_STATES = [fw.AT_ST_PROBE, fw.AT_ST_RESET, fw.AT_ST_WIFI, fw.AT_ST_MQTT_CFG, fw.AT_ST_CONNECTING,
              fw.AT_ST_UP, fw.AT_ST_BACKOFF]


class Rig:
    def __init__(self, module, user=USER, broker=BROKER, start=START, pulse=False):
        self.m, self.t, self.start = module, 0, start
        self.ups = self.downs = self.pulses = 0
        self.lines: list[str] = []
        self.states: list[tuple[int, int]] = []
        self.inject_hook = None
        self.errors: list[Exception] = []
        self._cb = (fw.AT_WRITE(self._write), fw.AT_EVENT(self._up), fw.AT_EVENT(self._down),
                    fw.AT_LINE(self._line), fw.AT_EVENT(self._pulse))
        self._keep = (user, broker)
        self.io = fw.AtIo(None, self._cb[0], self._cb[4] if pulse else fw.AT_EVENT(), self._cb[1], self._cb[2],
                          self._cb[3], user, broker)
        self.a = fw.At()
        fw.fwlib.at_init(ctypes.byref(self.a), ctypes.byref(self.io), self.now())

    def now(self): return (self.start + self.t) & 0xFFFFFFFF
    def _write(self, ctx, p, n):
        try:
            return self.m.write(ctypes.string_at(p, n), self.t)
        except Exception as e:            # ctypes would swallow it
            self.errors.append(e); return -1
    def _up(self, ctx): self.ups += 1
    def _down(self, ctx): self.downs += 1
    def _pulse(self, ctx): self.pulses += 1
    def _line(self, ctx, s): self.lines.append(s.decode())

    def rx(self, data: bytes): fw.fwlib.at_rx(ctypes.byref(self.a), data, len(data), self.now())

    def tick(self):
        if self.inject_hook: self.inject_hook(self)
        for chunk in self.m.take(self.t): self.rx(chunk)
        fw.fwlib.at_step(ctypes.byref(self.a), self.now())
        self.states.append((self.t, self.state))
        self.t += TICK
        if self.errors: raise self.errors[0]

    def run(self, ms):
        for _ in range(ms // TICK): self.tick()

    def run_until(self, cond, limit_ms):
        end = self.t + limit_ms
        while self.t < end:
            self.tick()
            if cond(self): return True
        return False

    def publish(self, topic, line, retain=0):
        return fw.fwlib.at_publish(ctypes.byref(self.a), topic, line, retain)

    @property
    def state(self): return fw.fwlib.at_state(ctypes.byref(self.a))
    @property
    def up(self): return fw.fwlib.at_is_up(ctypes.byref(self.a)) != 0
    @property
    def can_send(self): return fw.fwlib.at_can_send(ctypes.byref(self.a)) != 0
    @property
    def dropped(self): return fw.fwlib.at_rx_dropped(ctypes.byref(self.a))


def runs(states, st, after=0):
    """Durations of each contiguous stretch in state st that starts at or after t=after."""
    out, start = [], None
    for t, s in states:
        if s == st and start is None and t >= after: start = t
        elif s != st and start is not None: out.append(t - start); start = None
    return out


def up_rig(respond=fm.proven_reply, **kw):
    m = fm.FakeModule(respond=respond)
    r = Rig(m, **kw)
    assert r.run_until(lambda r: r.up, 30000)
    r.run(200)
    return r, m


def pub_cmd(line: bytes, topic: int) -> bytes:
    return b"AT+NWMQMSG=" + line + b"," + USER + b"/ch/" + TOPIC[topic] + b"\r"


# ---------------------------------------------------------------- bring-up

def test_clean_bring_up_reaches_up_and_calls_on_up_once():
    script = fm.bring_up_script()
    m = fm.FakeModule(script)
    r = Rig(m)
    assert r.run_until(lambda r: r.up, 30000)
    r.run(1000)
    assert m.mismatch == [] and m.script == [] and m.unexpected == []
    assert m.commands() == [c for c, *_ in fm.bring_up_script()]
    assert r.ups == 1 and r.downs == 0 and r.state == fw.AT_ST_UP and r.can_send
    nwip = [t for t, c in m.sent if c == b"AT+NWIP=?\r"]
    clq = [t for t, c in m.sent if c == CLQ_CMD]
    assert nwip[1] - nwip[0] == 2000 and clq[1] - clq[0] == 1000
    assert not any(c.startswith(b"AT+NWMQLI") for c in m.commands())


def test_module_reporting_connected_at_boot_is_still_reconfigured():
    m = fm.FakeModule(fm.bring_up_script())
    r = Rig(m)

    def early(r):                       # +NWMQCL:1 from the module before and during WIFI (M7: not our session)
        if r.state in (fw.AT_ST_PROBE, fw.AT_ST_WIFI): r.rx(fm.CL1_LINE)
    r.inject_hook = early
    assert r.run_until(lambda r: r.up, 30000)
    assert m.mismatch == [] and m.script == []
    cmds = m.commands()
    assert cmds == [c for c, *_ in fm.bring_up_script()]
    assert cmds[3:10] == fm.config_commands()
    first_up = next(t for t, s in r.states if s == fw.AT_ST_UP)
    assert first_up > m.sent[-1][0] and r.ups == 1


def _split_cases():
    cases = []
    for i, item in enumerate(fm.bring_up_script()):
        cases += [("bring_up", i, k) for k in range(1, len(item[1]))]
    cases += [("publish", 0, k) for k in range(1, len(fm.PUBLISHED))]
    cases += [("inbound", 0, k) for k in range(1, len(fm.INBOUND_M6))]
    return cases


@pytest.mark.parametrize("kind,i,k", _split_cases())
def test_every_reply_split_at_every_byte_still_parses(kind, i, k):
    script = fm.bring_up_script()
    if kind == "bring_up":
        script[i] = script[i][:3] + (k,)
    m = fm.FakeModule(script)
    r = Rig(m)
    assert r.run_until(lambda r: r.up, 30000)
    assert m.mismatch == [] and r.ups == 1
    if kind == "publish":
        line = b"T;n=1"
        m.script.append((pub_cmd(line, 0), fm.PUBLISHED, 40, k))
        assert r.publish(0, line) == 0 and not r.can_send
        r.run(300)
        assert m.mismatch == [] and r.can_send
    elif kind == "inbound":
        m.schedule(r.t, fm.INBOUND_M6, k)
        r.run(300)
        assert r.lines == ["S;n=000"] and r.dropped == 0
    assert r.up and r.downs == 0


STEPS = [b"ATZ\r", b"AT+NWIP=?\r", *fm.config_commands(), CL1_CMD, CLQ_CMD]


@pytest.mark.parametrize("target", STEPS, ids=[s.decode().strip() for s in STEPS])
def test_error_or_silence_at_each_step_backs_off_and_retries(target):
    seen = {"n": 0}

    def respond(cmd, t):
        if cmd == target:
            seen["n"] += 1
            if seen["n"] == 1: return fm.ATZ_ERROR          # recorded ERROR form
            if seen["n"] == 2: return None                   # silence
        return fm.proven_reply(cmd)
    m = fm.FakeModule(respond=respond)
    r = Rig(m)
    assert r.run_until(lambda r: r.up, 60000)
    cmds = m.commands()
    assert cmds.count(target) == 3 and r.ups == 1 and r.downs == 0 and r.can_send
    assert runs(r.states, fw.AT_ST_BACKOFF)[:2] == [2000, 4000]
    assert fw.AT_ST_RESET not in [s for _, s in r.states]
    if target in fm.config_commands():
        assert cmds.count(CL0_CMD) == 3                      # the state restarts from its first command
    if target in (CL1_CMD, CLQ_CMD):
        assert cmds.count(CL1_CMD) == 3
    assert m.unexpected == []


def test_atz_error_and_silence_alternating_reaches_reset_and_then_up():
    seen = {"n": 0}

    def respond(cmd, t):
        if cmd == b"ATZ\r":
            seen["n"] += 1
            if seen["n"] <= 5: return fm.ATZ_ERROR if seen["n"] % 2 else None   # M7: ERROR, silence, ...
        return fm.proven_reply(cmd)
    m = fm.FakeModule(respond=respond)
    r = Rig(m)
    assert r.run_until(lambda r: r.up, 200000)
    assert m.commands().count(b"ATZ\r") == 6 and r.ups == 1
    assert fw.AT_ST_RESET in [s for _, s in r.states]
    gaps = [b - a for (a, _), (b, _) in zip(m.sent, m.sent[1:])][:5]
    # waits after each failure: 2, 4 (BACKOFF), then RESET 8, 16, 32 s; silence adds the 3 s reply timeout
    assert gaps == [2000 + 100, 3000 + 4000, 8000 + 100, 3000 + 16000, 32000 + 100]


def test_reset_pulse_is_optional_and_called_on_entering_reset():
    m = fm.FakeModule(respond=lambda cmd, t: fm.ATZ_ERROR)
    r = Rig(m, pulse=True)
    r.run(14000)
    assert r.pulses == 1 and r.state == fw.AT_ST_RESET


def test_a_refused_write_counts_as_a_failed_try():
    m = fm.FakeModule(respond=fm.proven_reply)
    m.write_result = -1
    r = Rig(m)
    r.run(300)
    assert r.state == fw.AT_ST_BACKOFF and len(m.sent) == 1
    m.write_result = 0
    assert r.run_until(lambda r: r.up, 30000)


@pytest.mark.parametrize("user,broker", [(b"", BROKER), (b"cool,herd", BROKER), (USER, b""),
                                         (USER, b"10.0.0.1,1883"), (None, BROKER), (USER, None),
                                         (b"u" * 33, BROKER), (USER, b"h" * 65)])
def test_invalid_user_or_broker_sends_nothing(user, broker):
    m = fm.FakeModule(respond=fm.proven_reply)
    r = Rig(m, user=user, broker=broker)
    r.run(10000)
    assert m.sent == [] and r.state == fw.AT_ST_PROBE and not r.up
    assert r.publish(0, b"T;n=1") != 0


# ---------------------------------------------------------------- publish

def test_publish_formats_the_proven_command():
    r, m = up_rig()
    stat = (b"S;fw=coolherd-0.1;" + b"abcdefghijXYZ0123456789=;:._-" * 8)[:223]
    assert len(stat) == 223
    assert r.publish(3, stat, 1) == 0
    assert m.sent[-1][1] == b"AT+NWMQMSG=" + stat + b",coolherd/ch/stat\r"   # retain accepted and ignored (R10)
    assert len(m.sent[-1][1]) == 11 + 223 + 1 + 16 + 1
    r.run(300)
    tel = b"T;n=1"
    assert r.can_send and r.publish(0, tel, 0) == 0
    assert m.sent[-1][1] == b"AT+NWMQMSG=T;n=1,coolherd/ch/tel\r"
    for topic in (1, 2, 4):
        r.run(300)
        assert r.publish(topic, b"x", 0) == 0 and m.sent[-1][1] == pub_cmd(b"x", topic)
    r.run(300)
    assert r.can_send and r.ups == 1 and r.downs == 0


def test_publish_is_refused_when_not_up_or_while_a_reply_is_pending():
    pending = {"msg": None}

    def respond(cmd, t):
        if cmd.startswith(b"AT+NWMQMSG="): return pending["msg"]
        return fm.proven_reply(cmd)
    m = fm.FakeModule(respond=respond)
    r = Rig(m)
    assert r.publish(0, b"T;n=0") != 0 and m.sent == []
    assert r.run_until(lambda r: r.state == fw.AT_ST_MQTT_CFG, 10000)
    n = len(m.sent)
    assert not r.can_send and r.publish(0, b"T;n=0") != 0
    assert r.run_until(lambda r: r.up, 30000)
    r.run(200)
    assert len([c for c in m.commands()[n:] if c.startswith(b"AT+NWMQMSG")]) == 0

    # OK alone does not free the channel; +NWMQMSGSND:1 does (R8, M6)
    pending["msg"] = fm.OK
    assert r.publish(0, b"T;n=1") == 0 and not r.can_send
    assert r.publish(0, b"T;n=2") != 0
    r.run(1000)
    assert not r.can_send and r.publish(0, b"T;n=2") != 0
    r.rx(fm.SND_LINE)
    assert r.can_send and r.publish(0, b"T;n=2") == 0
    # OK then nothing: free again after the 3000 ms reply timeout, still up
    r.run(2800)
    assert not r.can_send
    r.run(400)
    assert r.can_send and r.up

    # while the 10 s status poll is pending
    pending["msg"] = fm.PUBLISHED
    m.respond = lambda cmd, t: None if cmd == CLQ_CMD else respond(cmd, t)
    assert r.run_until(lambda r: m.sent[-1][1] == CLQ_CMD, 12000)
    assert not r.can_send and r.publish(0, b"T;n=3") != 0

    # bad arguments while free
    r2, m2 = up_rig()
    for topic, line in [(5, b"T;n=1"), (0, b""), (0, None), (0, b"x" * 224), (0, b"a,b"), (0, b'a"b'),
                        (0, b"a\rb"), (0, b"a\nb")]:
        assert r2.publish(topic, line) != 0
    assert r2.can_send and not any(c.startswith(b"AT+NWMQMSG") for c in m2.commands())
    assert r2.publish(0, b"x" * 223) == 0


def test_three_failed_publishes_in_a_row_leave_up():
    outcome = []

    def respond(cmd, t):
        if cmd.startswith(b"AT+NWMQMSG="):
            o = outcome.pop(0)
            return {"silent": None, "error": fm.ATZ_ERROR, "ok_only": fm.OK, "sent": fm.PUBLISHED}[o]
        return fm.proven_reply(cmd)

    def burst(kinds):                  # each phase fits between two 10 s status polls
        outcome.extend(kinds)
        for i in range(len(kinds)):
            assert r.run_until(lambda r: r.can_send, 4000)
            assert r.publish(0, b"T;n=%d" % i) == 0
        r.run_until(lambda r: r.can_send or not r.up, 4000)
    r, m = up_rig(respond)
    burst(["silent", "error", "sent"])
    assert r.up and r.can_send and r.downs == 0
    burst(["error", "silent", "sent"])               # the success above reset the count
    assert r.up and r.can_send and r.downs == 0
    assert r.run_until(lambda r: m.sent[-1][1] == CLQ_CMD and r.can_send, 11000)
    burst(["ok_only", "silent", "error"])
    assert r.downs == 1 and not r.up and r.state == fw.AT_ST_RESET and not r.can_send and r.ups == 1


# ---------------------------------------------------------------- inbound

def test_inbound_sample_in_the_middle_of_a_reply_reaches_on_line_and_the_reply_still_counts():
    def respond(cmd, t):
        if cmd.startswith(b"AT+NWMQMSG="):
            return fm.OK + fm.INBOUND_M6 + fm.SND_LINE
        if cmd == CLQ_CMD:
            return b"\r\n+NWMQCL:1\r\n" + fm.INBOUND_M6[2:] + b"OK\r\n"
        return fm.proven_reply(cmd)
    r, m = up_rig(respond)
    lines_at_up = len(r.lines)                     # the bring-up poll carried one too
    assert r.publish(0, b"T;n=1") == 0
    r.run(300)
    assert r.can_send and len(r.lines) == lines_at_up + 1
    assert r.run_until(lambda r: m.sent[-1][1] == CLQ_CMD, 11000)
    r.run(300)
    assert r.lines[-1] == "S;n=000" and len(r.lines) == lines_at_up + 2
    assert r.up and r.can_send and r.downs == 0 and r.dropped == 0


def msg(payload: bytes, topic: bytes = b"coolherd/ch/in", n=None) -> bytes:
    return (b"\r\n+NWMQMSG:" + payload + b"," + topic + b","
            + (str(len(payload)).encode() if n is None else n) + b"\r\n")


def test_inbound_159_characters_passes_and_160_is_dropped_and_the_next_line_still_parses():
    r, m = up_rig()
    p159 = b"S;" + b"x" * 157
    r.rx(msg(p159))
    assert r.lines == [p159.decode()] and r.dropped == 0
    r.rx(msg(p159 + b"x"))
    assert len(r.lines) == 1 and r.dropped == 1
    r.rx(msg(b"S;n=001"))
    assert r.lines[-1] == "S;n=001"
    bad = [msg(b""), msg(b"S;n=002", n=b"8"), msg(b"S;n=003", topic=b"coolherd/ch/out"),
           msg(b"S;n=004", topic=b"xcoolherd/ch/in"), msg(b"S;n=005", topic=b"other/ch/in"),
           b"\r\n+NWMQMSG:S;n=006\r\n", msg(b"S;n=007", n=b"x7"), msg(b"S;n=008", n=b""),
           msg(b"y" * 600)]
    for i, b in enumerate(bad):
        r.rx(b)
        assert r.dropped == 2 + i
    r.rx(msg(b"a,b,c"))                           # cut at the LAST two commas: the payload keeps its commas
    assert r.lines[-1] == "a,b,c"
    r.rx(msg(b"S;n=009"))
    assert r.lines[-1] == "S;n=009" and len(r.lines) == 4
    assert r.up and r.can_send and r.dropped == 1 + len(bad)


# ---------------------------------------------------------------- loss and unsolicited lines

@pytest.mark.parametrize("cause", ["poll", "unsolicited"])
def test_loss_of_the_session_calls_on_down_once_and_recovers(cause):
    mode = {"m": "ok"}

    def respond(cmd, t):
        if mode["m"] == "fail":
            return fm.ATZ_ERROR if len(m.sent) % 2 else None
        if mode["m"] == "notconn" and cmd == CLQ_CMD:
            return fm.CL_Q_0
        return fm.proven_reply(cmd)
    m = fm.FakeModule(respond=respond)
    r = Rig(m)
    assert r.run_until(lambda r: r.up, 30000)
    if cause == "poll":
        mode["m"] = "notconn"
        assert r.run_until(lambda r: r.downs == 1, 11000)
    else:
        r.run(3000)
        m.schedule(r.t, fm.CL0_LINE)
        r.run(TICK)
        assert r.downs == 1
    assert not r.up and not r.can_send and r.publish(0, b"T;n=1") != 0
    t_down = r.t
    mode["m"] = "fail"
    r.run(300000)
    t_end = r.t
    assert r.downs == 1 and r.ups == 1 and not r.up
    assert runs(r.states, fw.AT_ST_BACKOFF, after=t_down - TICK)[0] == 2000
    sends = [t for t, _ in m.sent if t_down <= t < t_end]
    gaps = [b - a for a, b in zip(sends, sends[1:])]
    assert 60000 <= max(gaps) <= 60000 + 3000 + TICK
    mode["m"] = "ok"
    assert r.run_until(lambda r: r.up, 200000)
    assert r.ups == 2 and r.downs == 1 and r.can_send
    # back-off is 2 s again after reaching UP
    t2 = r.t
    m.schedule(r.t, fm.CL0_LINE)
    r.run(5000)
    assert r.downs == 2 and runs(r.states, fw.AT_ST_BACKOFF, after=t2)[0] == 2000


def _baseline_respond():
    seen = {"n": 0}

    def respond(cmd, t):                       # ATZ: ERROR, silence, ERROR -> AT_ST_RESET, then OK
        if cmd == b"ATZ\r":
            seen["n"] += 1
            if seen["n"] <= 3: return fm.ATZ_ERROR if seen["n"] % 2 else None
        if cmd == b"AT+NWIP=?\r" and not seen.get("ip"):
            seen["ip"] = 1; return fm.NWIP_NONE     # keeps AT_ST_WIFI for one 2 s poll
        return fm.proven_reply(cmd)
    return respond


def _scenario(inject=None, when=None):
    m = fm.FakeModule(respond=_baseline_respond())
    r = Rig(m)
    done = {"n": 0}

    def hook(r):
        if done["n"] < 2 and r.state == when:
            r.rx(inject); done["n"] += 1
    if inject is not None: r.inject_hook = hook
    r.run(60000)
    return (m.sent, r.ups, r.downs, r.state, r.lines, r.dropped, m.unexpected), [s for _, s in r.states], done["n"]


UNSOLICITED = {"WFJAP": fm.WFJAP_LINE, "NWMQCL1": fm.CL1_LINE, "NWMQMSGSND1": fm.SND_LINE, "NWMQCL0": fm.CL0_LINE}


@pytest.mark.parametrize("state", ALL_STATES)
@pytest.mark.parametrize("name", list(UNSOLICITED))
def test_unsolicited_lines_are_ignored(name, state):
    if name == "NWMQCL0" and state == fw.AT_ST_UP:
        pytest.skip("+NWMQCL:0 while up is the loss of the session (R11), tested above")
    base, states, _ = _scenario()
    assert set(states) == set(ALL_STATES) and base[1] == 1 and base[2] == 0
    got, _, n = _scenario(UNSOLICITED[name], state)
    assert n == 2 and got == base


def test_at_state_fits():
    assert 0 < fw.fwlib.at_size() <= 1024 and ctypes.sizeof(fw.At) == 1024
