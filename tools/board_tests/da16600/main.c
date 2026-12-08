/*
 * DA16600 UART bring-up test for the BGK-RA6E2, run from SRAM (flash is not touched).
 *
 * Sends "ATZ\r" on SCI9 (P109/P110 set to PSEL 5; on RA6E2 the only PSEL-5 SCI is SCI9)
 * at 115200 8N1 and looks for "OK". The clock is the reset source MOCO with ICLK and
 * PCLKA set to /1 (nominal 8 MHz, not measured). Because MOCO accuracy is not known
 * here, the bit-rate modulation value is swept around nominal; an "OK" proves the rate.
 * The module's reset pin is not known, so it is not driven.
 *
 * Sources (renesas/fsp master, read 2026-12-08):
 *   R7FA6E2BB.h: SCI9 0x40118900; SMR+0 BRR+1 SCR+2 TDR+3 SSR+4 RDR+5 SEMR+7 MDDR+0x12 FCR+0x14
 *     SCR TE5 RE4; SSR TDRE7 RDRF6 ORER5 FER4 PER3; SEMR BGDM6 ABCS4 BRME2
 *     SCKDIVCR 0x4001E020 (ICK 26:24, PCKA 14:12; code 0 = /1); PRCR 0x4001E3FE key 0xA5
 *   bsp_module_stop.h: SCIn = MSTPCRB bit (31-n); MSTPCRB 0x40084004
 *   bsp_feature.h (ra6e2): SCI channels mask 0x0201 (SCI0, SCI9); reset SCKDIVCR 0x22002222, SCKSCR MOCO
 *   r_sci_uart.c: coefficient 8 row = {BGDM 1, ABCS 1}; MDDR = coef*baud*256*(BRR+1)/PCLK
 *   rm_at_transport_da16xxx_uart.c: default 115200, "ATZ\r", reply matched by substring "OK"
 *   r_ioport.h: PSEL 5 = SCI1/3/5/7/9
 */
#include <stdint.h>

#define REG8(a)  (*(volatile uint8_t  *)(a))
#define REG16(a) (*(volatile uint16_t *)(a))
#define REG32(a) (*(volatile uint32_t *)(a))

#define PRCR      REG16(0x4001E3FEu)
#define SCKDIVCR  REG32(0x4001E020u)
#define MSTPCRB   REG32(0x40084004u)
#define PFS_P109  REG32(0x40080864u)
#define PFS_P110  REG32(0x40080868u)
#define PWPR      REG8(0x40080D03u)

#define SCI9      0x40118900u
#define SMR       REG8(SCI9 + 0x00u)
#define BRR       REG8(SCI9 + 0x01u)
#define SCR       REG8(SCI9 + 0x02u)
#define TDR       REG8(SCI9 + 0x03u)
#define SSR       REG8(SCI9 + 0x04u)
#define RDR       REG8(SCI9 + 0x05u)
#define SEMR      REG8(SCI9 + 0x07u)
#define MDDR      REG8(SCI9 + 0x12u)
#define FCR       REG16(SCI9 + 0x14u)

#define SSR_TDRE 0x80u
#define SSR_RDRF 0x40u
#define SSR_ERR  0x38u

#define N_TRY 9
static const uint8_t k_mddr[N_TRY] = {236, 232, 240, 228, 244, 224, 248, 220, 252};

struct result {
    uint32_t magic;          /* 0xDA166001 once started */
    uint32_t stage;          /* 1 started, 2 listened, 3 sweeping, 4 OK found, 5 no OK */
    uint32_t boot_rx;        /* bytes heard before sending anything */
    uint32_t ok_index;       /* index into k_mddr that produced OK, 0xFF none */
    uint32_t rx_count[N_TRY];
    uint32_t err_count[N_TRY];
    uint8_t  resp[64];       /* bytes received for the OK attempt, or the last attempt */
    uint8_t  boot[32];       /* first bytes heard before sending */
    uint32_t resp_len;
    uint32_t heartbeat;
    uint32_t scan_stage;     /* 0 not run, 1 sent, 2 OK, 3 ERROR -> WFMODE=0 and retried, 4 no reply/other */
    uint32_t scan_len;
    uint32_t scan_err;
    uint8_t  scan_buf[1024];
    uint32_t cmd_flag;       /* host sets 1 after writing cmd; firmware clears it once sent */
    char     cmd[64];        /* NUL-terminated command written by the host (at_console.py) */
};

__attribute__((section(".result"))) volatile struct result g_res;

static void delay(uint32_t n) { for (volatile uint32_t i = 0; i < n; i++) { } }

