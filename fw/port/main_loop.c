/* hal_entry for make fw (fw/e2/src/hal_entry.c is only for the e2 studio build). Design 4.2, Task 11: the
 * core/ node on the board, with the DA16600 AT layer, the outbound queue, the LEDs and the sensor.
 *
 * Not yet: S1 (Task 13), the data-flash store and the state block (Tasks 12-13). Until then the node gets a
 * store that is all blank and refuses every write (the log ring stores nothing; lo and hi stay 0) and boot
 * counters (1, 0).
 *
 * Decision B (no retain): the last stat line the node publishes is kept and sent again every 3 s while the
 * MQTT session is up, so a PC tool that subscribes later sees stat within 3 s (the twin waits 5 s for stat at connect). */
#include <string.h>

#include "hal_data.h"

#include "at.h"
#include "coolherd.h"
#include "leds.h"
#include "outq.h"
#include "port.h"

#ifndef CH_MQTT_BROKER
#error "CH_MQTT_BROKER is set by fw/Makefile from fw/local.mk (see fw/local.mk.example)"
#endif
#ifndef CH_MQTT_USER
#error "CH_MQTT_USER is set by fw/Makefile (default coolherd)"
#endif

#define STAT_REPEAT_MS 3000U
#define RX_CHUNK       64U

volatile uint32_t g_ticks;
volatile uint32_t g_hung;              /* 1 after the node called hang (C;hang=1) */
volatile uint32_t g_pass_max_us;       /* longest loop pass */
volatile uint32_t g_out_refused;       /* lines refused before the queue for their content (never expected) */
volatile uint32_t g_out_sent;          /* lines taken by at_publish */
volatile uint32_t g_stat_repeats;      /* stat lines re-sent by the 3 s repeat */

static ch_node_t   s_node;
static at_t        s_at;
static outq_t      s_q;
static leds_t      s_leds;
static uint32_t    s_now;              /* now_ms of the current pass, for callbacks that get no time */
static char        s_stat[CH_OUT_MAX];
static uint8_t     s_stat_retain;
static uint8_t     s_have_stat;
static uint32_t    s_stat_ms;

/* The same content rule as at_publish (fw/app/at.c), applied before a line enters the queue, so a queued line
 * is never refused for its content and a refusal at the head of the queue can only mean "busy, try again". */
static int line_ok(uint8_t topic, const char *line)
{
    uint32_t i;
    if (topic > CH_TOPIC_LWT || NULL == line)
    {
        return 0;
    }
    for (i = 0U; i < CH_OUT_MAX && '\0' != line[i]; i++)
    {
        char c = line[i];
        if (c < 0x20 || c > 0x7E || ',' == c || '"' == c)
        {
            return 0;
        }
    }
    return i > 0U && i < CH_OUT_MAX;
}

static int queue_line(uint8_t topic, const char *line, uint8_t retain)
{
    if (!line_ok(topic, line))
    {
        g_out_refused++;
        return -1;
    }
    return outq_push(&s_q, topic, line, retain);
}

/* ------------------------------------------------------------------ node callbacks */

static int node_publish(void *ctx, uint8_t topic, const char *line, uint8_t retain)
{
    (void) ctx;
    if (CH_TOPIC_STAT == topic && line_ok(topic, line))
    {
        size_t n = strlen(line);
        memcpy(s_stat, line, n + 1U);
        s_stat_retain = retain;
        s_have_stat   = 1U;
        s_stat_ms     = s_now;
    }
    return at_is_up(&s_at) ? queue_line(topic, line, retain) : -1;
}

static int node_read_real(void *ctx, int16_t *t_c, uint16_t *rh_c)
{
    (void) ctx;
    return sensor_read(t_c, rh_c);     /* the cached reading; never touches the bus */
}

static void node_set_outputs(void *ctx, uint8_t fan, uint8_t fog, uint8_t pattern)
{
    (void) ctx;
    leds_set(&s_leds, fan, fog, pattern, s_now);
}

static void node_hang(void *ctx)
{
    (void) ctx;
    g_hung = 1U;
}

static int store_is_blank(void *ctx, uint8_t block, uint8_t word)
{
    (void) ctx;
    (void) block;
    (void) word;
    return 1;
}

static int store_read_word(void *ctx, uint8_t block, uint8_t word, uint32_t *out)
{
    (void) ctx;
    (void) block;
    (void) word;
    (void) out;
    return -1;
}

static int store_prog_word(void *ctx, uint8_t block, uint8_t word, uint32_t v)
{
    (void) ctx;
    (void) block;
    (void) word;
    (void) v;
    return -1;
}

static int store_erase_block(void *ctx, uint8_t block)
{
    (void) ctx;
    (void) block;
    return -1;
}

static const ch_node_io_t s_node_io = {
    .ctx         = NULL,
    .publish     = node_publish,
    .read_real   = node_read_real,
    .set_outputs = node_set_outputs,
    .hang        = node_hang,
    .store       = { .ctx = NULL, .is_blank = store_is_blank, .read_word = store_read_word,
                     .prog_word = store_prog_word, .erase_block = store_erase_block },
    .fw          = CH_FW_NAME,
};

/* ------------------------------------------------------------------ AT layer callbacks */

