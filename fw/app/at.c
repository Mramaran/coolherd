#include "at.h"

#include <stddef.h>
#include <string.h>

/* Fixed values: design 4.3, Task 5 brief and controller rulings R6-R11 (2026-12-08). */
#define AT_REPLY_MS       3000u     /* any command, a publish included (R8) */
#define AT_WIFI_POLL_MS   2000u
#define AT_WIFI_MAX_MS    30000u
#define AT_CONN_POLL_MS   1000u
#define AT_CONN_MAX_MS    20000u
#define AT_UP_POLL_MS     10000u
#define AT_BACKOFF_MIN_MS 2000u
#define AT_BACKOFF_MAX_MS 60000u
#define AT_TRIES          3u        /* failed tries in one state before AT_ST_RESET; also in a row while up */
#define AT_LINE_BUF       384u      /* "+NWMQMSG:" + 159 + topic + length, with room */
#define AT_USER_MAX       32u
#define AT_BROKER_MAX     64u
#define AT_TX_MAX         280u      /* > "AT+NWMQMSG=" + 223 + "," + 32 + "/ch/" + "stat" + "\r" = 276 */
#define AT_CL_UNKNOWN     0xFFu

/* Command identifiers. C_NONE doubles as "no command awaiting its reply". */
enum { C_NONE = 0, C_ATZ, C_NWIP_Q, C_CL0, C_V311, C_BR, C_TLS, C_CID, C_TS, C_WILL, C_CL1, C_CL_Q, C_MSG, C_COUNT };
enum { A_NONE = 0, A_BROKER, A_USER };

typedef struct { const char *head; uint8_t arg; const char *tail; } at_cmd_t;

/* Every literal below is a row of "Commands proven (Task 2 Step 9)", docs/results/2026-12-plan3-bringup.md.
 * Each is sent followed by "\r". */
static const at_cmd_t CMD[C_COUNT] = {
    [C_ATZ]    = { "ATZ", A_NONE, "" },                        /* row `ATZ` */
    [C_NWIP_Q] = { "AT+NWIP=?", A_NONE, "" },                  /* row `AT+NWIP=?` */
    [C_CL0]    = { "AT+NWMQCL=0", A_NONE, "" },                /* row `AT+NWMQCL=0` */
    [C_V311]   = { "AT+NWMQV311=1", A_NONE, "" },              /* row `AT+NWMQV311=1` */
    [C_BR]     = { "AT+NWMQBR=", A_BROKER, ",1883" },          /* row `AT+NWMQBR=<pc>,1883` */
    [C_TLS]    = { "AT+NWMQTLS=0", A_NONE, "" },               /* row `AT+NWMQTLS=0` */
    [C_CID]    = { "AT+NWMQCID=coolherd-ra6e2", A_NONE, "" },  /* row `AT+NWMQCID=coolherd-ra6e2` */
    [C_TS]     = { "AT+NWMQTS=1,", A_USER, "/ch/in" },         /* row `AT+NWMQTS=1,<u>/ch/in` */
    [C_WILL]   = { "AT+NWMQWILL=", A_USER, "/ch/lwt,offline,0" }, /* row `AT+NWMQWILL=<u>/ch/lwt,offline,0` */
    [C_CL1]    = { "AT+NWMQCL=1", A_NONE, "" },                /* row `AT+NWMQCL=1` */
    [C_CL_Q]   = { "AT+NWMQCL=?", A_NONE, "" },                /* row `AT+NWMQCL=?` */
};
static const char MSG_HEAD[] = "AT+NWMQMSG=";                  /* row `AT+NWMQMSG=<line>,<u>/ch/<topic>` */

/* AT_ST_MQTT_CFG, sent at every boot (option A, R7). The login AT+NWMQLI is never sent. */
static const uint8_t CFG_SEQ[] = { C_CL0, C_V311, C_BR, C_TLS, C_CID, C_TS, C_WILL };
#define CFG_LEN ((uint8_t)(sizeof CFG_SEQ / sizeof CFG_SEQ[0]))

