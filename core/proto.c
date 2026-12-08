/* Downlink parser and uplink formatters (spec 3.3 "MQTT topics").
   No libc string/number conversion: every read is bounded by an explicit length. */
#include <stddef.h>
#include <stdint.h>
#include <string.h>
#include "coolherd.h"

/* ---------------------------------------------------------------- parsing */

typedef struct { const char *p; size_t n; } span_t;

#define MAX_FIELDS 12u

static int span_is(span_t s, const char *lit)
{
    size_t n = strlen(lit);
    return s.n == n && memcmp(s.p, lit, n) == 0;
}

/* One or more decimal digits, value <= max. */
static int parse_uint(span_t s, uint64_t max, uint64_t *out)
{
    uint64_t v = 0;
    if (s.n == 0u) return 0;
    for (size_t i = 0; i < s.n; i++) {
        unsigned d = (unsigned)(unsigned char)s.p[i] - (unsigned)'0';
        if (d > 9u) return 0;
        v = v * 10u + d;
        if (v > max) return 0;           /* max <= 2^32, so v*10+d never wraps uint64 */
    }
    *out = v;
    return 1;
}

static int parse_temp(span_t s, int16_t *out)
{
    uint64_t v;
    int neg = 0;
    if (s.n > 0u && s.p[0] == '-') { neg = 1; s.p++; s.n--; }
    if (!parse_uint(s, neg ? 32768u : 32767u, &v)) return 0;
    *out = (int16_t)(neg ? -(int32_t)v : (int32_t)v);
    return 1;
}

static int split(const char *line, size_t len, span_t *f, size_t *nf)
{
    size_t start = 0, k = 0;
    for (size_t i = 0; i <= len; i++) {
        if (i == len || line[i] == ';') {
            if (k >= MAX_FIELDS) return 0;
            f[k].p = line + start;
            f[k].n = i - start;
            k++;
            start = i + 1u;
        }
    }
    *nf = k;
    return 1;
}

static int parse_sample(const span_t *f, size_t nf, ch_msg_t *m)
{
    uint64_t n, t, rh;
    int16_t tc;
    if (nf != 5u) return 0;
    if (!parse_uint(f[1], UINT32_MAX, &n)) return 0;
    if (!parse_uint(f[2], UINT32_MAX, &t)) return 0;
    if (!parse_temp(f[3], &tc)) return 0;
    if (!parse_uint(f[4], UINT16_MAX, &rh)) return 0;
    m->sample.n = (uint32_t)n;
    m->sample.t = (uint32_t)t;
    m->sample.t_c = tc;
    m->sample.rh_c = (uint16_t)rh;
    m->sample.valid = 1u;
    return 1;
}

static int parse_one(span_t v)
{
    return v.n == 1u && v.p[0] == '1';
}

static int parse_flag(span_t v, uint8_t *out)
{
    if (v.n != 1u || (v.p[0] != '0' && v.p[0] != '1')) return 0;
    *out = (uint8_t)(v.p[0] - '0');
    return 1;
}

static int parse_thr(span_t v, int16_t out[3])
{
    size_t pos = 0;
    for (unsigned i = 0; i < 3u; i++) {
        span_t part = { v.p + pos, 0u };
        uint64_t x;
        while (pos + part.n < v.n && v.p[pos + part.n] != ':') part.n++;
        if (!parse_uint(part, 3276u, &x)) return 0;     /* x * 10 must fit int16 */
        out[i] = (int16_t)(x * 10u);
        pos += part.n;
        if (i < 2u) {
            if (pos >= v.n) return 0;                   /* missing ':' */
            pos++;
        }
    }
    return pos == v.n;                                  /* no fourth part */
}

