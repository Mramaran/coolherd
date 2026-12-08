/* Board port: the only layer that includes FSP headers (this header itself does not). Tasks 10-11 add UART,
 * sensor and store. */
#ifndef PORT_H
#define PORT_H

#include <stdint.h>

#ifndef CH_FW_NAME
#error "CH_FW_NAME is set by fw/Makefile (FWNAME=...)"
#endif

extern volatile uint32_t g_ticks;

/* tick.c: AGT g_tick_timer, 100 ms period (fw/e2/ra_gen/hal_data.c). */
void     tick_init(void);
uint32_t tick_now_ms(void);            /* multiples of 100 */
int      tick_take(void);              /* 1 once per elapsed 100 ms, else 0 */

/* board_io.c */
void     bio_init(void);
void     bio_leds(uint8_t led1, uint8_t led2);
uint8_t  bio_s1_pressed(void);         /* 1 while P304 is low */
/* No bio_module_reset: check M1 failed (reset pin P005 not confirmed), so the firmware uses ATZ only. */
uint8_t  bio_reset_cause(void);        /* CH_RESET_WDT if RSTSR1.IWDTRF was set, else CH_RESET_POWER; clears the flag */
void     bio_wdt_refresh(void);        /* R_IWDT_Refresh if the IWDT runs (OFS0 auto-start build), else nothing */
uint8_t  bio_wdt_running(void);

#endif /* PORT_H */
