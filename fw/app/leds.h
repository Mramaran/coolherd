/* LED pattern drawer for LED1 (fan / alert / source) and LED2 (fog / fog refused). Pure function of state and
 * time, called every 100 ms. Portable C: no OS or hardware headers, no malloc; also built for the PC as
 * build/libchfw.so and tested through ctypes. */
#ifndef LEDS_H
#define LEDS_H

#include <stdint.h>

#include "coolherd.h"

typedef struct {
    uint32_t beat_ms, show_ms;
    uint8_t fan, fog, pattern, have_beat, showing, show_src;
} leds_t;

void leds_init(leds_t *l);
/* sets fan, fog and CH_PAT_* pattern; also starts the heartbeat (LED1 inverted for the next 100 ms) */
void leds_set(leds_t *l, uint8_t fan, uint8_t fog, uint8_t pattern, uint32_t now_ms);
/* CH_SRC_* shown for 2000 ms: REAL = LED1, SIM = LED2, DEMO = both. A value outside CH_SRC_* is ignored. */
void leds_show_source(leds_t *l, uint8_t src, uint32_t now_ms);
/* 0 or 1 each; NULL outputs are skipped */
void leds_step(const leds_t *l, uint32_t now_ms, uint8_t *led1, uint8_t *led2);

#endif