_Static_assert(CH_TOPIC_TEL == 0 && CH_TOPIC_EVT == 1 && CH_TOPIC_LOG == 2 && CH_TOPIC_STAT == 3 &&
               CH_TOPIC_LWT == 4, "topic order");
static const char *const TOPIC[5] = { "tel", "evt", "log", "stat", "lwt" };

struct at_impl {
    unsigned char io[sizeof(const at_io_t *)];   /* copied in and out with memcpy: keeps the alignment at 4 */
    uint32_t now;            /* last now_ms seen; at_publish has no clock of its own */
    uint32_t t_state;        /* entry into the state, or start of the current wait */
    uint32_t t_cmd;          /* when the last command was written */
    uint32_t t_poll;         /* last status poll while up */
    uint32_t wait_ms;        /* current wait in AT_ST_BACKOFF / AT_ST_RESET */
    uint32_t backoff_ms;     /* the next wait */
    uint32_t dropped;
    uint16_t len;            /* bytes in line */
    uint8_t  st, next;       /* state; the state AT_ST_BACKOFF returns to */
    uint8_t  step;           /* progress inside the state */
    uint8_t  tries;          /* failed tries in the current state */
    uint8_t  ufail;          /* failures in a row while up */
    uint8_t  cmd;            /* command awaiting its reply, C_NONE when free */
    uint8_t  got_ok;         /* C_MSG: OK seen, now waiting for +NWMQMSGSND:1 */
    uint8_t  cl;             /* C_CL_Q: last +NWMQCL value seen, AT_CL_UNKNOWN when none */
    uint8_t  ip_ok;          /* C_NWIP_Q: an address other than 0.0.0.0 was reported */
    uint8_t  bad;            /* the line being collected is too long or holds a NUL: drop at its end */
    uint8_t  cfg_ok;         /* user and broker valid */
    char     line[AT_LINE_BUF];
    char     tx[AT_TX_MAX];
};

_Static_assert(sizeof(struct at_impl) <= sizeof(at_t), "AT state too big");
_Static_assert(_Alignof(struct at_impl) <= _Alignof(at_t), "AT state alignment");

static struct at_impl *impl(at_t *a) { return (struct at_impl *)(void *)a; }
static const struct at_impl *cimpl(const at_t *a) { return (const struct at_impl *)(const void *)a; }

static const at_io_t *io_of(const struct at_impl *s)
{
    const at_io_t *io;
    memcpy(&io, s->io, sizeof io);
    return io;
}

static int elapsed(uint32_t now, uint32_t since, uint32_t ms) { return (uint32_t)(now - since) >= ms; }

static int starts(const char *s, const char *prefix) { return strncmp(s, prefix, strlen(prefix)) == 0; }

static int valid_name(const char *s, uint32_t max, int allow_underscore)
{
    uint32_t n = 0;
    if (s == NULL) return 0;
    for (; s[n] != '\0'; n++) {
        char c = s[n];
        int ok = (c >= 'A' && c <= 'Z') || (c >= 'a' && c <= 'z') || (c >= '0' && c <= '9') || c == '.' ||
                 c == '-' || (allow_underscore && c == '_');
        if (!ok || n >= max) return 0;
    }
    return n > 0u;
}

/* ------------------------------------------------------------------ callbacks */

static void call_event(const struct at_impl *s, void (*fn)(void *))
{
    if (fn != NULL) fn(io_of(s)->ctx);
}

/* ------------------------------------------------------------------ state changes */

static void enter(struct at_impl *s, uint8_t st, int keep_tries)
{
    s->st = st;
    s->t_state = s->now;
    s->step = 0;
    s->cmd = C_NONE;
    s->ip_ok = 0;
    s->cl = AT_CL_UNKNOWN;
    if (!keep_tries) s->tries = 0;
}

static uint32_t take_backoff(struct at_impl *s)
{
    uint32_t w = s->backoff_ms;
    s->backoff_ms = (w >= AT_BACKOFF_MAX_MS / 2u) ? AT_BACKOFF_MAX_MS : 2u * w;
    return w;
}

static void go_reset(struct at_impl *s)
{
    enter(s, AT_ST_RESET, 0);
    s->wait_ms = take_backoff(s);
    call_event(s, io_of(s)->reset_pulse);
}

