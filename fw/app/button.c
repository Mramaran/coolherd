#include "button.h"

#include <string.h>

#define HOLD_MS 2000u

void button_init(button_t *b)
{
    memset(b, 0, sizeof *b);
    b->stable = 1u;
    b->last = 1u;
}

int button_step(button_t *b, uint8_t pressed_raw, uint32_t now_ms)
{
    uint8_t raw = pressed_raw ? 1u : 0u;

    if (raw == b->last && raw != b->stable) {
        b->stable = raw;
        if (raw) { b->down_ms = now_ms; b->fired = 0u; }
        else b->armed = 1u;
    }
    b->last = raw;

    if (b->stable && b->armed && !b->fired && (uint32_t)(now_ms - b->down_ms) >= HOLD_MS) {
        b->fired = 1u;
        return 1;
    }
    return 0;
}
