/* S1 hold detector: one fire per hold of >= 2000 ms, called every 100 ms with the raw switch level. Portable C:
 * no OS or hardware headers, no malloc; also built for the PC as build/libchfw.so and tested through ctypes. */
#ifndef BUTTON_H
#define BUTTON_H

#include <stdint.h>

typedef struct { uint32_t down_ms; uint8_t stable, last, armed, fired; } button_t;

/* Starts as "pressed, unconfirmed": the button is armed only after the debounced state has gone released, so a
 * switch held at power-on never fires. */
void button_init(button_t *b);
/* A state change needs two equal consecutive raw samples; the hold is timed from the sample at which the
 * debounced state became pressed. Returns 1 exactly once per hold of >= 2000 ms, else 0. */
int  button_step(button_t *b, uint8_t pressed_raw, uint32_t now_ms);

#endif
