/* hal_entry for make fw (fw/e2/src/hal_entry.c is only for the e2 studio build). Design 4.2, Task 11: the
 * core/ node on the board, with the DA16600 AT layer, the outbound queue, the LEDs and the sensor.
 *
 * Task 12: the log ring is on the data flash (fw/port/store.c; the ring uses blocks 2..63 only). If the flash
 * driver does not open, g_store_ok stays 0 and the node gets the stub store instead: all blank, every write
 * refused (the ring stores nothing; lo and hi stay 0).
 * Task 13 (design 4.6, 4.7): the state block in data-flash blocks 0 and 1 (fw/app/stateblk.c) holds the boot
 * counter, the watchdog-reset counter and the acknowledged log sequence. It is loaded and saved with the new
 * counters at boot, and saved again at most once per 60 s while the node's acknowledged sequence differs from the
 * saved one. A hold of S1 for 2 s switches the source REAL <-> SIM through a command line to the node.
 *
 * Decision B (no retain): the last stat line the node publishes is kept and sent again every 3 s while the
 * MQTT session is up, so a PC tool that subscribes later sees stat within 3 s (the twin waits 5 s for stat at connect). */
#include <string.h>

#include "hal_data.h"

#include "at.h"
#include "button.h"
#include "coolherd.h"
#include "leds.h"
#include "outq.h"
#include "port.h"
#include "stateblk.h"

#ifndef CH_MQTT_BROKER
#error "CH_MQTT_BROKER is set by fw/Makefile from fw/local.mk (see fw/local.mk.example)"
#endif
#ifndef CH_MQTT_USER
#error "CH_MQTT_USER is set by fw/Makefile (default coolherd)"
#endif

#define STAT_REPEAT_MS 3000U
#define RX_CHUNK       64U
#define SB_SAVE_MS     60000U          /* save-if-due: at most one state-block save per 60 s (design 4.6) */

volatile uint32_t g_ticks;
volatile uint32_t g_hung;              /* 1 after the node called hang (C;hang=1) */
volatile uint32_t g_pass_max_us;       /* longest loop pass */
volatile uint32_t g_out_refused;       /* lines refused before the queue for their content (never expected) */
volatile uint32_t g_out_sent;          /* lines taken by at_publish */
volatile uint32_t g_stat_repeats;      /* stat lines re-sent by the 3 s repeat */
volatile uint32_t g_store_ok;          /* 1 when the node got the data-flash store, 0 = the stub store */
volatile uint32_t g_sb_state;          /* 0 no valid copy (fresh), 1 loaded, 2 load error or no store: never saved */
volatile uint32_t g_sb_boot;           /* boot_count of this boot */
volatile uint32_t g_sb_wdt;            /* wdt_count of this boot */
volatile uint32_t g_sb_ack_saved;      /* ack in the last good save (the loaded ack until the first save) */
volatile uint32_t g_sb_saves;          /* good sb_save calls since boot */
volatile uint32_t g_sb_save_fails;     /* failed sb_save calls since boot */
volatile uint32_t g_sb_save_pending;   /* 1 after a failed save: retried at the next due time even if ack is unchanged */
volatile uint32_t g_sb_store_errs;     /* state-block store calls that failed (load and saves) */
volatile uint32_t g_src;               /* CH_SRC_* from the src= field of the last stat line the node published */

static ch_node_t   s_node;
static at_t        s_at;
static outq_t      s_q;
static leds_t      s_leds;
static uint32_t    s_now;              /* now_ms of the current pass, for callbacks that get no time */
static char        s_stat[CH_OUT_MAX];
static uint8_t     s_stat_retain;
static uint8_t     s_have_stat;
static uint32_t    s_stat_ms;
static button_t    s_s1;
static sb_data_t   s_sb;               /* the counters and ack last saved (or loaded) */
static uint32_t    s_sb_ms;            /* time of the last save attempt (boot counts as one) */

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
    if (CH_TOPIC_STAT == topic && NULL != line)
    {
        const char *f = strstr(line, ";src=");   /* fw names cannot hold ';', so this is the src field */
        if (NULL != f)
        {
            if ('S' == f[5])
            {
                g_src = CH_SRC_SIM;
            }
            else if ('D' == f[5])
            {
                g_src = CH_SRC_DEMO;
            }
            else if ('R' == f[5])
            {
                g_src = CH_SRC_REAL;
            }
        }
    }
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

