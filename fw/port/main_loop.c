/* hal_entry for make fw (fw/e2/src/hal_entry.c is only for the e2 studio build). Task 8: an empty loop. */
#include "hal_data.h"

#include "port.h"

volatile uint32_t g_ticks;

void hal_entry(void)
{
    for (;;)
    {
    }
}

/* Empty callbacks named in fw/e2/ra_gen/hal_data.c so the image links; replaced in Tasks 9-11 by fw/port/. */
void uart_callback(uart_callback_args_t *p_args)
{
    (void) p_args;
}

void tick_callback(timer_callback_args_t *p_args)
{
    (void) p_args;
}

void hs400x_comms_i2c_callback(rm_hs400x_callback_args_t *p_args)
{
    (void) p_args;
}
