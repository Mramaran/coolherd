from host import coolherd_ffi as ch
from host.node_ffi import Node
from host.link.lines import parse_log
from host.tests.util import at, kv, lines, last, codes

SLOT0 = at(13) // 900                                   # 1834878; at(13) is a slot boundary
BLANK = 0xFFFFFFFF

def fill(n, count, now, step_s=900, first=0, base=at(13)):
    """One sample per slot: every sample closes the slot before it. step_s=1800 leaves a slot gap each time."""
    for i in range(count): n.line(f"S;{first + i};{base + step_s * i};3000;5000", now)

def ticks(n, start, stop, step=100):
    for ms in range(start, stop, step): n.tick(ms)

def seqs(n, since=0): return [parse_log(l)[0] for l in lines(n, "log")[since:]]

def persisted():
    n = Node(); n.connect(0); n.tick(50)                # the empty connect pass ends here
    n.line("C;src=sim;persist=1;reset=1", 60); fill(n, 20, 65); n.line("C;sync=1", 70)
    return n                                            # 19 records: block 1 full (14), block 2 with 5

def test_sim_records_are_stored_only_with_persist():
    n = Node(); n.connect(0); n.line("C;src=sim;reset=1", 1); fill(n, 20, 2); n.line("C;sync=1", 3)
    assert kv(last(n, "stat"))["hi"] == "0" and n.flash.errors == []
    m = persisted(); st = kv(last(m, "stat"))
    assert (st["lo"], st["hi"], st["ack"]) == ("1", "2", "0") and m.flash.errors == []

def test_sync_sends_unacknowledged_blocks_one_per_tick_and_finishes_on_the_ack():
    n = persisted(); ticks(n, 100, 400)
    got = [parse_log(l) for l in lines(n, "log")]
    assert [g[0] for g in got] == [1, 2]
    assert got[0][1] == ch.lib.loghdr_pack(SLOT0, 1, 1) and got[1][1] == ch.lib.loghdr_pack(SLOT0 + 14, 1, 1)
    assert BLANK not in got[0][2] and got[1][2][5:] == [BLANK] * 9 and BLANK not in got[1][2][:5]
    done = codes(n).count("SYNC_DONE")
    n.line("A;1", 500); assert codes(n).count("SYNC_DONE") == done
    n.line("A;2", 600); assert codes(n).count("SYNC_DONE") == done + 1
    n.line("C;learn=1", 700); assert kv(last(n, "stat"))["ack"] == "2"

def test_unacknowledged_blocks_are_resent_three_times_and_then_the_node_waits():
    n = persisted(); ticks(n, 100, 40000)
    assert seqs(n) == [1, 2] * 4
    n.line("A;1", 40000); ticks(n, 40100, 40500)         # an acknowledgement below hi starts a new pass
    assert seqs(n, 8) == [2]

def test_a_block_that_closes_while_connected_is_sent_without_being_asked():
    n = Node(); n.connect(0); n.tick(50); n.line("C;src=sim;persist=1;reset=1", 60)
    fill(n, 16, 65); ticks(n, 100, 300)
    assert seqs(n) == [1]

def test_nothing_is_sent_while_disconnected_and_everything_on_reconnect():
    n = Node(); n.connect(0); n.tick(50); n.disconnect()
    n.line("C;src=sim;persist=1;reset=1", 60); fill(n, 16, 65); ticks(n, 100, 1000)
    assert lines(n, "log") == []
    n.connect(1000); ticks(n, 1100, 1300)
    assert seqs(n) == [1]

def test_acknowledgements_are_clamped_and_may_go_down():                          # Review Focus 3
    n = Node(); n.connect(0); n.tick(50); n.line("C;src=sim;persist=1;reset=1", 60)
    fill(n, 71, 65, step_s=1800); n.line("C;sync=1", 70)  # 70 records, each in its own block
    st = kv(last(n, "stat")); assert (st["lo"], st["hi"]) == ("9", "70")
    n.line("A;999999", 80); n.line("C;learn=1", 81); assert kv(last(n, "stat"))["ack"] == "70"
    k = len(lines(n, "log"))
    n.line("A;0", 90); ticks(n, 100, 300)
    assert seqs(n, k)[:2] == [9, 10]
    n.line("C;learn=1", 400); assert kv(last(n, "stat"))["ack"] == "8" and n.flash.errors == []