/* The stub store, used only when store_init fails. */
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

/* Not const: hal_entry puts the data-flash store in .store before node_init. */
static ch_node_io_t s_node_io = {
    .ctx         = NULL,
    .publish     = node_publish,
    .read_real   = node_read_real,
    .set_outputs = node_set_outputs,
    .hang        = node_hang,
    .store       = { .ctx = NULL, .is_blank = store_is_blank, .read_word = store_read_word,
                     .prog_word = store_prog_word, .erase_block = store_erase_block },
    .fw          = CH_FW_NAME,
};

/* ------------------------------------------------------------------ state block store (blocks 0 and 1) */

/* stateblk.c treats a failed read as "no valid copy" (R24), so sb_save could pick the block holding the only valid
 * copy as its target after a transient read error. This wrapper counts every failed store call; at boot a load
 * with failures is not followed by a save, and during a save (s_sb_guard set) any failure before the first erase
 * or program makes that erase or program refuse, so a save never writes on the strength of a failed read. */
static ch_store_t s_sb_inner;          /* the store the node uses (data flash, or the stub) */
static uint32_t   s_sb_errs;           /* failed calls in the current sb_load / sb_save */
static uint8_t    s_sb_guard;          /* 1 while sb_save runs */

static int sb_fail(void)
{
    s_sb_errs++;
    g_sb_store_errs++;
    return -1;
}

static int sb_is_blank(void *ctx, uint8_t block, uint8_t word)
{
    int r;
    (void) ctx;
    r = s_sb_inner.is_blank(s_sb_inner.ctx, block, word);
    return r < 0 ? sb_fail() : r;
}

static int sb_read_word(void *ctx, uint8_t block, uint8_t word, uint32_t *out)
{
    (void) ctx;
    return 0 != s_sb_inner.read_word(s_sb_inner.ctx, block, word, out) ? sb_fail() : 0;
}

static int sb_prog_word(void *ctx, uint8_t block, uint8_t word, uint32_t v)
{
    (void) ctx;
    if (s_sb_guard && 0U != s_sb_errs)
    {
        return -1;
    }
    return 0 != s_sb_inner.prog_word(s_sb_inner.ctx, block, word, v) ? sb_fail() : 0;
}

static int sb_erase_block(void *ctx, uint8_t block)
{
    (void) ctx;
    if (s_sb_guard && 0U != s_sb_errs)
    {
        return -1;
    }
    return 0 != s_sb_inner.erase_block(s_sb_inner.ctx, block) ? sb_fail() : 0;
}

static const ch_store_t s_sb_store = {
    .ctx = NULL, .is_blank = sb_is_blank, .read_word = sb_read_word,
    .prog_word = sb_prog_word, .erase_block = sb_erase_block,
};

/* One save of s_sb with the given ack. Never called when g_sb_state is 2. */
static void sb_save_now(uint32_t ack, uint32_t now)
{
    sb_data_t d = s_sb;
    d.ack       = ack;
    s_sb_ms     = now;
    s_sb_errs   = 0U;
    s_sb_guard  = 1U;
    if (0 == sb_save(&s_sb_store, &d))
    {
        s_sb              = d;
        g_sb_ack_saved    = d.ack;
        g_sb_saves        = g_sb_saves + 1U;
        g_sb_save_pending = 0U;
    }
    else
    {
        g_sb_save_fails   = g_sb_save_fails + 1U;
        g_sb_save_pending = 1U;
    }
    s_sb_guard = 0U;
}