static int at_write(void *ctx, const char *bytes, uint16_t len)
{
    (void) ctx;
    return uart_write(bytes, len);
}

/* The queue is cleared when the session comes up and when it goes down: lines left from the previous session
 * would otherwise take the slots node_on_connect needs for online, stat, BOOT and WDT_RESET (design 4.3 refuses
 * telemetry while down anyway). After hang, lines already queued are still sent while the session stays up; if it
 * drops during the hang they are lost, which a hung board is allowed to do. */
static void at_up(void *ctx)
{
    (void) ctx;
    outq_init(&s_q);
    if (!g_hung)
    {
        node_on_connect(&s_node, s_now);
    }
}

static void at_down(void *ctx)
{
    (void) ctx;
    outq_init(&s_q);
    if (!g_hung)
    {
        node_on_disconnect(&s_node);
    }
}

static void at_line(void *ctx, const char *payload)
{
    (void) ctx;
    if (!g_hung)                       /* a hung MCU drops what it receives (host/link/emu.py) */
    {
        node_on_line(&s_node, payload, s_now);
    }
}

static const at_io_t s_at_io = {
    .ctx         = NULL,
    .write       = at_write,
    .reset_pulse = NULL,               /* check M1 failed: the reset pin is not confirmed */
    .on_up       = at_up,
    .on_down     = at_down,
    .on_line     = at_line,
    .user        = CH_MQTT_USER,
    .broker      = CH_MQTT_BROKER,
};

/* ------------------------------------------------------------------ loop */

/* Microseconds since boot (wraps after 71 min; only differences are used). The AGT counts down from
 * period_counts - 1 to 0 and reloads (r_agt.c), and tick_callback adds 100 to tick_now_ms at each underflow, so
 * time = tick_now_ms * 1000 + (period_counts - 1 - counter) scaled to the 100 ms period. If the underflow
 * interrupt is pending and the counter has just reloaded, tick_now_ms has not caught up yet, so 100 ms is added. */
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

/* Give the head of the queue to the AT layer when it is free. at_step first, with the time now, so the publish
 * timer starts from a fresh time (at_publish has no clock of its own). at_step can bring the session up or down,
 * which clears the queue, so the head is looked up only after it. A refusal of a valid line while the channel was
 * free means the UART write was refused (busy): the line stays at the head and is tried again on a later pass. */
static void drain(void)
{
    const outq_item_t *it;
    if (NULL == outq_peek(&s_q) || !at_can_send(&s_at))
    {
        return;
    }
    s_now = tick_now_ms();            /* callbacks of this at_step (node_on_connect) see the same time */
    at_step(&s_at, s_now);
    it = outq_peek(&s_q);
    if (NULL == it || !at_can_send(&s_at))
    {
        return;
    }
    if (!line_ok(it->topic, it->line))
    {
        g_out_refused++;               /* cannot happen: queue_line checked it */
        outq_pop(&s_q);
        return;
    }
    if (0 == at_publish(&s_at, it->topic, it->line, it->retain))
    {
        g_out_sent++;
        outq_pop(&s_q);
    }
}

static void stat_repeat(uint32_t now)
{
    if (g_hung || !s_have_stat || !at_is_up(&s_at) || (uint32_t) (now - s_stat_ms) < STAT_REPEAT_MS)
    {
        return;
    }
    s_stat_ms = now;
    if (0 == queue_line(CH_TOPIC_STAT, s_stat, s_stat_retain))
    {
        g_stat_repeats++;
    }
}

void hal_entry(void)
{
    static const ch_boot_t boot_placeholder = { .boot_count = 1U, .wdt_count = 0U, .reset_cause = CH_RESET_POWER };
    ch_boot_t boot = boot_placeholder;  /* counters from the state block come with Task 13 */
    uint8_t   rx[RX_CHUNK];

    bio_init();
    boot.reset_cause = bio_reset_cause();
    tick_init();
    uart_init();
    sensor_init();

    s_now = tick_now_ms();
    outq_init(&s_q);
    leds_init(&s_leds);
    node_init(&s_node, &s_node_io, &boot, s_now);
    at_init(&s_at, &s_at_io, s_now);

    for (;;)
    {
        uint32_t pass_start = probe_now_us();
        uint16_t n;

        s_now = tick_now_ms();
        while ((n = uart_read(rx, (uint16_t) sizeof rx)) > 0U)
        {
            at_rx(&s_at, rx, n, s_now);
        }
        at_step(&s_at, s_now);

        if (tick_take())
        {
            g_ticks = g_ticks + 1U;
            if (!g_hung)               /* hung: the LEDs keep what they show */
            {
                uint8_t led1 = 0U;
                uint8_t led2 = 0U;
                leds_step(&s_leds, s_now, &led1, &led2);
                bio_leds(led1, led2);
            }
            sensor_step(s_now);
            if (!g_hung)
            {
                node_tick(&s_node, s_now);
            }
            stat_repeat(s_now);
        }

        drain();

        if (!g_hung)
        {
            bio_wdt_refresh();
        }

        uint32_t pass_us = probe_now_us() - pass_start;
        if (pass_us > g_pass_max_us)
        {
            g_pass_max_us = pass_us;
        }
    }
}