def test_real_log_marks_unsynced_time_and_starts_a_new_block_at_the_first_sync():  # Review Focus 4
    n = Node(real=(3000, 5000)); n.connect(0)
    for k in range(200): n.tick(100 + 10000 * k)          # 2000 s since boot: slots 0 and 1 closed, slot 2 partial
    n.line("C;time=1651390200", 2_000_000)                # the partial unsynced slot is dropped
    for k in range(200, 400): n.tick(100 + 10000 * k)     # slots SLOT0 and SLOT0 + 1 closed
    k = len(lines(n, "log"))
    n.line("C;sync=1", 3_990_150); ticks(n, 3_990_200, 3_990_500)
    got = [parse_log(l) for l in lines(n, "log")[k:]]
    assert [(g[0], g[1]) for g in got] == [(1, ch.lib.loghdr_pack(0, 0, 0)), (2, ch.lib.loghdr_pack(SLOT0, 1, 0))]
    assert [sum(w != BLANK for w in g[2]) for g in got] == [2, 2] and n.flash.errors == []

def test_a_later_time_jump_closes_the_slot_instead_of_dropping_it():
    n = Node(real=(3000, 5000)); n.connect(0); n.line("C;time=1651390200", 0)
    for k in range(50): n.tick(100 + 10000 * k)           # part of slot SLOT0
    n.line("C;time=1651397400", 495_000)                  # two hours later: slot SLOT0 + 8
    for k in range(50, 60): n.tick(100 + 10000 * k)
    k = len(lines(n, "log"))
    n.line("C;sync=1", 590_150); ticks(n, 590_200, 590_500)
    got = [parse_log(l) for l in lines(n, "log")[k:]]
    assert [g[1] for g in got] == [ch.lib.loghdr_pack(SLOT0, 1, 0)] and sum(w != BLANK for w in got[0][2]) == 1

def test_a_power_cycle_offers_every_closed_block_again_and_carries_on():           # Review Focus 2
    a = persisted(); ticks(a, 100, 400); a.line("A;2", 500)
    b = Node(flash=a.flash, boot=(2, 0, 0)); b.connect(0); ticks(b, 100, 400)
    assert seqs(b) == [1, 2]
    b.line("C;src=sim;persist=1;reset=1", 500); fill(b, 3, 550, first=100, base=at(20)); b.line("C;sync=1", 600)
    st = kv(last(b, "stat")); assert (st["lo"], st["hi"], st["boot"]) == ("1", "3", "2") and b.flash.errors == []

# Final review, finding 1: a failed header write must not use up a sequence, and repeated stale
# acknowledgements must not reset the repeat cap.
def test_a_failed_header_write_leaves_no_hole_in_the_sequence():
    n = Node(); n.connect(0); n.tick(50); n.line("C;src=sim;persist=1;reset=1", 60)
    real_prog, failed = n.flash.prog, []
    def prog(block, word, value):
        if block == 3 and word == 1 and not failed:          # sequence 2's header, once
            failed.append(1); return False
        return real_prog(block, word, value)
    n.flash.prog = prog
    fill(n, 20, 65); n.line("C;sync=1", 70)
    st = kv(last(n, "stat"))
    ticks(n, 100, 600)
    sent = seqs(n)
    assert failed and sent[:int(st["hi"])] == list(range(1, int(st["hi"]) + 1))

def test_stale_acknowledgements_do_not_restart_the_pass_forever():
    n = persisted()
    for ms in range(100, 120000, 100):
        before = len(lines(n, "log"))
        n.tick(ms)
        if len(lines(n, "log")) > before: n.line("A;0", ms)   # a logger stuck below hi answers every block
    assert seqs(n) == [1, 2] * 4

# Final review, minor 3: acknowledgements that arrive a few ticks late do not make the node resend.
def test_late_acknowledgements_do_not_cause_resends():
    n = Node(); n.connect(0); n.tick(50); n.line("C;src=sim;persist=1;reset=1", 60)
    fill(n, 31, 65, step_s=1800); n.line("C;sync=1", 70)          # 30 blocks
    got, pending, ms, done0 = set(), [], 100, codes(n).count("SYNC_DONE")
    while codes(n).count("SYNC_DONE") == done0 and ms < 60000:
        before = len(lines(n, "log")); n.tick(ms)
        for l in lines(n, "log")[before:]: pending.append((ms + 300, parse_log(l)[0]))
        for due, seq in [p for p in pending if p[0] <= ms]:
            pending.remove((due, seq)); got.add(seq)
            ack = 0
            while ack + 1 in got: ack += 1
            n.line(f"A;{ack}", ms)
        ms += 100
    assert seqs(n) == list(range(1, 31)) and codes(n).count("SYNC_DONE") == done0 + 1
