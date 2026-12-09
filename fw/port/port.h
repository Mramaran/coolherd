/* Board port: the only layer that includes FSP headers (this header itself does not). */
#ifndef PORT_H
#define PORT_H

#include <stdint.h>

#include "coolherd.h"

#ifndef CH_FW_NAME
#error "CH_FW_NAME is set by fw/Makefile (FWNAME=...)"
#endif

extern volatile uint32_t g_ticks;

/* tick.c: AGT g_tick_timer, 100 ms period (fw/e2/ra_gen/hal_data.c). */
void     tick_init(void);
uint32_t tick_now_ms(void);            /* multiples of 100 */
int      tick_take(void);              /* 1 once per elapsed 100 ms, else 0 */
uint32_t tick_now_us(void);            /* AGT-based microseconds since tick_init; wraps after 71 min, use differences */

/* board_io.c */
void     bio_init(void);
void     bio_leds(uint8_t led1, uint8_t led2);
uint8_t  bio_s1_pressed(void);         /* 1 while P304 is low */
/* No bio_module_reset: check M1 failed (reset pin P005 not confirmed), so the firmware uses ATZ only. */
uint8_t  bio_reset_cause(void);        /* CH_RESET_WDT if RSTSR1.IWDTRF was set, else CH_RESET_POWER; clears the flag */
void     bio_wdt_refresh(void);        /* R_IWDT_Refresh if the IWDT runs (OFS0 auto-start build), else nothing */
uint8_t  bio_wdt_running(void);

/* sensor.c: HS4001 through rm_hs400x (g_hs400x_sensor0), design 4.4. sensor_step starts a reading every 2000 ms
 * and collects it on later calls; it never waits. sensor_read returns 0 with degC x 100 and %RH x 100, or -1 when
 * the last good reading is older than 6000 ms, the last cycle failed, or there was none yet. */
void     sensor_init(void);            /* opens the I2C bus and the driver; blocks for the driver's setup transfers */
void     sensor_step(uint32_t now_ms);
int      sensor_read(int16_t *t_c, uint16_t *rh_c);

/* uart.c: SCI9 to the DA16600 (g_uart_wifi). Receive: 512-byte ring filled in uart_callback; a full ring drops
 * the byte and counts an error. Transmit: uart_write copies up to 320 bytes and starts the driver; it returns 0,
 * or -1 while the previous write is still going (until UART_EVENT_TX_COMPLETE), when the UART did not open, or
 * for an empty or too long write. Never blocks. */
void     uart_init(void);
uint16_t uart_read(uint8_t *buf, uint16_t cap);
int      uart_write(const char *bytes, uint16_t len);
uint32_t uart_errors(void);            /* parity, framing, overrun and break events plus ring overflows */

/* store.c: the ch_store_t of core/ on the RA6E2 data flash (design 4.5) through r_flash_hp (g_flash, blocking).
 * Block b, word w is 0x08000000 + 64*b + 4*w; block >= 64 or word >= 16 returns -1. store_init opens the driver
 * once and fills the four callbacks; it returns 0, or -1 when the driver did not open, and then every callback
 * returns -1 (is_blank too). Needs tick_init first for the timings. Not re-entrant; never call from an ISR. */
int      store_init(ch_store_t *out);
uint32_t store_longest_us(void);       /* longest single flash call (blank check, program or erase) since boot */
uint32_t store_last_us(void);          /* duration of the most recent flash call */
uint32_t store_last_err(void);         /* most recent failure, 0 = none yet: an fsp_err_t or one of these two */
#define STORE_ERR_READBACK  0x53540001UL  /* prog_word: the driver returned success but the word reads back different */
#define STORE_ERR_BC_RESULT 0x53540002UL  /* is_blank: BlankCheck succeeded with a result other than BLANK/NOT_BLANK */

#endif /* PORT_H */
