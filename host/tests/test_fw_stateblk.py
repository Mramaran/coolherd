import ctypes
import zlib

import pytest

from host import fw_ffi as fw
from host.link.flash import Flash, BLOCKS, WORDS
from host.node_ffi import ERASE_BLOCK, PROG_WORD, Store, make_store

L = fw.fwlib


def crc(words):
    arr = (ctypes.c_uint32 * len(words))(*words)
    return L.sb_crc32(arr, len(words))

def pack(gen, boot, wdt, ack):
    d = fw.SbData(gen, boot, wdt, ack); w = (ctypes.c_uint32 * 16)()
    L.sb_pack(ctypes.byref(d), w); return list(w)

def unpack(words):
    w = (ctypes.c_uint32 * 16)(*words); d = fw.SbData()
    r = L.sb_unpack(w, ctypes.byref(d)); return r, (d.generation, d.boot_count, d.wdt_count, d.ack)


class Cut:
    """A ch_store_t over a Flash whose prog_word returns -1 (programming nothing) from the cut-th call on,
    and whose erase_block can be made to fail without erasing."""
    def __init__(self, flash, cut=None, erase_fails=False):
        self.flash = flash
        self.calls = 0
        self.cut = cut
        self.erase_fails = erase_fails
        self.store, self._base = make_store(flash)
        base_prog, base_erase = self._base[2], self._base[3]

        def prog(ctx, b, w, v):
            n = self.calls; self.calls += 1
            if self.cut is not None and n >= self.cut: return -1
            return base_prog(ctx, b, w, v)

        def erase(ctx, b):
            if self.erase_fails: return -1
            return base_erase(ctx, b)

        self._cbs = (self._base[0], self._base[1], PROG_WORD(prog), ERASE_BLOCK(erase))
        self.store = Store(None, *self._cbs)

    def ref(self): return ctypes.byref(self.store)


def load(c):
    d = fw.SbData(); r = L.sb_load(c.ref(), ctypes.byref(d)); return r, (d.generation, d.boot_count, d.wdt_count, d.ack)

def save(c, boot, wdt, ack):
    d = fw.SbData(0, boot, wdt, ack); r = L.sb_save(c.ref(), ctypes.byref(d)); return r, d.generation

def valid_blocks(flash):
    out = []
    for b in (0, 1):
        if all(not flash.is_blank(b, w) for w in range(WORDS)):
            r, _ = unpack(flash.words[b * WORDS:(b + 1) * WORDS])
            if r == 0: out.append(b)
    return out

def others(flash):
    return (list(flash.words[2 * WORDS:]), list(flash.blank[2 * WORDS:]))

def clean(flash):
    assert flash.errors == [] and flash.blank_reads == 0


def test_crc32_matches_zlib_over_little_endian_bytes():
    for words in ([1, 2, 3], [0xFFFFFFFF, 0, 0x12345678], [0xC57A0100, 7, 9]):
        raw = b"".join(w.to_bytes(4, "little") for w in words)
        assert crc(words) == zlib.crc32(raw)

def test_pack_layout_and_round_trip():
    w = pack(5, 6, 7, 8)
    assert w[0] == (0xC57A << 16) | (1 << 8) and w[1:5] == [5, 6, 7, 8] and w[5:15] == [0] * 10
    assert w[15] == zlib.crc32(b"".join(x.to_bytes(4, "little") for x in w[:15]))
    assert unpack(w) == (0, (5, 6, 7, 8))
    assert unpack(pack(0xFFFFFFFF, 0xFFFFFFFF, 0, 0xFFFFFFFF))[0] == 0

def test_any_single_flipped_bit_fails_unpack():
    w = pack(3, 4, 5, 6)
    for i in range(16):
        for b in range(32):
            v = list(w); v[i] ^= 1 << b
            assert unpack(v)[0] == -1, (i, b)

def test_load_on_empty_flash_is_minus_one_without_blank_reads():
    f = Flash(); c = Cut(f)
    assert load(c)[0] == -1
    clean(f)