static int parse_field(span_t f, ch_cmd_t *c)
{
    span_t key, val;
    size_t eq = 0;
    uint16_t bit;
    uint64_t x;

    while (eq < f.n && f.p[eq] != '=') eq++;
    if (eq == 0u || eq >= f.n || eq + 1u >= f.n) return 0;   /* no '=', empty key, empty value */
    key.p = f.p;           key.n = eq;
    val.p = f.p + eq + 1u; val.n = f.n - eq - 1u;

    if (span_is(key, "src")) {
        bit = CH_CMD_SRC;
        if (c->present & bit) return 0;
        if (span_is(val, "sim")) c->src = CH_SRC_SIM;
        else if (span_is(val, "real")) c->src = CH_SRC_REAL;
        else if (span_is(val, "demo")) c->src = CH_SRC_DEMO;
        else return 0;
    } else if (span_is(key, "ctl")) {
        bit = CH_CMD_CTL;
        if (c->present & bit) return 0;
        if (span_is(val, "coolherd")) c->ctl = CH_CTL_COOLHERD;
        else if (span_is(val, "timer")) c->ctl = CH_CTL_TIMER;
        else if (span_is(val, "thermo")) c->ctl = CH_CTL_THERMO;
        else if (span_is(val, "thi")) c->ctl = CH_CTL_THI;
        else return 0;
    } else if (span_is(key, "time")) {
        bit = CH_CMD_TIME;
        if (c->present & bit) return 0;
        if (!parse_uint(val, UINT32_MAX, &x)) return 0;
        c->time = (uint32_t)x;
    } else if (span_is(key, "thr")) {
        bit = CH_CMD_THR;
        if (c->present & bit) return 0;
        if (!parse_thr(val, c->thr_d)) return 0;
    } else if (span_is(key, "delta")) {
        bit = CH_CMD_DELTA;
        if (c->present & bit) return 0;
        if (!parse_uint(val, 32767u, &x)) return 0;
        c->delta_d = (int16_t)x;
    } else if (span_is(key, "reset")) {
        bit = CH_CMD_RESET;
        if (c->present & bit) return 0;
        if (!parse_one(val)) return 0;
    } else if (span_is(key, "learn")) {
        bit = CH_CMD_LEARN;
        if (c->present & bit) return 0;
        if (!parse_flag(val, &c->learn)) return 0;
    } else if (span_is(key, "persist")) {
        bit = CH_CMD_PERSIST;
        if (c->present & bit) return 0;
        if (!parse_flag(val, &c->persist)) return 0;
    } else if (span_is(key, "sync")) {
        bit = CH_CMD_SYNC;
        if (c->present & bit) return 0;
        if (!parse_one(val)) return 0;
    } else if (span_is(key, "hang")) {
        bit = CH_CMD_HANG;
        if (c->present & bit) return 0;
        if (!parse_one(val)) return 0;
    } else if (span_is(key, "fault")) {
        bit = CH_CMD_FAULT;
        if (c->present & bit) return 0;
        if (!span_is(val, "sensor")) return 0;
    } else {
        return 0;
    }
    c->present = (uint16_t)(c->present | bit);
    return 1;
}

static int parse_cmd(const span_t *f, size_t nf, ch_msg_t *m)
{
    if (nf < 2u) return 0;
    for (size_t i = 1; i < nf; i++)
        if (!parse_field(f[i], &m->cmd)) return 0;
    return 1;
}

static int parse_ack(const span_t *f, size_t nf, ch_msg_t *m)
{
    uint64_t seq;
    if (nf != 2u) return 0;
    if (!parse_uint(f[1], UINT32_MAX, &seq)) return 0;
    m->ack_seq = (uint32_t)seq;
    return 1;
}

uint8_t proto_parse(const char *line, ch_msg_t *msg)
{
    span_t f[MAX_FIELDS];
    size_t nf = 0, len = 0;
    int ok = 0;

    if (msg == NULL) return CH_MSG_BAD;
    memset(msg, 0, sizeof *msg);
    if (line == NULL) return CH_MSG_BAD;

    while (len < CH_LINE_MAX && line[len] != '\0') len++;
    if (len == 0u || len >= CH_LINE_MAX) return CH_MSG_BAD;
    if (!split(line, len, f, &nf) || f[0].n != 1u) return CH_MSG_BAD;

    switch (f[0].p[0]) {
    case 'S': ok = parse_sample(f, nf, msg); msg->type = CH_MSG_SAMPLE; break;
    case 'C': ok = parse_cmd(f, nf, msg);    msg->type = CH_MSG_CMD;    break;
    case 'A': ok = parse_ack(f, nf, msg);    msg->type = CH_MSG_ACK;    break;
    default: break;
    }
    if (!ok) {
        memset(msg, 0, sizeof *msg);
        return CH_MSG_BAD;
    }
    return msg->type;
}