static void go_backoff(struct at_impl *s, uint8_t next, int keep_tries)
{
    enter(s, AT_ST_BACKOFF, keep_tries);
    s->next = next;
    s->wait_ms = take_backoff(s);
}

/* A failed try in the current state (not AT_ST_UP): back off and retry the state from its first command, or
 * go to AT_ST_RESET after AT_TRIES failures. AT_ST_RESET's own failures wait longer and try ATZ again. */
static void fail(struct at_impl *s)
{
    if (s->st == AT_ST_RESET) { go_reset(s); return; }
    s->tries++;
    if (s->tries >= AT_TRIES) { go_reset(s); return; }
    go_backoff(s, s->st, 1);
}

static void enter_up(struct at_impl *s)
{
    enter(s, AT_ST_UP, 0);
    s->backoff_ms = AT_BACKOFF_MIN_MS;
    s->ufail = 0;
    s->t_poll = s->now;
    call_event(s, io_of(s)->on_up);
}

/* Leaving AT_ST_UP: the session was reported lost (recover from Wi-Fi up), or AT_TRIES failures in a row. */
static void leave_up(struct at_impl *s, int via_reset)
{
    if (via_reset) go_reset(s);
    else go_backoff(s, AT_ST_WIFI, 0);
    call_event(s, io_of(s)->on_down);
}

static void up_fail(struct at_impl *s)
{
    if (++s->ufail >= AT_TRIES) leave_up(s, 1);
}

/* The command awaiting its reply has finished: ok, or failed (ERROR, timeout, refused write). */
static void done(struct at_impl *s, int ok)
{
    uint8_t c = s->cmd;
    s->cmd = C_NONE;
    switch (s->st) {
    case AT_ST_PROBE:
    case AT_ST_RESET:
        if (ok) enter(s, AT_ST_WIFI, 0); else fail(s);
        break;
    case AT_ST_WIFI:
        if (!ok) fail(s);
        else if (s->ip_ok) enter(s, AT_ST_MQTT_CFG, 0);
        break;                                   /* no address yet: polled again after AT_WIFI_POLL_MS */
    case AT_ST_MQTT_CFG:
        if (!ok) fail(s);
        else if (++s->step >= CFG_LEN) enter(s, AT_ST_CONNECTING, 0);
        break;
    case AT_ST_CONNECTING:
        if (!ok) fail(s);
        else if (c == C_CL_Q && s->cl == 1u) enter_up(s);
        break;
    case AT_ST_UP:
        if (c == C_CL_Q) {
            if (!ok || s->cl == AT_CL_UNKNOWN) up_fail(s);
            else if (s->cl == 1u) s->ufail = 0;
            else leave_up(s, 0);
        } else if (c == C_MSG) {
            if (ok) s->ufail = 0; else up_fail(s);
        }
        break;
    default:
        break;
    }
}

/* ------------------------------------------------------------------ sending */

static uint16_t put(char *buf, uint16_t n, const char *str)
{
    while (*str != '\0' && n < AT_TX_MAX) buf[n++] = *str++;
    return n;
}

static int write_tx(struct at_impl *s, uint16_t n, uint8_t cmd)
{
    const at_io_t *io = io_of(s);
    s->cmd = cmd;
    s->got_ok = 0;
    s->cl = AT_CL_UNKNOWN;
    s->ip_ok = 0;
    s->t_cmd = s->now;
    return io->write(io->ctx, s->tx, n) == 0;
}

static void send(struct at_impl *s, uint8_t cmd)
{
    const at_io_t *io = io_of(s);
    const at_cmd_t *c = &CMD[cmd];
    uint16_t n = put(s->tx, 0, c->head);
    if (c->arg == A_BROKER) n = put(s->tx, n, io->broker);
    if (c->arg == A_USER) n = put(s->tx, n, io->user);
    n = put(s->tx, n, c->tail);
    n = put(s->tx, n, "\r");
    if (n >= AT_TX_MAX || !write_tx(s, n, cmd)) {
        s->cmd = cmd;
        done(s, 0);
    }
}

