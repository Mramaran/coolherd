from host import coolherd_ffi as ch
from host.link.flash import Flash
from host.node_ffi import Ring

BLANK = 0xFFFFFFFF
def rec(i): return ch.lib.logrec_pack(80.0, 81.0, 50.0, 15, i % 8, 0)

def test_flash_model_enforces_the_rules(tmp_path):
    f = Flash(str(tmp_path / "f.bin"))
    assert f.is_blank(5, 0) and f.prog(5, 0, 7) and not f.is_blank(5, 0) and f.read(5, 0) == 7
    assert not f.prog(5, 0, 9) and f.read(5, 0) == 7 and len(f.errors) == 1
    assert f.read(5, 1) == 0x5A5A5A5A and f.blank_reads == 1
    g = Flash(str(tmp_path / "f.bin"))
    assert g.read(5, 0) == 7 and g.is_blank(5, 1)
    g.erase(5); assert g.is_blank(5, 0)

def test_first_block_has_sequence_1_and_the_documented_header():
    f = Flash(); r = Ring(f)
    for i in range(3): assert r.append(1834874 + i, rec(i), 1, 1) == 0
    assert (r.lo, r.hi) == (0, 0)                              # an open block is not offered
    r.close()
    assert (r.lo, r.hi) == (1, 1)
    hdr, words = r.read(1)
    assert hdr == 0xCC1BFF7A and words == [rec(0), rec(1), rec(2)] + [BLANK] * 11 and f.errors == []

def test_a_block_closes_when_full_on_a_slot_gap_and_on_a_flag_change():
    f = Flash(); r = Ring(f)
    for i in range(15): r.append(100 + i, rec(i), 1, 0)        # 14 fill block 1, the 15th opens block 2
    assert r.hi == 1
    r.append(200, rec(0), 1, 0)                                # slot gap -> block 3
    assert r.hi == 2 and r.read(2)[0] == ch.lib.loghdr_pack(114, 1, 0)
    r.append(201, rec(1), 1, 1)                                # source changed -> block 4
    r.append(202, rec(2), 0, 1)                                # sync flag changed -> block 5
    assert r.hi == 4
    r.close(); r.close()                                       # the second close finds nothing open
    assert r.hi == 5 and f.errors == []

def test_the_ring_keeps_the_newest_62_blocks():
    f = Flash(); r = Ring(f)
    for b in range(70):
        r.append(1000 * b, rec(b), 1, 0); r.close()
    assert (r.lo, r.hi) == (9, 70) and r.read(8) is None
    assert r.read(9)[0] == ch.lib.loghdr_pack(8000, 1, 0) and f.errors == []

def test_a_reboot_continues_after_the_highest_sequence_and_never_reopens_a_block():   # Review Focus 2
    f = Flash(); r = Ring(f)
    for i in range(3): r.append(100 + i, rec(i), 1, 0)          # block 1 left open: power cut
    r2 = Ring(f)
    assert (r2.lo, r2.hi) == (1, 1)
    r2.append(103, rec(3), 1, 0); r2.close()                    # the next slot, and still a new block
    assert r2.hi == 2 and r2.read(1)[1][:4] == [rec(0), rec(1), rec(2), BLANK] and f.errors == []

def test_a_torn_header_is_ignored_and_its_block_reused():       # Review Focus 2
    f = Flash(); r = Ring(f)
    r.append(100, rec(0), 1, 0); r.close()
    f.prog(3, 0, ch.lib.loghdr_pack(101, 1, 0))                 # sequence 2's block: word 0 written, word 1 not
    r2 = Ring(f)
    assert r2.hi == 1
    r2.append(101, rec(1), 1, 0); r2.close()
    assert r2.hi == 2 and r2.read(2)[1][0] == rec(1) and f.errors == []

def test_blank_cells_are_never_read():
    f = Flash(); r = Ring(f)
    r.append(100, rec(0), 1, 0); r.close(); r.read(1); Ring(f).read(1)
    assert f.blank_reads == 0

def test_a_block_left_half_erased_is_erased_again_before_use():   # final review, minor 4 (Plan 3 risk)
    f = Flash(); r = Ring(f)
    r.append(100, rec(0), 1, 0); r.close()
    f.prog(3, 5, 0x12345678)                                   # sequence 2's block: header blank, a stale record left
    r.append(101, rec(1), 1, 0); r.close()
    assert r.read(2)[1] == [rec(1)] + [BLANK] * 13 and f.errors == []