/* ------------------------------------------------------------- formatting */

typedef struct { char *b; uint16_t cap; uint16_t pos; int ok; } cur_t;

static void put_c(cur_t *c, char ch)
{
    if (!c->ok) return;
    if ((uint32_t)c->pos + 1u >= c->cap) { c->ok = 0; return; }   /* keep room for the NUL */
    c->b[c->pos++] = ch;
}

static void put_s(cur_t *c, const char *s)
{
    while (*s != '\0') put_c(c, *s++);
}

static void put_u(cur_t *c, uint32_t v)
{
    char tmp[10];
    unsigned n = 0;
    do { tmp[n++] = (char)('0' + (v % 10u)); v /= 10u; } while (v != 0u);
    while (n > 0u) put_c(c, tmp[--n]);
}

static void put_i(cur_t *c, int32_t v)
{
    if (v < 0) { put_c(c, '-'); put_u(c, (uint32_t)0u - (uint32_t)v); }
    else put_u(c, (uint32_t)v);
}

static void put_hex8(cur_t *c, uint32_t v)
{
    static const char dig[] = "0123456789ABCDEF";
    for (int sh = 28; sh >= 0; sh -= 4) put_c(c, dig[(v >> sh) & 0xFu]);
}

static int cur_open(cur_t *c, char *buf, uint16_t cap)
{
    c->b = buf; c->cap = cap; c->pos = 0; c->ok = (buf != NULL && cap > 0u);
    return c->ok;
}

static int cur_close(cur_t *c)
{
    if (c->ok) {
        c->b[c->pos] = '\0';             /* pos < cap by construction */
        return (int)c->pos;
    }
    if (c->b != NULL && c->cap > 0u) c->b[0] = '\0';
    return -1;
}

static int tag_ok(char ch)
{
    return ch >= '!' && ch <= '~' && ch != ';' && ch != ',' && ch != '"' && ch != '=';
}

int proto_format_tel(char *buf, uint16_t cap, const ch_sample_t *s, const ch_out_t *o, char src, char ctl)
{
    cur_t c;
    if (!cur_open(&c, buf, cap)) return -1;
    if (s == NULL || o == NULL || !tag_ok(src) || !tag_ok(ctl)) c.ok = 0;
    if (c.ok) {
        put_s(&c, "n=");     put_u(&c, s->n);
        put_s(&c, ";t=");    put_u(&c, s->t);
        put_s(&c, ";src=");  put_c(&c, src);
        put_s(&c, ";ctl=");  put_c(&c, ctl);
        put_s(&c, ";T=");    put_i(&c, s->t_c);
        put_s(&c, ";H=");    put_u(&c, s->rh_c);
        put_s(&c, ";thi=");  put_i(&c, o->thi_d);
        put_s(&c, ";tw=");   put_i(&c, o->tw_c);
        put_s(&c, ";thp=");  put_i(&c, o->thp_d);
        put_s(&c, ";fc=");   put_i(&c, o->fc_d);
        put_s(&c, ";z=");    put_u(&c, o->zone);
        put_s(&c, ";fan=");  put_u(&c, o->fan);
        put_s(&c, ";fog=");  put_u(&c, o->fog);
        put_s(&c, ";why=");  put_u(&c, o->why);
        put_s(&c, ";eps=");  put_u(&c, o->eps_c);
        put_s(&c, ";mu=");   put_u(&c, o->mu_c);
        put_s(&c, ";flt=");  put_u(&c, o->fault);
        put_s(&c, ";g=");    put_i(&c, o->gain_d);
        put_s(&c, ";ev=");   put_u(&c, o->events);
    }
    return cur_close(&c);
}

static void put_evt(cur_t *c, uint32_t t, char src, const char *code, int16_t thi_d, int16_t gain_d)
{
    if (code == NULL || code[0] == '\0' || !tag_ok(src)) c->ok = 0;
    if (!c->ok) return;
    put_s(c, "t=");     put_u(c, t);
    put_s(c, ";src=");  put_c(c, src);
    put_s(c, ";code=");
    for (const char *p = code; c->ok && *p != '\0'; p++) {
        if (!tag_ok(*p)) c->ok = 0;
        else put_c(c, *p);
    }
    put_s(c, ";thi=");  put_i(c, thi_d);
    put_s(c, ";gain="); put_i(c, gain_d);
}

