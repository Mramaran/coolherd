/*
 * HS4001 bring-up test for the BGK-RA6E2, run from SRAM (flash is not touched).
 *
 * The I2C bus is bit-banged on P100/P101 because the pin roles (SCL vs SDA) and
 * the IIC channel are not confirmed for this board. The test tries both pin
 * orders, scans 0x08..0x77, then measures repeatedly at the sensor's address.
 * Results go to g_res at 0x20000000; run.sh reads them with J-Link.
 *
 * Register facts (renesas/fsp master, R7FA6E2BB.h, read 2026-12-08):
 *   R_PORT1 0x40080020: PCNTR1 +0 (PDR[15:0], PODR[31:16]), PCNTR2 +4 (PIDR[15:0])
 *   R_PFS   0x40080800: PmnPFS = base + m*0x40 + n*4; PCR bit 4, PDR bit 2, PMR bit 16
 *   R_PMISC 0x40080D00: PWPR +3; B0WI bit 7, PFSWE bit 6
 * HS400x protocol (renesas/fsp rm_hs400x.c): 0xF5 = no-hold measure of RH and T;
 *   read 5 bytes RH[2] T[2] CRC; 14-bit values (top 2 bits masked);
 *   CRC-8 poly 0x1D init 0xFF over the 4 data bytes;
 *   RH = raw*100/16383, T = raw*165/16383 - 40.
 */
#include <stdint.h>

#define PORT1_PCNTR1 (*(volatile uint32_t *)0x40080020u)
#define PORT1_PCNTR2 (*(volatile uint32_t *)0x40080024u)
#define PFS_P100     (*(volatile uint32_t *)0x40080840u)
#define PFS_P101     (*(volatile uint32_t *)0x40080844u)
#define PMISC_PWPR   (*(volatile uint8_t  *)0x40080D03u)

#define HS_CMD_MEASURE_NOHOLD 0xF5u
#define HS_EXPECTED_ADDR      0x54u   /* HS400x default; the scan decides, not this */

enum stage {
    ST_START = 1, ST_SCANNED = 2, ST_NO_DEVICE = 3, ST_MEASURING = 4
};

struct result {
    uint32_t magic;          /* 0xC0011E01 once the program has started */
    uint32_t stage;
    uint32_t idle_levels;    /* bit0 = P100 high, bit1 = P101 high, with both released */
    uint32_t found[2][4];    /* ACK bitmap per pin order: [order][addr/32] */
    uint32_t order;          /* 0: SCL=P100 SDA=P101, 1: SCL=P101 SDA=P100, 0xFF none */
    uint32_t addr;
    uint32_t n_ok;
    uint32_t n_crc_err;
    uint32_t n_nack;         /* command write not acknowledged */
    uint32_t n_timeout;      /* result never became ready */
    uint32_t raw_lo;         /* bytes 0..3 of the last read */
    uint32_t raw_hi;         /* byte 4 (CRC) and computed CRC << 8 */
    int32_t  t_c100;         /* last good temperature, degC * 100 */
    int32_t  rh_100;         /* last good humidity, %RH * 100 */
    uint32_t polls_last;     /* read attempts before the last result was ready */
    uint32_t heartbeat;
};

__attribute__((section(".result"))) volatile struct result g_res;

static uint32_t scl_mask, sda_mask;

static void delay(uint32_t n) { for (volatile uint32_t i = 0; i < n; i++) { } }
#define HALF 100u

/* Open-drain emulation: PODR stays 0, PDR=1 pulls low, PDR=0 releases. */
static void line_low(uint32_t m)  { PORT1_PCNTR1 = (PORT1_PCNTR1 & ~(m << 16)) | m; }
static void line_rel(uint32_t m)  { PORT1_PCNTR1 &= ~m; }
static int  line_read(uint32_t m) { return (PORT1_PCNTR2 & m) != 0; }

static int scl_release_wait(void)
{
    line_rel(scl_mask);
    for (uint32_t i = 0; i < 100000u; i++) {   /* clock stretching */
        if (line_read(scl_mask)) return 1;
    }
    return 0;
}

static void i2c_start(void)
{
    line_rel(sda_mask); scl_release_wait(); delay(HALF);
    line_low(sda_mask); delay(HALF);
    line_low(scl_mask); delay(HALF);
}

static void i2c_stop(void)
{
    line_low(sda_mask); delay(HALF);
    scl_release_wait(); delay(HALF);
    line_rel(sda_mask); delay(HALF);
}

/* Returns 1 if the byte was acknowledged. */
static int i2c_write(uint8_t b)
{
    for (int i = 7; i >= 0; i--) {
        if (b & (1u << i)) line_rel(sda_mask); else line_low(sda_mask);
        delay(HALF);
        scl_release_wait(); delay(HALF);
        line_low(scl_mask);
    }
    line_rel(sda_mask); delay(HALF);
    scl_release_wait(); delay(HALF);
    int ack = !line_read(sda_mask);
    line_low(scl_mask); delay(HALF);
    return ack;
}

