from host import fw_ffi as fw
from host.link.lines import parse_log
from host.node_ffi import Node, RESET_POWER
from host.tests.util import at, kv, lines, last


def fill(n, count, now, step_s=900, first=0, base=at(13)):
    for i in range(count): n.line(f"S;{first + i};{base + step_s * i};3000;5000", now)

def ticks(n, start, stop, step=100):
    for ms in range(start, stop, step): n.tick(ms)

def seqs(n, since=0): return [parse_log(l)[0] for l in lines(n, "log")[since:]]

def persisted():
    n = Node(); n.connect(0); n.tick(50)                # the empty connect pass ends here
    n.line("C;src=sim;persist=1;reset=1", 60); fill(n, 20, 65); n.line("C;sync=1", 70)
    return n                                            # 19 records: block 1 full (14), block 2 with 5


def reboot(n):                     # same flash, new node: a reset
    return Node(flash=n.flash, boot=(2, 0, RESET_POWER))

def test_a_restored_ack_at_hi_sends_nothing():
    m = reboot(persisted()); fw.node_restore_ack(m, 2); m.connect(0); ticks(m, 100, 1000)
    assert lines(m, "log") == [] and kv(last(m, "stat"))["ack"] == "2"

def test_a_restored_ack_below_hi_sends_only_the_rest():
    m = reboot(persisted()); fw.node_restore_ack(m, 1); m.connect(0); ticks(m, 100, 1000)
    assert seqs(m) == [2]

def test_restore_is_limited_like_an_ack_line():
    m = reboot(persisted()); fw.node_restore_ack(m, 99); assert fw.node_ack(m) == 2
    e = Node();              fw.node_restore_ack(e, 5);  assert fw.node_ack(e) == 0

def test_node_ack_follows_ack_lines():
    n = persisted(); assert fw.node_ack(n) == 0
    n.line("A;1", 500); assert fw.node_ack(n) == 1

def test_without_restore_a_reset_offers_everything_as_before():
    m = reboot(persisted()); m.connect(0); ticks(m, 100, 1000); assert seqs(m) == [1, 2]
