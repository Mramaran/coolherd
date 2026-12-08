/* hal_entry for make fw (fw/e2/src/hal_entry.c is only for the e2 studio build).
 * Task 10 probe ra6e2-p2 (check H1): as Task 9 (100 ms ticks in g_ticks, LED1/LED2 alternate every 5 ticks) plus
 * sensor_step each tick, the cached reading in g_t_c / g_rh_c / g_sensor_ok, and the longest loop pass in
 * g_pass_max_us. */
#include "hal_data.h"

#include "port.h"

volatile uint32_t g_ticks;
volatile int32_t  g_t_c;
volatile int32_t  g_rh_c;
volatile int32_t  g_sensor_ok;
volatile uint32_t g_pass_max_us;

/* Microseconds since boot (wraps after 71 min; only differences are used). The AGT counts down from
 * period_counts - 1 to 0 and reloads (r_agt.c), and tick_callback adds 100 to tick_now_ms at each underflow, so
 * time = tick_now_ms * 1000 + (period_counts - 1 - counter) scaled to the 100 ms period (50 counts per us here:
 * PCLKB 50 MHz, period_counts 0x4C4B40). Both are read with interrupts off; if the underflow interrupt is then
 * pending and the counter has just reloaded (first half of the period), the wrap happened before the counter read
 * but tick_now_ms has not caught up yet, so 100 ms is added. A pass is the difference of two such times, so it is
 * exact across any number of period boundaries. */
static uint32_t probe_now_us(void)
{
    uint32_t const period = g_tick_timer_cfg.period_counts;
    timer_status_t status = { .counter = 0U, .state = TIMER_STATE_STOPPED };

    uint32_t primask = __get_PRIMASK();
    __disable_irq();
    uint32_t ms = tick_now_ms();
    fsp_err_t err = g_tick_timer.p_api->statusGet(g_tick_timer.p_ctrl, &status);
    uint32_t pending = NVIC_GetPendingIRQ(VECTOR_NUMBER_AGT0_INT);
    __set_PRIMASK(primask);

    if (FSP_SUCCESS != err || status.counter >= period)
    {
        return ms * 1000U;
    }
    uint32_t pos = (period - 1U) - status.counter;
    if (pending && pos < period / 2U)
    {
        ms += 100U;
    }
    return ms * 1000U + (uint32_t) (((uint64_t) pos * 100000U) / period);
}

void hal_entry(void)
{
    bio_init();
    tick_init();
    sensor_init();
    for (;;)
    {
        uint32_t pass_start = probe_now_us();
        bio_wdt_refresh();
        if (tick_take())
        {
            uint32_t t = g_ticks + 1U;
            g_ticks = t;
            bio_leds((uint8_t) ((t / 5U) & 1U), (uint8_t) !((t / 5U) & 1U));

            sensor_step(tick_now_ms());
            int16_t  t_c  = 0;
            uint16_t rh_c = 0U;
            if (0 == sensor_read(&t_c, &rh_c))
            {
                g_t_c       = t_c;
                g_rh_c      = rh_c;
                g_sensor_ok = 1;
            }
            else
            {
                g_sensor_ok = 0;
            }
        }
        uint32_t pass_us = probe_now_us() - pass_start;
        if (pass_us > g_pass_max_us)
        {
            g_pass_max_us = pass_us;
        }
    }
}

/* Empty callback named in fw/e2/ra_gen/hal_data.c so the image links; replaced in Task 11 by fw/port/. */
void uart_callback(uart_callback_args_t *p_args)
{
    (void) p_args;
}
