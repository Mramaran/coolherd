/* Two-copy state block in data-flash blocks 0 and 1 (design 4.6): boot counter, watchdog-reset counter and
 * acknowledged log sequence. Portable C: no OS or hardware headers, no malloc; also built for the PC as
 * build/libchfw.so and tested through ctypes against host/link/flash.py. */
#ifndef STATEBLK_H
#define STATEBLK_H

#include <stdint.h>

#include "coolherd.h"

#define SB_WORDS   16u
#define SB_MAGIC   0xC57Au
#define SB_VERSION 1u

typedef struct { uint32_t generation, boot_count, wdt_count, ack; } sb_data_t;

/* CRC-32, reflected polynomial 0xEDB88320, initial and final XOR 0xFFFFFFFF, over the words' little-endian bytes */
uint32_t sb_crc32(const uint32_t *words, uint8_t n);
/* word 0 magic<<16 | version<<8, 1 generation, 2 boot_count, 3 wdt_count, 4 ack, 5..14 zero, 15 CRC of 0..14 */
void sb_pack(const sb_data_t *d, uint32_t out[SB_WORDS]);
/* 0 ok; -1 bad magic, version or CRC (out untouched) */
int  sb_unpack(const uint32_t in[SB_WORDS], sb_data_t *out);
/* 0 ok (copy with the higher generation); -1 no valid copy (out untouched). Reads a block only if all 16 words are non-blank */
int  sb_load(const ch_store_t *st, sb_data_t *out);
/* Sets d->generation to newest valid + 1 (1 when none) and writes it to the block not holding the newest valid
 * copy (block 0 when none). Erases that block first if any word is non-blank, then programs words 0..15 in
 * order, each after a blank check. 0 ok; -1 on any store failure (the newest valid copy is never touched). */
int  sb_save(const ch_store_t *st, sb_data_t *d);

#endif
