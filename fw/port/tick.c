/* 100 ms tick from g_tick_timer (AGT0, period_counts 0x4C4B40, callback tick_callback; fw/e2/ra_gen/hal_data.c). */
#include "hal_data.h"

#include "port.h"

static volatile uint32_t s_now_ms;
static volatile uint32_t s_pending;    /* ticks the ISR counted and tick_take has not consumed yet */

/* FSP error of the timer open/start, 0 = FSP_SUCCESS; non-static so read_sym.py can read it on the board. */
volatile uint32_t g_tick_init_err = 0xFFFFFFFFU;

void tick_callback(timer_callback_args_t *p_args)
{
    if (TIMER_EVENT_CYCLE_END == p_args->event)
    {
        s_now_ms += 100U;
        s_pending++;
    }
}

void tick_init(void)
{
    fsp_err_t err = g_tick_timer.p_api->open(g_tick_timer.p_ctrl, g_tick_timer.p_cfg);
    if (FSP_SUCCESS == err)
    {
        err = g_tick_timer.p_api->start(g_tick_timer.p_ctrl);
    }
    g_tick_init_err = (uint32_t) err;
}

uint32_t tick_now_ms(void)
{
    return s_now_ms;                   /* one aligned 32-bit load: atomic on Cortex-M33 */
}

int tick_take(void)
{
    int took = 0;
    uint32_t primask = __get_PRIMASK();
    __disable_irq();
    if (s_pending)
    {
        s_pending--;
        took = 1;
    }
    __set_PRIMASK(primask);
    return took;
}

/* Microseconds since boot (wraps after 71 min; only differences are used). The AGT counts down from
 * period_counts - 1 to 0 and reloads (r_agt.c), and tick_callback adds 100 to tick_now_ms at each underflow, so
 * time = tick_now_ms * 1000 + (period_counts - 1 - counter) scaled to the 100 ms period. If the underflow
 * interrupt is pending and the counter has just reloaded, tick_now_ms has not caught up yet, so 100 ms is added. */
uint32_t tick_now_us(void)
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
