#include "stateblk.h"

uint32_t sb_crc32(const uint32_t *words, uint8_t n)
{
    uint32_t c = 0xFFFFFFFFu;
    for (uint8_t i = 0; i < n; i++) {
        for (uint8_t b = 0; b < 4u; b++) {                      /* little-endian byte order, independent of the CPU */
            c ^= (words[i] >> (8u * b)) & 0xFFu;
            for (uint8_t k = 0; k < 8u; k++) c = (c >> 1) ^ (0xEDB88320u & (0u - (c & 1u)));
        }
    }
    return ~c;
}

void sb_pack(const sb_data_t *d, uint32_t out[SB_WORDS])
{
    for (uint8_t i = 0; i < SB_WORDS; i++) out[i] = 0u;
    out[0] = (SB_MAGIC << 16) | (SB_VERSION << 8);
    out[1] = d->generation;
    out[2] = d->boot_count;
    out[3] = d->wdt_count;
    out[4] = d->ack;
    out[SB_WORDS - 1u] = sb_crc32(out, (uint8_t)(SB_WORDS - 1u));
}

int sb_unpack(const uint32_t in[SB_WORDS], sb_data_t *out)
{
    if (in[0] != ((SB_MAGIC << 16) | (SB_VERSION << 8))) return -1;
    if (in[SB_WORDS - 1u] != sb_crc32(in, (uint8_t)(SB_WORDS - 1u))) return -1;
    out->generation = in[1];
    out->boot_count = in[2];
    out->wdt_count = in[3];
    out->ack = in[4];
    return 0;
}

/* 0 and *d filled when block b holds a complete valid copy; -1 otherwise (including any store error). */
static int read_copy(const ch_store_t *st, uint8_t b, sb_data_t *d)
{
    uint32_t w[SB_WORDS];
    for (uint8_t i = 0; i < SB_WORDS; i++)
        if (st->is_blank(st->ctx, b, i) != 0) return -1;        /* blank (1) or error (<0): never read */
    for (uint8_t i = 0; i < SB_WORDS; i++)
        if (st->read_word(st->ctx, b, i, &w[i]) != 0) return -1;
    return sb_unpack(w, d);
}

/* newest valid copy: its block, or -1 when none */
static int newest(const ch_store_t *st, sb_data_t *out)
{
    sb_data_t c[2];
    int ok0 = read_copy(st, 0u, &c[0]) == 0;
    int ok1 = read_copy(st, 1u, &c[1]) == 0;
    if (!ok0 && !ok1) return -1;
    int pick = (ok0 && ok1) ? (c[1].generation > c[0].generation ? 1 : 0) : (ok1 ? 1 : 0);
    *out = c[pick];
    return pick;
}

int sb_load(const ch_store_t *st, sb_data_t *out)
{
    sb_data_t d;
    if (newest(st, &d) < 0) return -1;
    *out = d;
    return 0;
}

int sb_save(const ch_store_t *st, sb_data_t *d)
{
    sb_data_t cur;
    int n = newest(st, &cur);
    uint8_t target = (n == 1) ? 0u : (n == 0 ? 1u : 0u);
    d->generation = (n < 0) ? 1u : cur.generation + 1u;

    int dirty = 0;
    for (uint8_t i = 0; i < SB_WORDS; i++) {
        int r = st->is_blank(st->ctx, target, i);
        if (r < 0) return -1;
        if (r == 0) dirty = 1;
    }
    if (dirty && st->erase_block(st->ctx, target) != 0) return -1;

    uint32_t w[SB_WORDS];
    sb_pack(d, w);
    for (uint8_t i = 0; i < SB_WORDS; i++) {
        if (st->is_blank(st->ctx, target, i) != 1) return -1;
        if (st->prog_word(st->ctx, target, i, w[i]) != 0) return -1;
    }
    return 0;
}