static void clocks_and_pins(void)
{
    PRCR = 0xA503u;
    SCKDIVCR = 0x20000222u;          /* ICK /1, PCKA /1; FCK /4, PCKB-D /4 and BCK /1 unchanged */
    MSTPCRB &= ~(1u << 22);          /* SCI9 on */
    PRCR = 0xA500u;

    PWPR = 0x00; PWPR = 0x40;
    PFS_P109 = (5u << 24) | (1u << 16);
    PFS_P110 = (5u << 24) | (1u << 16);
    PWPR = 0x00; PWPR = 0x80;
}

static void uart_config(uint8_t mddr)
{
    SCR  = 0;
    FCR  = 0;                         /* no FIFO */
    SMR  = 0;                         /* async, 8N1, CKS = PCLK/1 */
    BRR  = 7;                         /* coef 8: 8e6 / (8 * 8) = 125000 before modulation */
    MDDR = mddr;
    SEMR = (1u << 6) | (1u << 4) | (1u << 2);   /* BGDM, ABCS, BRME */
    delay(1000);
    (void)SSR;
    SSR  = (uint8_t)~SSR_ERR;
    SCR  = (1u << 5) | (1u << 4);     /* TE, RE */
}

static int uart_getc(uint32_t timeout, uint32_t *errors)
{
    for (uint32_t i = 0; i < timeout; i++) {
        uint8_t s = SSR;
        if (s & SSR_ERR) { (*errors)++; (void)RDR; SSR = (uint8_t)~SSR_ERR; continue; }
        if (s & SSR_RDRF) return RDR;
    }
    return -1;
}

static void uart_puts(const char *p)
{
    while (*p) {
        while (!(SSR & SSR_TDRE)) { }
        TDR = (uint8_t)*p++;
    }
}

static int has_ok(const volatile uint8_t *b, uint32_t n)
{
    for (uint32_t i = 0; i + 1 < n; i++) if (b[i] == 'O' && b[i + 1] == 'K') return 1;
    return 0;
}

__attribute__((noreturn, used)) void _start(void)
{
    __asm volatile ("cpsid i");
    extern uint32_t __bss_start__, __bss_end__;
    for (uint32_t *p = &__bss_start__; p < &__bss_end__; p++) *p = 0;

    g_res.magic = 0xDA166001u;
    g_res.stage = 1;
    g_res.ok_index = 0xFFu;
    clocks_and_pins();

    uint32_t dummy = 0;
    uart_config(k_mddr[0]);
    for (int c; (c = uart_getc(800000u, &dummy)) >= 0; ) {
        if (g_res.boot_rx < sizeof g_res.boot) g_res.boot[g_res.boot_rx] = (uint8_t)c;
        g_res.boot_rx++;
    }
    g_res.stage = 2;

    g_res.stage = 3;
    for (uint32_t t = 0; t < N_TRY; t++) {
        uart_config(k_mddr[t]);
        delay(20000);
        for (uint32_t i = 0; i < sizeof g_res.resp; i++) g_res.resp[i] = 0;
        uint32_t n = 0, errors = 0;
        uart_puts("ATZ\r");
        for (int c; (c = uart_getc(400000u, &errors)) >= 0; ) {
            if (n < sizeof g_res.resp) g_res.resp[n] = (uint8_t)c;
            n++;
        }
        g_res.rx_count[t] = n;
        g_res.err_count[t] = errors;
        g_res.resp_len = n;
        if (has_ok(g_res.resp, n < sizeof g_res.resp ? n : sizeof g_res.resp)) {
            g_res.ok_index = t;
            break;
        }
    }
    g_res.stage = (g_res.ok_index != 0xFFu) ? 4 : 5;

    if (g_res.stage != 4) {
        for (;;) { g_res.heartbeat++; delay(400000u); }
    }

    /* AT console: record every received byte; send g_res.cmd whenever the host sets cmd_flag. */
    g_res.scan_len = 0;
    for (uint32_t tick = 0;; tick++) {
        uint8_t s = SSR;
        if (s & SSR_ERR) { g_res.scan_err++; (void)RDR; SSR = (uint8_t)~SSR_ERR; }
        else if (s & SSR_RDRF) {
            uint8_t c = RDR;
            uint32_t n = g_res.scan_len;
            if (n < sizeof g_res.scan_buf) g_res.scan_buf[n] = c;
            g_res.scan_len = n + 1;
        }
        if (g_res.cmd_flag) {
            g_res.cmd[sizeof g_res.cmd - 1] = 0;
            uart_puts((const char *)g_res.cmd);
            g_res.cmd_flag = 0;
        }
        if ((tick & 0xFFFFu) == 0) g_res.heartbeat++;
    }
}