def test_saves_alternate_blocks_0_1_0_and_load_returns_the_latest():
    f = Flash(); c = Cut(f)
    snap = others(f)
    assert save(c, 1, 0, 10) == (0, 1) and valid_blocks(f) == [0] and load(c) == (0, (1, 1, 0, 10))
    assert save(c, 2, 0, 11) == (0, 2) and valid_blocks(f) == [0, 1] and load(c) == (0, (2, 2, 0, 11))
    assert f.words[WORDS + 1] == 2
    assert save(c, 3, 1, 12) == (0, 3) and load(c) == (0, (3, 3, 1, 12))
    assert f.words[1] == 3 and f.words[WORDS + 1] == 2           # block 0 rewritten, block 1 kept
    assert others(f) == snap
    clean(f)

def test_load_survives_a_restart_from_the_flash_contents():
    f = Flash(); c = Cut(f)
    save(c, 1, 0, 1); save(c, 2, 0, 2)
    assert load(Cut(f)) == (0, (2, 2, 0, 2))
    clean(f)

def test_load_picks_the_higher_generation_whichever_block_holds_it():
    f = Flash(); c = Cut(f)
    save(c, 1, 0, 1); save(c, 2, 0, 2); save(c, 3, 0, 3)          # block 0 holds generation 3
    assert load(c)[1][0] == 3
    clean(f)

def test_a_corrupt_newest_copy_falls_back_to_the_other():
    f = Flash(); c = Cut(f)
    save(c, 1, 0, 1); save(c, 2, 0, 2)
    f.words[WORDS + 4] ^= 1                                       # damage generation 2's ack word
    assert load(c) == (0, (1, 1, 0, 1))
    clean(f)

@pytest.mark.parametrize("prior", [0, 1, 2])
@pytest.mark.parametrize("k", range(0, 17))
def test_power_cut_after_k_programmed_words(prior, k):
    f = Flash(); c = Cut(f)
    for i in range(prior): assert save(c, i + 1, 0, 100 + i)[0] == 0
    before = load(c)
    snap = others(f)
    c.calls = 0; c.cut = k
    r, _ = save(c, 50, 4, 77)
    if k < 16:
        assert r != 0
        assert load(c) == before                                  # previous copy, or none when prior == 0
    else:
        assert r == 0 and load(c) == (0, (prior + 1, 50, 4, 77))
    assert others(f) == snap
    # power returns: a fresh store, then the next full save succeeds without a rule violation
    c2 = Cut(f)
    if k < 16: assert load(c2) == before
    assert save(c2, 60, 5, 88) == (0, prior + 1 + (k == 16))
    assert load(c2) == (0, (prior + 1 + (k == 16), 60, 5, 88))
    assert others(f) == snap
    clean(f)

@pytest.mark.parametrize("prior", [1, 2, 3])
def test_failed_erase_then_recovery(prior):
    f = Flash(); c = Cut(f)
    for i in range(prior): save(c, i + 1, 0, i)
    before = load(c)
    c.erase_fails = True
    r, _ = save(c, 9, 9, 9)
    if prior >= 2: assert r != 0                                  # the target block is non-blank, its erase fails
    else: assert r == 0                                           # blank target: no erase needed
    if r != 0: assert load(c) == before
    c2 = Cut(f)
    assert save(c2, 60, 5, 88)[0] == 0 and load(c2)[1][1:] == (60, 5, 88)
    clean(f)

def test_cut_between_erase_and_first_word():
    f = Flash(); c = Cut(f)
    save(c, 1, 0, 1); save(c, 2, 0, 2); save(c, 3, 0, 3)          # next target is block 1, non-blank
    before = load(c)
    c.calls = 0; c.cut = 0
    assert save(c, 9, 9, 9)[0] != 0
    assert all(f.is_blank(1, w) for w in range(WORDS))            # erased, nothing programmed
    assert load(c) == before
    c2 = Cut(f)
    assert save(c2, 4, 0, 4)[0] == 0 and load(c2) == (0, (4, 4, 0, 4))
    clean(f)

def test_blocks_2_to_63_are_never_touched():
    f = Flash(); c = Cut(f); snap = others(f)
    for i in range(7): save(c, i, i, i)
    assert others(f) == snap and len(snap[0]) == (BLOCKS - 2) * WORDS
    clean(f)
