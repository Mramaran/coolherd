import ctypes

from host import fw_ffi as fw

MAX = 224                                   # CH_OUT_MAX


def new():
    q = fw.Outq(); fw.fwlib.outq_init(ctypes.byref(q)); return q

def push(q, topic, line, retain=0):
    return fw.fwlib.outq_push(ctypes.byref(q), topic, None if line is None else line.encode(), retain)

def peek(q):
    p = fw.fwlib.outq_peek(ctypes.byref(q))
    return (p.contents.line.decode(), p.contents.topic, p.contents.retain) if p else None

def pop(q): fw.fwlib.outq_pop(ctypes.byref(q))

def drain(q):
    out = []
    while (it := peek(q)) is not None: out.append(it); pop(q)
    return out


def test_struct_layout_matches_the_c_declaration():
    assert ctypes.sizeof(fw.OutqItem) == MAX + 2
    assert fw.Outq.head.offset == 6 * (MAX + 2) and fw.Outq.count.offset == fw.Outq.head.offset + 1
    assert fw.Outq.dropped.offset % 4 == 0 and ctypes.sizeof(fw.Outq) == fw.Outq.dropped.offset + 4

def test_six_pushes_come_out_in_order_with_topic_and_retain():
    q = new()
    for i in range(6): assert push(q, i, f"L;{i}", i & 1) == 0
    assert drain(q) == [(f"L;{i}", i, i & 1) for i in range(6)] and q.dropped == 0

def test_the_seventh_push_is_refused_and_counted():
    q = new()
    for i in range(6): push(q, 1, f"L;{i}")
    assert push(q, 1, "L;6") == -1 and q.dropped == 1 and q.count == 6
    assert [x[0] for x in drain(q)] == [f"L;{i}" for i in range(6)]

def test_a_223_character_line_is_accepted_and_a_224_one_refused():
    q = new()
    assert push(q, 2, "x" * (MAX - 1)) == 0 and q.dropped == 0
    assert push(q, 2, "x" * MAX) == -1 and q.dropped == 1
    assert peek(q) == ("x" * (MAX - 1), 2, 0) and q.count == 1

def test_null_and_empty_lines_are_refused_and_counted():
    q = new()
    assert push(q, 1, None) == -1 and push(q, 1, "") == -1
    assert q.dropped == 2 and q.count == 0 and peek(q) is None

def test_pop_on_empty_is_harmless():
    q = new(); pop(q); pop(q)
    assert q.count == 0 and q.head == 0 and peek(q) is None
    assert push(q, 3, "A") == 0 and peek(q) == ("A", 3, 0)

def test_order_holds_after_wrap_around():
    q = new()
    for i in range(4): push(q, 1, f"a{i}")
    for i in range(4): assert peek(q)[0] == f"a{i}"; pop(q)
    for i in range(6): assert push(q, 2, f"b{i}", 1) == 0
    assert push(q, 2, "over") == -1 and q.dropped == 1
    assert drain(q) == [(f"b{i}", 2, 1) for i in range(6)]

def test_a_shorter_line_does_not_leak_the_previous_tail():
    q = new()
    for i in range(6): push(q, 1, "y" * 200)
    drain(q)
    assert push(q, 1, "ok") == 0 and peek(q)[0] == "ok"
