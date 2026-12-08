/* DA16600 AT layer: a non-blocking state machine that reaches and keeps an MQTT session through the module's
 * AT commands, publishes one line at a time and hands inbound <user>/ch/in payloads to the caller.
 * Portable C: no OS or hardware headers, no malloc; also built for the PC as build/libchfw.so and tested
 * through ctypes against a scripted module (host/tests/fake_module.py). Every command it sends is a row of
 * "Commands proven (Task 2 Step 9)" in docs/results/2026-12-plan3-bringup.md.
 *
 * Time enters only as now_ms (wraps; compared by unsigned difference). Not re-entrant: all calls come from
 * one thread. io, io->user and io->broker must outlive the layer. */
#ifndef AT_H
#define AT_H

#include <stdint.h>

#include "coolherd.h"

enum { AT_ST_PROBE = 0, AT_ST_RESET, AT_ST_WIFI, AT_ST_MQTT_CFG, AT_ST_CONNECTING, AT_ST_UP, AT_ST_BACKOFF };

typedef struct {
    void *ctx;
    int  (*write)(void *ctx, const char *bytes, uint16_t len);   /* 0 = all taken; must not block */
    void (*reset_pulse)(void *ctx);                              /* NULL when the reset pin is not confirmed */
    void (*on_up)(void *ctx);
    void (*on_down)(void *ctx);
    void (*on_line)(void *ctx, const char *payload);             /* one inbound <u>/ch/in payload, NUL-terminated */
    const char *user;                                            /* topic prefix <u>: [A-Za-z0-9._-], 1..32 */
    const char *broker;                                          /* host or IPv4: [A-Za-z0-9.-], 1..64; port 1883 */
} at_io_t;

#define AT_BYTES 1024u
typedef struct { uint32_t w[AT_BYTES / 4u]; } at_t;              /* opaque */

uint32_t at_size(void);                                          /* sizeof the real state; <= AT_BYTES */
/* An invalid user or broker (NULL, empty, too long, a character outside the sets above) leaves the layer in
 * AT_ST_PROBE sending nothing and refusing every publish. */
void     at_init(at_t *a, const at_io_t *io, uint32_t now_ms);
void     at_rx(at_t *a, const uint8_t *bytes, uint16_t len, uint32_t now_ms);
void     at_step(at_t *a, uint32_t now_ms);
int      at_is_up(const at_t *a);
int      at_can_send(const at_t *a);                             /* up, and no command awaiting its reply */
/* 0 taken; non-zero refused (not up, a reply pending, topic not a CH_TOPIC_*, line empty, >= CH_OUT_MAX
 * characters, or holding a comma, a double quote, CR, LF or a control character).
 * retain is accepted and IGNORED: no retain form of AT+NWMQMSG was proven on the board (M4).
 * After a publish the channel stays busy until +NWMQMSGSND:1 or 3000 ms (M6: sending on OK lost messages). */
int      at_publish(at_t *a, uint8_t topic, const char *line, uint8_t retain);
uint8_t  at_state(const at_t *a);
uint32_t at_rx_dropped(const at_t *a);                           /* inbound lines dropped as too long or malformed */

#endif