int proto_format_evt(char *buf, uint16_t cap, uint32_t t, char src, const char *code, int16_t thi_d, int16_t gain_d)
{
    cur_t c;
    if (!cur_open(&c, buf, cap)) return -1;
    put_evt(&c, t, src, code, thi_d, gain_d);
    return cur_close(&c);
}

int proto_format_evt_day(char *buf, uint16_t cap, uint32_t t, char src, const char *code,
                         int16_t thi_d, int16_t gain_d, uint32_t day)
{
    cur_t c;
    if (!cur_open(&c, buf, cap)) return -1;
    put_evt(&c, t, src, code, thi_d, gain_d);
    put_s(&c, ";day=");  put_u(&c, day);
    return cur_close(&c);
}

static int fw_char_ok(char ch)
{
    return (ch >= 'A' && ch <= 'Z') || (ch >= 'a' && ch <= 'z') || (ch >= '0' && ch <= '9') ||
           ch == '.' || ch == '_' || ch == '-';
}

int proto_format_stat(char *buf, uint16_t cap, const ch_stat_t *s)
{
    cur_t c;
    if (!cur_open(&c, buf, cap)) return -1;
    if (s == NULL || s->fw == NULL || !tag_ok(s->src) || !tag_ok(s->ctl)) c.ok = 0;
    if (c.ok) {
        size_t n = 0;
        while (n <= CH_FW_MAX && s->fw[n] != '\0') {
            if (!fw_char_ok(s->fw[n])) { c.ok = 0; break; }
            n++;
        }
        if (n == 0u || n > CH_FW_MAX) c.ok = 0;
    }
    if (c.ok) {
        put_s(&c, "fw=");       put_s(&c, s->fw);
        put_s(&c, ";src=");     put_c(&c, s->src);
        put_s(&c, ";ctl=");     put_c(&c, s->ctl);
        put_s(&c, ";thr=");     put_i(&c, s->thr_d[0] / 10);
        put_c(&c, ':');         put_i(&c, s->thr_d[1] / 10);
        put_c(&c, ':');         put_i(&c, s->thr_d[2] / 10);
        put_s(&c, ";delta=");   put_i(&c, s->delta_d);
        put_s(&c, ";learn=");   put_u(&c, s->learn);
        put_s(&c, ";persist="); put_u(&c, s->persist);
        put_s(&c, ";ts=");      put_u(&c, s->ts);
        put_s(&c, ";eps=");     put_u(&c, s->eps_c);
        put_s(&c, ";mu=");      put_u(&c, s->mu_c);
        put_s(&c, ";boot=");    put_u(&c, s->boot);
        put_s(&c, ";wdt=");     put_u(&c, s->wdt);
        put_s(&c, ";rej=");     put_u(&c, s->rej);
        put_s(&c, ";lo=");      put_u(&c, s->lo);
        put_s(&c, ";hi=");      put_u(&c, s->hi);
        put_s(&c, ";ack=");     put_u(&c, s->ack);
    }
    return cur_close(&c);
}

int proto_format_log(char *buf, uint16_t cap, uint32_t seq, uint32_t hdr, const uint32_t *rec, uint8_t nrec)
{
    cur_t c;
    if (!cur_open(&c, buf, cap)) return -1;
    if (rec == NULL && nrec > 0u) c.ok = 0;
    if (c.ok) {
        put_s(&c, "seq=");  put_u(&c, seq);
        put_s(&c, ";hdr="); put_hex8(&c, hdr);
        put_s(&c, ";rec=");
        for (uint8_t i = 0; i < nrec; i++) put_hex8(&c, rec[i]);
    }
    return cur_close(&c);
}

uint16_t proto_abi_size(void) { return (uint16_t)sizeof(ch_msg_t); }
uint16_t proto_stat_size(void) { return (uint16_t)sizeof(ch_stat_t); }
