/*
 * DA16600 UART bring-up test for the BGK-RA6E2, run from SRAM (flash is not touched).
 *
 * Sends "ATZ\r" on SCI9 (P109/P110 set to PSEL 5; on RA6E2 the only PSEL-5 SCI is SCI9)
 * at 115200 8N1 and looks for "OK". The clock is the reset source MOCO with ICLK and
 * PCLKA set to /1 (nominal 8 MHz, not measured). Because MOCO accuracy is not known
 * here, the bit-rate modulation value is swept around nominal; an "OK" proves the rate.
 * P005 (board pack PMOD1_RESET) is driven only when the host sets pulse_flag; until then it is
 * not touched.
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
 *   R7FA6E2BB.h (pack Renesas.RA_mcu_ra6e2.6.6.0): R_PFS_BASE 0x40080800 (line 17015);
 *     PmnPFS PODR bit 0 (lines 18051-18052), PDR bit 2 (18047-18048); PWPR B0WI bit 7, PFSWE bit 6
 *     (22018-22021). P005 PFS = 0x40080800 + 0x40*0 + 4*5 = 0x40080814.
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
#define PFS_P005  REG32(0x40080814u)
#define PFS_PODR  (1u << 0)               /* PmnPFS output level */
#define PFS_PDR   (1u << 2)               /* PmnPFS direction: 1 = output */
#define SYST_CSR  REG32(0xE000E010u)
#define SYST_RVR  REG32(0xE000E014u)
#define SYST_CVR  REG32(0xE000E018u)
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
    uint8_t  scan_buf[1024]; /* ring: byte number i (0-based, counted from scan_len = 0) is scan_buf[i % 1024] */
    uint32_t cmd_flag;       /* host sets 1 after writing cmd; firmware clears it once sent */
    char     cmd[320];       /* NUL-terminated command written by the host: up to 318 characters plus \r */
    uint32_t pulse_flag;     /* host sets 1; firmware pulses P005 low for ~20 ms, then clears it */
    uint32_t pulse_rx;       /* bytes received while P005 was low; 0xFFFFFFFF = SysTick never counted */
    uint8_t  try_buf[N_TRY][32]; /* first 32 bytes received in each ATZ try of the sweep (diagnostic) */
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

/* Take one received byte (or error) into the ring; returns 1 if a byte was stored. */
static int console_rx(void)
{
    uint8_t s = SSR;
    if (s & SSR_ERR) { g_res.scan_err++; (void)RDR; SSR = (uint8_t)~SSR_ERR; return 0; }
    if (s & SSR_RDRF) {
        uint8_t c = RDR;
        uint32_t n = g_res.scan_len;
        g_res.scan_buf[n % sizeof g_res.scan_buf] = c;
        g_res.scan_len = n + 1;
        return 1;
    }
    return 0;
}

/* Transmit while still draining the receiver (no FIFO: a long command would overrun RDR otherwise). */
static void console_puts(const char *p)
{
    while (*p) {
        while (!(SSR & SSR_TDRE)) { (void)console_rx(); }
        TDR = (uint8_t)*p++;
    }
}

/*
 * P005 low for 20 ms, then high. The clock is MOCO, nominal 8 MHz and not measured, so SysTick
 * (core clock, 160000 counts) gives a nominal 20 ms, not a timed one. P005 becomes an output
 * only here, with its level set high first so it never glitches low.
 */
static void do_pulse(void)
{
    g_res.pulse_rx = 0;
    PWPR = 0x00; PWPR = 0x40;
    uint32_t pfs = PFS_P005 & ~(PFS_PODR | PFS_PDR | (1u << 1));   /* bit 1 = PIDR, read-only pin state */
    PFS_P005 = pfs | PFS_PODR;            /* level high while still an input */
    PFS_P005 = pfs | PFS_PODR | PFS_PDR;  /* now an output, high */
    PFS_P005 = pfs | PFS_PDR;             /* low */
    SYST_CSR = 0;
    SYST_RVR = 160000u - 1u;
    SYST_CVR = 0;
    SYST_CSR = 5u;                        /* ENABLE | CLKSOURCE = processor clock */
    uint32_t low_rx = 0;
    int counted = 0;
    for (uint32_t guard = 0; guard < 4000000u; guard++) {
        low_rx += (uint32_t)console_rx();
        if (SYST_CSR & (1u << 16)) { counted = 1; break; }
    }
    PFS_P005 = pfs | PFS_PODR | PFS_PDR;  /* high again, always */
    PWPR = 0x00; PWPR = 0x80;
    SYST_CSR = 0;
    g_res.pulse_rx = counted ? low_rx : 0xFFFFFFFFu;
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
            if (n < sizeof g_res.try_buf[t]) g_res.try_buf[t][n] = (uint8_t)c;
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
        (void)console_rx();
        if (g_res.cmd_flag) {
            g_res.cmd[sizeof g_res.cmd - 1] = 0;
            console_puts((const char *)g_res.cmd);
            g_res.cmd_flag = 0;
        }
        if (g_res.pulse_flag) {
            do_pulse();
            g_res.pulse_flag = 0;
        }
        if ((tick & 0xFFFFu) == 0) g_res.heartbeat++;
    }
}
