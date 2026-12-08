#include "leds.h"

#include <string.h>

#define SHOW_SOURCE_MS 2000u
#define HEARTBEAT_MS   100u

void leds_init(leds_t *l) { memset(l, 0, sizeof *l); }

void leds_set(leds_t *l, uint8_t fan, uint8_t fog, uint8_t pattern, uint32_t now_ms)
{
    l->fan = fan ? 1u : 0u;
    l->fog = fog ? 1u : 0u;
    l->pattern = pattern;
    l->beat_ms = now_ms;
    l->have_beat = 1u;
}

void leds_show_source(leds_t *l, uint8_t src, uint32_t now_ms)
{
    if (src > CH_SRC_DEMO) return;
    l->show_src = src;
    l->show_ms = now_ms;
    l->showing = 1u;
}

void leds_step(const leds_t *l, uint32_t now_ms, uint8_t *led1, uint8_t *led2)
{
    uint8_t a, b;
    uint8_t fast = ((now_ms / 100u) % 2u) == 0u;
    uint8_t slow = ((now_ms / 500u) % 2u) == 0u;

    if (l->showing && (uint32_t)(now_ms - l->show_ms) < SHOW_SOURCE_MS) {
        a = (l->show_src == CH_SRC_REAL || l->show_src == CH_SRC_DEMO);
        b = (l->show_src == CH_SRC_SIM || l->show_src == CH_SRC_DEMO);
    } else if (l->pattern & CH_PAT_FAILSAFE) {
        a = b = fast;
    } else {
        a = ((l->pattern & CH_PAT_ALERT) && l->fan) ? fast : (l->fan ? 1u : 0u);
        if (l->have_beat && (uint32_t)(now_ms - l->beat_ms) < HEARTBEAT_MS) a = (uint8_t)!a;
        b = l->fog ? 1u : ((l->pattern & CH_PAT_FOG_REFUSED) ? slow : 0u);
    }
    if (led1) *led1 = a;
    if (led2) *led2 = b;
}
