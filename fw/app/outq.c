#include "outq.h"

#include <string.h>

void outq_init(outq_t *q) { memset(q, 0, sizeof *q); }

int outq_push(outq_t *q, uint8_t topic, const char *line, uint8_t retain)
{
    size_t n = line ? strlen(line) : 0u;
    if (n == 0u || n >= CH_OUT_MAX || q->count >= OUTQ_SLOTS) { q->dropped++; return -1; }
    outq_item_t *it = &q->item[(q->head + q->count) % OUTQ_SLOTS];
    memcpy(it->line, line, n + 1u);
    it->topic = topic;
    it->retain = retain;
    q->count++;
    return 0;
}

const outq_item_t *outq_peek(const outq_t *q) { return q->count ? &q->item[q->head] : NULL; }

void outq_pop(outq_t *q)
{
    if (q->count == 0u) return;
    q->head = (uint8_t)((q->head + 1u) % OUTQ_SLOTS);
    q->count--;
}
