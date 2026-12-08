/* Outbound line queue: fixed ring of complete protocol lines awaiting publication. Portable C: no OS or
 * hardware headers, no malloc; also built for the PC as build/libchfw.so and tested through ctypes. */
#ifndef OUTQ_H
#define OUTQ_H

#include <stdint.h>

#include "coolherd.h"

#define OUTQ_SLOTS 6u

typedef struct { char line[CH_OUT_MAX]; uint8_t topic, retain; } outq_item_t;
typedef struct { outq_item_t item[OUTQ_SLOTS]; uint8_t head, count; uint32_t dropped; } outq_t;

void outq_init(outq_t *q);
/* 0 ok; -1 full, NULL, empty or >= CH_OUT_MAX characters (each refusal counted in dropped) */
int  outq_push(outq_t *q, uint8_t topic, const char *line, uint8_t retain);
/* oldest, NULL when empty */
const outq_item_t *outq_peek(const outq_t *q);
void outq_pop(outq_t *q);

#endif
