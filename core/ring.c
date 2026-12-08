/* Log ring over a storage interface (design 4.5, spec 3.3 "Compact flash log").
   Sequence s lives in block CH_RING_FIRST + (s - 1) % CH_RING_BLOCKS. Ordering never depends on time. */
#include <stddef.h>
#include <stdint.h>
#include <string.h>
#include "coolherd.h"

#define HDR_MARK 0xCu

static uint8_t block_of(uint32_t seq)
{
    return (uint8_t)(CH_RING_FIRST + (seq - 1u) % CH_RING_BLOCKS);
}

/* 1 when the word is programmed; 0 when blank or the check failed. */
static int programmed(const ch_store_t *st, uint8_t b, uint8_t w)
{
    return st->is_blank(st->ctx, b, w) == 0;
}

/* Header of a block that holds sequence seq; 0 when the block does not hold it. */
static int block_hdr(const ch_store_t *st, uint32_t seq, uint32_t *hdr)
{
    uint8_t b;
    uint32_t w0, w1;
    if (seq == 0u) return 0;
    b = block_of(seq);
    if (!programmed(st, b, 0u) || !programmed(st, b, 1u)) return 0;
    if (st->read_word(st->ctx, b, 0u, &w0) != 0 || st->read_word(st->ctx, b, 1u, &w1) != 0) return 0;
    if ((w0 >> 28) != HDR_MARK || w1 != seq) return 0;
    *hdr = w0;
    return 1;
}

static uint32_t window_first(uint32_t top)
{
    return top > CH_RING_BLOCKS - 1u ? top - (CH_RING_BLOCKS - 1u) : 1u;
}

/* hi: newest valid closed sequence; lo: oldest valid closed sequence above top - 62. */
static void bounds(ch_ring_t *r)
{
    uint32_t first, last, s, hdr;
    r->lo = 0u;
    r->hi = 0u;
    if (r->top == 0u) return;
    first = window_first(r->top);
    last = r->open ? r->top - 1u : r->top;
    for (s = last; s >= first && s != 0u; s--) {
        if (block_hdr(r->st, s, &hdr)) { r->hi = s; break; }
    }
    if (r->hi == 0u) return;
    for (s = first; s <= r->hi; s++) {
        if (block_hdr(r->st, s, &hdr)) { r->lo = s; break; }
    }
}

void ring_init(ch_ring_t *r, const ch_store_t *st)
{
    memset(r, 0, sizeof *r);
    r->st = st;
    for (uint8_t b = (uint8_t)CH_RING_FIRST; b < CH_RING_FIRST + CH_RING_BLOCKS; b++) {
        uint32_t w0, w1;
        if (!programmed(st, b, 0u) || !programmed(st, b, 1u)) continue;
        if (st->read_word(st->ctx, b, 0u, &w0) != 0 || st->read_word(st->ctx, b, 1u, &w1) != 0) continue;
        if ((w0 >> 28) != HDR_MARK || w1 == 0u || block_of(w1) != b) continue;
        if (w1 > r->top) r->top = w1;
    }
    bounds(r);
}

void ring_close(ch_ring_t *r)
{
    if (!r->open) return;
    r->open = 0u;
    r->count = 0u;
    bounds(r);
}

/* The sequence is used up only once both header words are programmed, so a failed write leaves no hole. */
static int start_block(ch_ring_t *r, uint32_t slot, uint8_t synced, uint8_t sim)
{
    const ch_store_t *st = r->st;
    uint32_t seq = r->top + 1u;
    uint8_t b;
    int ok;
    if (seq == 0u) return -1;                          /* 2^32 blocks: not reachable in practice */
    b = block_of(seq);
    ring_close(r);
    {
        uint8_t w = 0u;                                /* any programmed word (an interrupted erase): erase again */
        while (w < CH_BLOCK_WORDS && st->is_blank(st->ctx, b, w) == 1) w++;
        if (w < CH_BLOCK_WORDS && st->erase_block(st->ctx, b) != 0) { bounds(r); return -1; }
    }
    ok = st->is_blank(st->ctx, b, 0u) == 1 &&
         st->prog_word(st->ctx, b, 0u, loghdr_pack(slot, synced, sim)) == 0 &&
         st->is_blank(st->ctx, b, 1u) == 1 &&
         st->prog_word(st->ctx, b, 1u, seq) == 0;
    if (!ok) { bounds(r); return -1; }                 /* the erased block no longer counts */
    r->top = seq;
    r->open = 1u;
    r->count = 0u;
    r->synced = synced;
    r->sim = sim;
    bounds(r);
    return 0;
}

int ring_append(ch_ring_t *r, uint32_t slot, uint32_t record, uint8_t synced, uint8_t sim)
{
    const ch_store_t *st;
    uint8_t b, w;
    if (r == NULL || r->st == NULL) return -1;
    st = r->st;
    synced = (uint8_t)(synced != 0u);
    sim = (uint8_t)(sim != 0u);
    if (!r->open || r->count >= CH_BLOCK_RECS || slot != r->last_slot + 1u ||
        synced != r->synced || sim != r->sim) {
        if (start_block(r, slot, synced, sim) != 0 && start_block(r, slot, synced, sim) != 0) {
            r->open = 0u;                              /* one retry: the half-written block is erased first */
            return -1;
        }
    }
    b = block_of(r->top);
    w = (uint8_t)(2u + r->count);
    if (st->is_blank(st->ctx, b, w) != 1) { ring_close(r); return -1; }
    if (st->prog_word(st->ctx, b, w, record) != 0) { ring_close(r); return -1; }
    r->count++;
    r->last_slot = slot;
    return 0;
}

int ring_read(const ch_ring_t *r, uint32_t seq, uint32_t *hdr, uint32_t rec[CH_BLOCK_RECS])
{
    const ch_store_t *st;
    uint8_t b;
    if (r == NULL || r->st == NULL || hdr == NULL || rec == NULL) return -1;
    if (r->lo == 0u || seq < r->lo || seq > r->hi) return -1;
    st = r->st;
    if (!block_hdr(st, seq, hdr)) return -1;
    b = block_of(seq);
    for (uint8_t i = 0; i < CH_BLOCK_RECS; i++) {
        int blank = st->is_blank(st->ctx, b, (uint8_t)(2u + i));
        if (blank < 0) return -1;
        if (blank) rec[i] = 0xFFFFFFFFu;
        else if (st->read_word(st->ctx, b, (uint8_t)(2u + i), &rec[i]) != 0) return -1;
    }
    return 0;
}