static void act(struct at_impl *s)
{
    if (s->cmd != C_NONE) return;
    switch (s->st) {
    case AT_ST_PROBE:
        send(s, C_ATZ);
        break;
    case AT_ST_RESET:
        if (elapsed(s->now, s->t_state, s->wait_ms)) send(s, C_ATZ);
        break;
    case AT_ST_WIFI:
        if (elapsed(s->now, s->t_state, AT_WIFI_MAX_MS)) fail(s);
        else if (s->step == 0u || elapsed(s->now, s->t_cmd, AT_WIFI_POLL_MS)) { s->step = 1; send(s, C_NWIP_Q); }
        break;
    case AT_ST_MQTT_CFG:
        send(s, CFG_SEQ[s->step]);
        break;
    case AT_ST_CONNECTING:
        if (s->step == 0u) { s->step = 1; send(s, C_CL1); }
        else if (elapsed(s->now, s->t_state, AT_CONN_MAX_MS)) fail(s);
        else if (elapsed(s->now, s->t_cmd, AT_CONN_POLL_MS)) send(s, C_CL_Q);
        break;
    case AT_ST_UP:
        if (elapsed(s->now, s->t_poll, AT_UP_POLL_MS)) { s->t_poll = s->now; send(s, C_CL_Q); }
        break;
    default:
        break;
    }
}

/* ------------------------------------------------------------------ receiving */

/* "+NWMQMSG:<payload>,<topic>,<length>", cut at the last two commas (design 4.3). */
static void inbound(struct at_impl *s, uint16_t n)
{
    const at_io_t *io = io_of(s);
    char *p = s->line + 9;
    uint16_t m = (uint16_t)(n - 9u), i, c1 = 0, c2 = 0, found = 0, plen, llen, val = 0, ulen;
    for (i = m; i > 0u && found < 2u; i--) {
        if (p[i - 1u] == ',') { if (found == 0u) c2 = (uint16_t)(i - 1u); else c1 = (uint16_t)(i - 1u); found++; }
    }
    if (found < 2u) { s->dropped++; return; }
    plen = c1;
    llen = (uint16_t)(m - c2 - 1u);
    if (llen < 1u || llen > 3u) { s->dropped++; return; }
    for (i = (uint16_t)(c2 + 1u); i < m; i++) {
        if (p[i] < '0' || p[i] > '9') { s->dropped++; return; }
        val = (uint16_t)(val * 10u + (uint16_t)(p[i] - '0'));
    }
    ulen = (uint16_t)strlen(io->user);
    if (val != plen || plen < 1u || plen > CH_LINE_MAX - 1u || (uint16_t)(c2 - c1 - 1u) != ulen + 6u ||
        memcmp(p + c1 + 1u, io->user, ulen) != 0 || memcmp(p + c1 + 1u + ulen, "/ch/in", 6) != 0) {
        s->dropped++;
        return;
    }
    p[c1] = '\0';
    if (io->on_line != NULL) io->on_line(io->ctx, p);
}

static int nwip_has_address(const char *l)
{
    /* "+NWIP:0,<ip>,<mask>,<gw>": the second field */
    const char *ip = strchr(l, ',');
    size_t n = 0;
    if (ip == NULL) return 0;
    ip++;
    while (ip[n] != '\0' && ip[n] != ',') {
        if ((ip[n] < '0' || ip[n] > '9') && ip[n] != '.') return 0;
        n++;
    }
    return n > 0u && !(n == 7u && strncmp(ip, "0.0.0.0", 7) == 0);
}

static void handle(struct at_impl *s, uint16_t n)
{
    const char *l = s->line;
    if (starts(l, "+NWMQMSG:")) { inbound(s, n); return; }
    if (strcmp(l, "+NWMQCL:0") == 0 || strcmp(l, "+NWMQCL:1") == 0) {
        uint8_t v = (uint8_t)(l[8] - '0');
        if (s->cmd == C_CL_Q) s->cl = v;
        else if (v == 0u && s->st == AT_ST_UP) leave_up(s, 0);   /* R11 */
        return;                                                    /* otherwise unsolicited: ignored */
    }
    if (s->cmd == C_NONE) return;                                  /* stray OK, +NWMQMSGSND:1, +WFJAP:..., banner */
    if (strcmp(l, "OK") == 0) {
        if (s->cmd == C_MSG) s->got_ok = 1; else done(s, 1);
    } else if (starts(l, "ERROR")) {
        done(s, 0);
    } else if (strcmp(l, "+NWMQMSGSND:1") == 0) {
        if (s->cmd == C_MSG && s->got_ok) done(s, 1);
    } else if (s->cmd == C_NWIP_Q && starts(l, "+NWIP:")) {
        s->ip_ok = (uint8_t)nwip_has_address(l);
    }
}

