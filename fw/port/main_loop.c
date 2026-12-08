/* hal_entry for make fw (fw/e2/src/hal_entry.c is only for the e2 studio build).
 * Task 9 probe (check F1): count 100 ms ticks in g_ticks and alternate LED1/LED2 every 5 ticks. */
#include "hal_data.h"

#include "port.h"

volatile uint32_t g_ticks;

void hal_entry(void)
{
    bio_init();
    tick_init();
    for (;;)
    {
        bio_wdt_refresh();
        if (tick_take())
        {
            uint32_t t = g_ticks + 1U;
            g_ticks = t;
            bio_leds((uint8_t) ((t / 5U) & 1U), (uint8_t) !((t / 5U) & 1U));
        }
    }
}

/* Empty callbacks named in fw/e2/ra_gen/hal_data.c so the image links; replaced in Tasks 10-11 by fw/port/. */
void uart_callback(uart_callback_args_t *p_args)
{
    (void) p_args;
}

void hs400x_comms_i2c_callback(rm_hs400x_callback_args_t *p_args)
{
    (void) p_args;
}