/* Every 100 ms: save when the node's ack differs from the saved one (or a save failed) and 60 s have passed. */
static void sb_save_if_due(uint32_t now)
{
    uint32_t ack;
    if (2U == g_sb_state || (uint32_t) (now - s_sb_ms) < SB_SAVE_MS)
    {
        return;
    }
    ack = node_ack(&s_node);
    if (ack != s_sb.ack || g_sb_save_pending)
    {
        sb_save_now(ack, now);
    }
}

/* Boot order (design 4.2, 4.6): load, count this boot, save at once, then the node and its ack. A load that saw a
 * failed store call is not followed by any save in this boot (R24): it runs with (1, 0) and ack 0 in RAM. */
static void sb_boot(uint8_t cause, uint32_t now)
{
    ch_boot_t boot;
    sb_data_t d    = { 0U, 0U, 0U, 0U };
    uint32_t  load_ack;

    s_sb_inner = s_node_io.store;
    s_sb_errs  = 0U;
    if (!g_store_ok)
    {
        g_sb_state = 2U;               /* no flash driver: nothing to load from or save to */
    }
    else
    {
        int r = sb_load(&s_sb_store, &d);
        /* Any failed call counts, also when sb_load found a copy: the failed block may hold the newer one. */
        g_sb_state = (0U != s_sb_errs) ? 2U : (0 == r ? 1U : 0U);
    }
    if (1U != g_sb_state)
    {
        d.generation = 0U;
        d.boot_count = 0U;
        d.wdt_count  = 0U;
        d.ack        = 0U;
    }
    d.boot_count = d.boot_count + 1U;
    if (CH_RESET_WDT == cause)
    {
        d.wdt_count = d.wdt_count + 1U;
    }
    load_ack       = d.ack;
    s_sb           = d;
    g_sb_boot      = d.boot_count;
    g_sb_wdt       = d.wdt_count;
    g_sb_ack_saved = d.ack;
    s_sb_ms        = now;
    if (2U != g_sb_state)
    {
        sb_save_now(load_ack, now);
    }

    boot.boot_count  = d.boot_count;
    boot.wdt_count   = d.wdt_count;
    boot.reset_cause = cause;
    node_init(&s_node, &s_node_io, &boot, now);
    node_restore_ack(&s_node, load_ack);
}

/* ------------------------------------------------------------------ S1 */

/* A 2 s hold switches REAL <-> SIM as a command to the node; the node publishes stat, whose src= sets g_src, so
 * the LEDs show the source the node actually took. g_src also follows the node's own SIM_TIMEOUT. */
static void s1_step(uint32_t now)
{
    if (1 == button_step(&s_s1, bio_s1_pressed(), now))
    {
        node_on_line(&s_node, (CH_SRC_REAL == g_src) ? "C;src=sim" : "C;src=real", now);
        leds_show_source(&s_leds, (uint8_t) g_src, now);
    }
}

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
    uint8_t rx[RX_CHUNK];
    uint8_t cause;

    bio_init();
    cause = bio_reset_cause();          /* first: reads and clears RSTSR1.IWDTRF */
    tick_init();
    uart_init();
    sensor_init();
    {
        ch_store_t st;
        if (0 == store_init(&st))      /* after tick_init: the store times its calls with tick_now_us */
        {
            s_node_io.store = st;
            g_store_ok      = 1U;
        }
    }

    s_now = tick_now_ms();
    outq_init(&s_q);
    leds_init(&s_leds);
    button_init(&s_s1);
    g_src = CH_SRC_REAL;               /* node_init starts in REAL */
    sb_boot(cause, s_now);
    at_init(&s_at, &s_at_io, s_now);

    for (;;)
    {
        uint32_t pass_start = tick_now_us();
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
                s1_step(s_now);
                node_tick(&s_node, s_now);
                sb_save_if_due(s_now);
            }
            stat_repeat(s_now);
        }

        drain();

        if (!g_hung)
        {
            bio_wdt_refresh();
        }

        uint32_t pass_us = tick_now_us() - pass_start;
        if (pass_us > g_pass_max_us)
        {
            g_pass_max_us = pass_us;
        }
    }
}