/* ------------------------------------------------------------------ interface */

uint32_t at_size(void) { return (uint32_t)sizeof(struct at_impl); }

void at_init(at_t *a, const at_io_t *io, uint32_t now_ms)
{
    struct at_impl *s = impl(a);
    memset(a, 0, sizeof *a);
    memcpy(s->io, &io, sizeof io);
    s->now = now_ms;
    s->backoff_ms = AT_BACKOFF_MIN_MS;
    enter(s, AT_ST_PROBE, 0);
    s->cfg_ok = (uint8_t)(io != NULL && io->write != NULL && valid_name(io->user, AT_USER_MAX, 1) &&
                          valid_name(io->broker, AT_BROKER_MAX, 0));
}

void at_rx(at_t *a, const uint8_t *bytes, uint16_t len, uint32_t now_ms)
{
    struct at_impl *s = impl(a);
    uint16_t i;
    if (!s->cfg_ok || bytes == NULL) return;
    s->now = now_ms;
    for (i = 0; i < len; i++) {
        uint8_t b = bytes[i];
        if (b == '\r' || b == '\n') {
            if (s->bad) s->dropped++;
            else if (s->len > 0u) { s->line[s->len] = '\0'; handle(s, s->len); }
            s->len = 0;
            s->bad = 0;
        } else if (!s->bad) {
            if (b == 0u || s->len >= AT_LINE_BUF - 1u) s->bad = 1;
            else s->line[s->len++] = (char)b;
        }
    }
}

void at_step(at_t *a, uint32_t now_ms)
{
    struct at_impl *s = impl(a);
    if (!s->cfg_ok) return;
    s->now = now_ms;
    if (s->cmd != C_NONE && elapsed(now_ms, s->t_cmd, AT_REPLY_MS)) done(s, 0);
    if (s->st == AT_ST_BACKOFF && elapsed(now_ms, s->t_state, s->wait_ms)) enter(s, s->next, 1);
    act(s);
}

int at_is_up(const at_t *a) { return cimpl(a)->st == AT_ST_UP; }

int at_can_send(const at_t *a)
{
    const struct at_impl *s = cimpl(a);
    return s->st == AT_ST_UP && s->cmd == C_NONE;
}

int at_publish(at_t *a, uint8_t topic, const char *line, uint8_t retain)
{
    struct at_impl *s = impl(a);
    const at_io_t *io = io_of(s);
    uint16_t i, n;
    (void)retain;                                 /* no retain form proven (M4) */
    if (!s->cfg_ok || !at_can_send(a) || topic > CH_TOPIC_LWT || line == NULL) return -1;
    for (i = 0; i < CH_OUT_MAX && line[i] != '\0'; i++) {
        char c = line[i];
        if (c < 0x20 || c > 0x7E || c == ',' || c == '"') return -1;
    }
    if (i == 0u || i >= CH_OUT_MAX) return -1;
    n = put(s->tx, 0, MSG_HEAD);
    n = put(s->tx, n, line);
    n = put(s->tx, n, ",");
    n = put(s->tx, n, io->user);
    n = put(s->tx, n, "/ch/");
    n = put(s->tx, n, TOPIC[topic]);
    n = put(s->tx, n, "\r");
    if (n >= AT_TX_MAX) return -1;
    if (!write_tx(s, n, C_MSG)) {
        s->cmd = C_NONE;
        up_fail(s);
        return -1;
    }
    return 0;
}

uint8_t at_state(const at_t *a) { return cimpl(a)->st; }

uint32_t at_rx_dropped(const at_t *a) { return cimpl(a)->dropped; }