static uint8_t i2c_read(int ack)
{
    uint8_t b = 0;
    line_rel(sda_mask);
    for (int i = 7; i >= 0; i--) {
        delay(HALF);
        scl_release_wait(); delay(HALF);
        if (line_read(sda_mask)) b |= (uint8_t)(1u << i);
        line_low(scl_mask);
    }
    if (ack) line_low(sda_mask); else line_rel(sda_mask);
    delay(HALF);
    scl_release_wait(); delay(HALF);
    line_low(scl_mask);
    line_rel(sda_mask); delay(HALF);
    return b;
}

static void bus_recover(void)
{
    line_rel(sda_mask);
    for (int i = 0; i < 9 && !line_read(sda_mask); i++) {
        line_low(scl_mask); delay(HALF);
        scl_release_wait(); delay(HALF);
    }
    i2c_stop();
}

static void use_order(uint32_t order)
{
    scl_mask = order ? (1u << 1) : (1u << 0);
    sda_mask = order ? (1u << 0) : (1u << 1);
}

static uint8_t crc8_hs400x(const uint8_t *p, int n)
{
    uint8_t crc = 0xFF;
    for (int i = 0; i < n; i++) {
        crc ^= p[i];
        for (int j = 0; j < 8; j++) crc = (crc & 0x80) ? (uint8_t)((crc << 1) ^ 0x1D) : (uint8_t)(crc << 1);
    }
    return crc;
}

static void pins_init(void)
{
    PMISC_PWPR = 0x00;              /* clear B0WI */
    PMISC_PWPR = 0x40;              /* set PFSWE */
    PFS_P100 = (1u << 4);           /* GPIO input, internal pull-up, PODR 0 */
    PFS_P101 = (1u << 4);
    PMISC_PWPR = 0x00;
    PMISC_PWPR = 0x80;              /* lock again */
    PORT1_PCNTR1 &= ~((1u << 0) | (1u << 1) | (1u << 16) | (1u << 17));
}

static void measure_once(void)
{
    uint8_t a = (uint8_t)g_res.addr;

    i2c_start();
    if (!i2c_write((uint8_t)(a << 1)) || !i2c_write(HS_CMD_MEASURE_NOHOLD)) {
        i2c_stop(); g_res.n_nack++; return;
    }
    i2c_stop();

    for (uint32_t poll = 1; poll <= 200u; poll++) {
        delay(20000u);
        i2c_start();
        if (i2c_write((uint8_t)((a << 1) | 1u))) {
            uint8_t d[5];
            for (int i = 0; i < 5; i++) d[i] = i2c_read(i < 4);
            i2c_stop();
            uint8_t crc = crc8_hs400x(d, 4);
            g_res.raw_lo = (uint32_t)d[0] | ((uint32_t)d[1] << 8) | ((uint32_t)d[2] << 16) | ((uint32_t)d[3] << 24);
            g_res.raw_hi = (uint32_t)d[4] | ((uint32_t)crc << 8);
            g_res.polls_last = poll;
            if (crc != d[4]) { g_res.n_crc_err++; return; }
            int32_t rh_raw = (int32_t)((((uint32_t)d[0] & 0x3Fu) << 8) | d[1]);
            int32_t t_raw  = (int32_t)((((uint32_t)d[2] & 0x3Fu) << 8) | d[3]);
            g_res.rh_100 = (rh_raw * 10000) / 16383;
            g_res.t_c100 = (t_raw * 16500) / 16383 - 4000;
            g_res.n_ok++;
            return;
        }
        i2c_stop();
    }
    g_res.n_timeout++;
}

__attribute__((noreturn, used)) void _start(void)
{
    __asm volatile ("cpsid i");
    extern uint32_t __bss_start__, __bss_end__;
    for (uint32_t *p = &__bss_start__; p < &__bss_end__; p++) *p = 0;

    g_res.magic = 0xC0011E01u;
    g_res.stage = ST_START;
    g_res.order = 0xFFu;
    pins_init();
    delay(200000u);
    g_res.idle_levels = PORT1_PCNTR2 & 3u;

    for (uint32_t o = 0; o < 2; o++) {
        use_order(o);
        bus_recover();
        for (uint32_t a = 0x08; a <= 0x77; a++) {
            i2c_start();
            int ack = i2c_write((uint8_t)(a << 1));
            i2c_stop();
            if (ack) g_res.found[o][a >> 5] |= 1u << (a & 31u);
            delay(HALF);
        }
    }
    g_res.stage = ST_SCANNED;

    /* Prefer the expected address in either order, else the first device found. */
    for (uint32_t o = 0; o < 2 && g_res.order == 0xFFu; o++)
        if (g_res.found[o][HS_EXPECTED_ADDR >> 5] & (1u << (HS_EXPECTED_ADDR & 31u))) {
            g_res.order = o; g_res.addr = HS_EXPECTED_ADDR;
        }
    for (uint32_t o = 0; o < 2 && g_res.order == 0xFFu; o++)
        for (uint32_t a = 0x08; a <= 0x77 && g_res.order == 0xFFu; a++)
            if (g_res.found[o][a >> 5] & (1u << (a & 31u))) { g_res.order = o; g_res.addr = a; }

    if (g_res.order == 0xFFu) {
        g_res.stage = ST_NO_DEVICE;
        for (;;) { g_res.heartbeat++; delay(100000u); }
    }

    use_order(g_res.order);
    g_res.stage = ST_MEASURING;
    for (;;) {
        measure_once();
        g_res.heartbeat++;
        delay(500000u);
    }
}
