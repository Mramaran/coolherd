/* Data-flash store (design 4.5): the four ch_store_t operations on the RA6E2 data flash through r_flash_hp,
 * instance g_flash (fw/e2/ra_gen/hal_data.c: data_flash_bgo false, callback NULL), so every call blocks until the
 * FCU is done and the driver is back in read mode.
 *
 * The driver is built with parameter checking off (BSP_CFG_PARAM_CHECKING_ENABLE 0, r_flash_hp_cfg.h), so it
 * checks neither "open" nor the address range nor alignment: this file does all three before every call, and only
 * ever passes a 4-byte-aligned data-flash word or a 64-byte-aligned data-flash block. */
#include "hal_data.h"

#include "coolherd.h"
#include "port.h"

#define DF_BASE   0x08000000UL
#define DF_BLOCK  64UL
#define DF_WORD   4UL

_Static_assert(BSP_FEATURE_FLASH_DATA_FLASH_START == DF_BASE, "data flash start (bsp_feature.h L287)");
_Static_assert(BSP_FEATURE_FLASH_HP_DF_BLOCK_SIZE == DF_BLOCK, "data flash erase block (bsp_feature.h L301)");
_Static_assert(BSP_FEATURE_FLASH_HP_DF_WRITE_SIZE == DF_WORD, "data flash program unit (bsp_feature.h L302)");
_Static_assert(BSP_DATA_FLASH_SIZE_BYTES == CH_STORE_BLOCKS * DF_BLOCK, "64 blocks of 64 bytes");
_Static_assert(CH_BLOCK_WORDS * DF_WORD == DF_BLOCK, "16 words per block");

/* Non-static so tools/fw/read_sym.py can read them on the board. */
volatile uint32_t g_store_longest_us;  /* longest single driver call */
volatile uint32_t g_store_last_us;     /* the most recent driver call */
volatile uint32_t g_store_err;         /* the most recent failure: an fsp_err_t (Open included) or STORE_ERR_* */
volatile uint32_t g_store_open;        /* 1 after R_FLASH_HP_Open succeeded */

static uint32_t s_t0;

static void call_start(void)
{
    s_t0 = tick_now_us();
}

static fsp_err_t call_end(fsp_err_t err)
{
    uint32_t us = tick_now_us() - s_t0;
    g_store_last_us = us;
    if (us > g_store_longest_us)
    {
        g_store_longest_us = us;
    }
    if (FSP_SUCCESS != err)
    {
        g_store_err = (uint32_t) err;
    }
    return err;
}

static int word_addr(uint8_t block, uint8_t word, uint32_t *addr)
{
    if (!g_store_open || block >= CH_STORE_BLOCKS || word >= CH_BLOCK_WORDS)
    {
        return -1;
    }
    *addr = (uint32_t) (DF_BASE + DF_BLOCK * block + DF_WORD * word);
    return 0;
}

static int st_is_blank(void *ctx, uint8_t block, uint8_t word)
{
    uint32_t addr;
    flash_result_t res = FLASH_RESULT_BGO_ACTIVE;
    (void) ctx;
    if (0 != word_addr(block, word, &addr))
    {
        return -1;
    }
    call_start();
    fsp_err_t err = call_end(R_FLASH_HP_BlankCheck(&g_flash_ctrl, addr, DF_WORD, &res));
    if (FSP_SUCCESS != err)
    {
        return -1;
    }
    if (FLASH_RESULT_BLANK == res)
    {
        return 1;
    }
    if (FLASH_RESULT_NOT_BLANK == res)
    {
        return 0;
    }
    g_store_err = STORE_ERR_BC_RESULT;
    return -1;
}

static int st_read_word(void *ctx, uint8_t block, uint8_t word, uint32_t *out)
{
    uint32_t addr;
    (void) ctx;
    if (NULL == out || 0 != word_addr(block, word, &addr))
    {
        return -1;
    }
    *out = *(volatile const uint32_t *) addr;
    return 0;
}

static int st_prog_word(void *ctx, uint8_t block, uint8_t word, uint32_t v)
{
    uint32_t addr;
    static uint32_t src;               /* RAM source; the driver copies it 2 bytes at a time (r_flash_hp.c) */
    (void) ctx;
    if (0 != word_addr(block, word, &addr))
    {
        return -1;
    }
    src = v;
    call_start();
    fsp_err_t err = call_end(R_FLASH_HP_Write(&g_flash_ctrl, (uint32_t) &src, addr, DF_WORD));
    if (FSP_SUCCESS != err)
    {
        return -1;
    }
    if (*(volatile const uint32_t *) addr != v)
    {
        g_store_err = STORE_ERR_READBACK;
        return -1;
    }
    return 0;
}

static int st_erase_block(void *ctx, uint8_t block)
{
    uint32_t addr;
    (void) ctx;
    if (0 != word_addr(block, 0U, &addr))
    {
        return -1;
    }
    call_start();
    return FSP_SUCCESS == call_end(R_FLASH_HP_Erase(&g_flash_ctrl, addr, 1U)) ? 0 : -1;
}

int store_init(ch_store_t *out)
{
    if (NULL == out)
    {
        return -1;
    }
    out->ctx         = NULL;
    out->is_blank    = st_is_blank;
    out->read_word   = st_read_word;
    out->prog_word   = st_prog_word;
    out->erase_block = st_erase_block;
    if (!g_store_open)
    {
        /* Open once: with parameter checking off a second Open would not return FSP_ERR_ALREADY_OPEN. */
        fsp_err_t err = R_FLASH_HP_Open(&g_flash_ctrl, &g_flash_cfg);
        if (FSP_SUCCESS != err)
        {
            g_store_err = (uint32_t) err;
            return -1;
        }
        g_store_open = 1U;
    }
    return 0;
}

uint32_t store_longest_us(void)
{
    return g_store_longest_us;
}

uint32_t store_last_us(void)
{
    return g_store_last_us;
}

uint32_t store_last_err(void)
{
    return g_store_err;
}
