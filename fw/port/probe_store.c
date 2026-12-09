/* hal_entry of the data-flash probe ra6e2-p4 (Task 12 Step 1, check F2), built instead of main_loop.c by
 *   make fw FWNAME=ra6e2-p4 PROBE=store
 * On its own it only counts ticks and blinks the LEDs (as probe p1). Each time the host (tools/fw/probe_cmd.py)
 * writes a non-zero g_probe_cmd it runs exactly one step, writes g_probe_res (and g_probe_val, g_probe_us,
 * g_probe_map), sets g_probe_cmd back to 0 and then increments g_probe_seq.
 *
 *   1  blank check block 63 word 0           res 1 blank, 0 programmed, -1 error
 *   2  program 0xC0FFEE01 into block 63 w 0  res 0 ok, -1 error, -4 refused: the word is not blank (nothing written)
 *   3  read block 63 word 0                  res 0 ok (the word in g_probe_val), -1 error
 *   4  erase block 63                        res 0 ok, -1 error
 *   5  blank check the 16 words of block 63  res count of blank words (bit w of g_probe_map[0] set = blank), -1 error
 *   6  blank check all 1024 words            res count of blank words (bit i%32 of g_probe_map[i/32]), -1 error
 *   other                                    res -2, nothing touched
 * Commands 2 and 4 are the only writes and touch block 63 only; nothing here addresses blocks 0..62 except the
 * read-only blank checks of command 6. g_probe_us is the longest single flash call of the step. */
#include "hal_data.h"

#include "coolherd.h"
#include "port.h"

#define PROBE_BLOCK 63U
#define PROBE_WORD  0U
#define PROBE_VALUE 0xC0FFEE01UL
#define PROBE_MAGIC 0x74733470UL       /* "p4st": tools/fw/probe_cmd.py checks it before it writes anything */

volatile uint32_t g_ticks;

volatile uint32_t g_probe_magic = PROBE_MAGIC;
volatile uint32_t g_probe_cmd;
volatile int32_t  g_probe_res = -3;    /* -3 until the first step */
volatile uint32_t g_probe_seq;
volatile uint32_t g_probe_val;
volatile uint32_t g_probe_us;
volatile uint32_t g_probe_map[CH_STORE_BLOCKS * CH_BLOCK_WORDS / 32U];
volatile int32_t  g_probe_init;        /* store_init: 0 ok, -1 failed (g_store_err holds the FSP error) */

static ch_store_t s_st;
static uint32_t   s_step_us;

static void note_us(void)
{
    uint32_t us = store_last_us();
    if (us > s_step_us)
    {
        s_step_us = us;
    }
}

static int32_t blank_count(uint8_t first, uint8_t blocks)
{
    int32_t n = 0;
    for (uint32_t i = 0U; i < sizeof g_probe_map / sizeof g_probe_map[0]; i++)
    {
        g_probe_map[i] = 0U;
    }
    for (uint8_t b = 0U; b < blocks; b++)
    {
        for (uint8_t w = 0U; w < CH_BLOCK_WORDS; w++)
        {
            int r = s_st.is_blank(s_st.ctx, (uint8_t) (first + b), w);
            note_us();
            if (r < 0)
            {
                return -1;
            }
            if (r)
            {
                uint32_t i = (uint32_t) b * CH_BLOCK_WORDS + w;
                g_probe_map[i / 32U] |= 1UL << (i % 32U);
                n++;
            }
        }
    }
    return n;
}

static int32_t run(uint32_t cmd)
{
    int r;
    switch (cmd)
    {
    case 1U:
        r = s_st.is_blank(s_st.ctx, PROBE_BLOCK, PROBE_WORD);
        note_us();
        return r;
    case 2U:
        r = s_st.is_blank(s_st.ctx, PROBE_BLOCK, PROBE_WORD);
        note_us();
        if (1 != r)
        {
            return r < 0 ? -1 : -4;
        }
        r = s_st.prog_word(s_st.ctx, PROBE_BLOCK, PROBE_WORD, PROBE_VALUE);
        note_us();
        return r;
    case 3U:
    {
        uint32_t v = 0U;
        r = s_st.read_word(s_st.ctx, PROBE_BLOCK, PROBE_WORD, &v);
        g_probe_val = v;
        return r;
    }
    case 4U:
        r = s_st.erase_block(s_st.ctx, PROBE_BLOCK);
        note_us();
        return r;
    case 5U:
        return blank_count(PROBE_BLOCK, 1U);
    case 6U:
        return blank_count(0U, CH_STORE_BLOCKS);
    default:
        return -2;
    }
}

void hal_entry(void)
{
    (void) g_probe_magic;              /* a volatile read, so --gc-sections keeps the word the host checks */
    bio_init();
    tick_init();
    g_probe_init = store_init(&s_st);
    for (;;)
    {
        bio_wdt_refresh();
        if (tick_take())
        {
            uint32_t t = g_ticks + 1U;
            g_ticks = t;
            bio_leds((uint8_t) ((t / 5U) & 1U), (uint8_t) !((t / 5U) & 1U));
        }

        uint32_t cmd = g_probe_cmd;
        if (0U != cmd)
        {
            s_step_us = 0U;
            int32_t res = (cmd >= 1U && cmd <= 6U && 0 != g_probe_init) ? -1 : run(cmd);
            g_probe_us = s_step_us;
            g_probe_res = res;
            g_probe_cmd = 0U;
            __DMB();
            g_probe_seq = g_probe_seq + 1U;
        }
    }
}
