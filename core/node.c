/* The board's behaviour apart from hardware access (design 4.2 to 4.5): commands, sources, samples,
   telemetry, timeouts and the device clock. Driven by five calls; talks out through ch_node_io_t. */
#include <stddef.h>
#include <stdint.h>
#include <string.h>
#include "coolherd.h"

struct node_impl {
    ch_state_t          ctl;            /* the one controller state (design 4.2) */
    const ch_node_io_t *io;
    ch_boot_t           boot;
    ch_ring_t           ring;
    ch_config_t         cfg;            /* commanded settings; cfg.learn is the commanded learn */
    ch_sample_t         last_s;         /* last processed sample and its outputs */
    ch_out_t            last_o;
    uint32_t            rej;
    uint32_t            clk_s;          /* device clock, seconds */
    uint32_t            clk_acc_ms;     /* milliseconds not yet counted into clk_s */
    uint32_t            now_ms;         /* now_ms of the previous call */
    uint32_t            real_n;         /* REAL: n of the next sample */
    uint32_t            real_ms;        /* REAL: now_ms of the last sample */
    uint32_t            sim_ms;         /* SIM: now_ms of the last sample, or of entering SIM */
    uint16_t            eps_c, mu_c;    /* for stat */
    uint8_t             src;            /* CH_SRC_* */
    uint8_t             persist;
    uint8_t             ts;             /* the device clock has been set */
    uint8_t             connected;
    uint8_t             boot_pending;   /* BOOT (and WDT_RESET) not yet published */
    uint8_t             real_have;      /* REAL: a sample has been taken since REAL was entered */
    uint8_t             have_last;      /* last_s and last_o are valid */
    uint8_t             fault_left;     /* samples still to be treated as invalid (C;fault=sensor) */
    /* log sync (design 4.5); the acknowledged sequence lives in RAM only */
    uint32_t            ack;
    uint32_t            sync_next;      /* next sequence to send */
    uint32_t            sync_wait_ms;   /* now_ms when the last block of the pass was sent */
    uint8_t             sync_active;
    uint8_t             sync_waiting;
    uint8_t             sync_repeats;
};

_Static_assert(sizeof(struct node_impl) <= sizeof(ch_node_t), "node state too big");
_Static_assert(_Alignof(struct node_impl) <= _Alignof(ch_node_t), "node state alignment");

static struct node_impl *impl(ch_node_t *nd) { return (struct node_impl *)(void *)nd; }

static const char *const EVT_NAME[7] = {
    "ZONE", "FOG_BLOCKED", "HEAT_SEVERE", "SENSOR_FAULT", "FAILSAFE_ON", "NIGHT_NO_RECOVERY", "YIELD_ADVISORY"
};

uint32_t node_size(void) { return (uint32_t)sizeof(ch_node_t); }

/* ------------------------------------------------------------------ helpers */

static char src_char(uint8_t src) { return src == CH_SRC_SIM ? 'S' : (src == CH_SRC_DEMO ? 'D' : 'R'); }

static char ctl_char(uint8_t ctl)
{
    static const char c[4] = { 'C', 'T', 'H', 'I' };
    return ctl < 4u ? c[ctl] : '?';
}

static void clock_advance(struct node_impl *n, uint32_t now_ms)
{
    uint32_t d = now_ms - n->now_ms;           /* unsigned: a wrap of now_ms is harmless */
    n->now_ms = now_ms;
    n->clk_acc_ms += d % 1000u;
    n->clk_s += d / 1000u + n->clk_acc_ms / 1000u;
    n->clk_acc_ms %= 1000u;
}

static int publish(struct node_impl *n, uint8_t topic, const char *line, uint8_t retain)
{
    return n->io->publish(n->io->ctx, topic, line, retain);
}

/* Controller configuration actually used: learning is forced off in REAL (spec 3.3). */
static ch_config_t ctl_cfg(const struct node_impl *n)
{
    ch_config_t c = n->cfg;
    if (n->src == CH_SRC_REAL) c.learn = 0u;
    return c;
}

static void ctl_reset(struct node_impl *n)
{
    ch_config_t c = ctl_cfg(n);
    ctl_init(&n->ctl, &c);
    n->have_last = 0u;
    n->eps_c = n->cfg.eps0_c;
    n->mu_c = n->cfg.mu0_c;
}

static void publish_stat(struct node_impl *n)
{
    char buf[CH_OUT_MAX];
    ch_stat_t s;
    memset(&s, 0, sizeof s);
    s.fw = n->io->fw;
    s.boot = n->boot.boot_count;
    s.wdt = n->boot.wdt_count;
    s.rej = n->rej;
    s.lo = n->ring.lo;
    s.hi = n->ring.hi;
    s.ack = n->ack;
    s.thr_d[0] = n->cfg.thr_d[0];
    s.thr_d[1] = n->cfg.thr_d[1];
    s.thr_d[2] = n->cfg.thr_d[2];
    s.delta_d = n->cfg.delta_d;
    s.eps_c = n->eps_c;
    s.mu_c = n->mu_c;
    s.src = src_char(n->src);
    s.ctl = ctl_char(n->cfg.ctl);
    s.learn = n->cfg.learn;
    s.persist = n->persist;
    s.ts = n->ts;
    if (proto_format_stat(buf, (uint16_t)sizeof buf, &s) > 0)
        (void)publish(n, CH_TOPIC_STAT, buf, 1u);
}

/* Time stamp of a node event: the device clock in REAL, the last processed sample's t in SIM. */
static uint32_t event_time(const struct node_impl *n)
{
    if (n->src == CH_SRC_SIM && n->have_last) return n->last_s.t;
    return n->clk_s;
}

static void publish_node_event(struct node_impl *n, const char *code, char src)
{
    char buf[CH_OUT_MAX];
    if (proto_format_evt(buf, (uint16_t)sizeof buf, event_time(n), src, code, 0, 0) > 0)
        (void)publish(n, CH_TOPIC_EVT, buf, 0u);
}

static void publish_tel(struct node_impl *n)
{
    char buf[CH_OUT_MAX];
    if (proto_format_tel(buf, (uint16_t)sizeof buf, &n->last_s, &n->last_o, src_char(n->src), ctl_char(n->cfg.ctl)) > 0)
        (void)publish(n, CH_TOPIC_TEL, buf, 0u);
}

/* ---------------------------------------------------------------- log sync */

static void sync_start(struct node_impl *n)
{
    n->sync_active = 1u;
    n->sync_next = n->ack + 1u;
    n->sync_repeats = 0u;
    n->sync_waiting = 0u;
}

/* A block closed (hi moved) while connected starts a pass. */
static void after_ring_change(struct node_impl *n, uint32_t old_hi)
{
    if (n->ring.hi != old_hi && n->connected) sync_start(n);
}

static void ring_close_and_note(struct node_impl *n)
{
    uint32_t old_hi = n->ring.hi;
    ring_close(&n->ring);
    after_ring_change(n, old_hi);
}

static void sync_done(struct node_impl *n)
{
    n->sync_active = 0u;
    publish_node_event(n, "SYNC_DONE", src_char(n->src));
}

/* 0 sent, 1 nothing to send at this sequence (skipped), -1 publish failed */
static int sync_send(struct node_impl *n, uint32_t seq)
{
    char buf[CH_OUT_MAX];
    uint32_t hdr, rec[CH_BLOCK_RECS];
    if (ring_read(&n->ring, seq, &hdr, rec) != 0) return 1;
    if (proto_format_log(buf, (uint16_t)sizeof buf, seq, hdr, rec, (uint8_t)CH_BLOCK_RECS) <= 0) return 1;
    return publish(n, CH_TOPIC_LOG, buf, 0u) == 0 ? 0 : -1;
}

static void sync_tick(struct node_impl *n, uint32_t now_ms)
{
    if (!n->connected || !n->sync_active) return;
    if (n->sync_waiting) {
        if (now_ms - n->sync_wait_ms < CH_SYNC_WAIT_MS) return;
        if (n->ack >= n->ring.hi) { sync_done(n); return; }
        if (n->sync_repeats >= CH_SYNC_REPEATS) { n->sync_active = 0u; return; }   /* end silently */
        n->sync_repeats++;
        n->sync_waiting = 0u;
        n->sync_next = n->ack + 1u;
    }
    if (n->sync_next < n->ring.lo) n->sync_next = n->ring.lo;
    if (n->sync_next <= n->ring.hi) {
        int r = sync_send(n, n->sync_next);
        if (r >= 0) n->sync_next++;                   /* a failed publish is tried again next tick */
        if (n->sync_next > n->ring.hi) {
            n->sync_waiting = 1u;
            n->sync_wait_ms = now_ms;
        }
        return;
    }
    if (n->ack >= n->ring.hi) { sync_done(n); return; }
    n->sync_waiting = 1u;
    n->sync_wait_ms = now_ms;
}

static void on_ack(struct node_impl *n, uint32_t seq)
{
    uint32_t low = (n->ring.lo > 1u ? n->ring.lo : 1u) - 1u;
    if (n->ring.hi == 0u) seq = 0u;
    else if (seq < low) seq = low;
    else if (seq > n->ring.hi) seq = n->ring.hi;
    if (seq < n->ring.hi) {
        if (!n->sync_active || seq < n->ack) {
            n->ack = seq;                              /* no pass, or the logger went back: send from ack + 1 */
            sync_start(n);
        } else if (seq > n->ack) {
            n->ack = seq;                              /* progress inside a pass: carry on, nothing is resent */
            n->sync_repeats = 0u;
            if (n->sync_next < seq + 1u) n->sync_next = seq + 1u;
        }
        /* an unchanged acknowledgement changes nothing, so the repeat cap holds */
    } else {
        n->ack = seq;
        if (n->sync_active) sync_done(n);
    }
}

static void enter_source(struct node_impl *n, uint8_t src, uint32_t now_ms)
{
    ring_close_and_note(n);
    n->src = src;
    ctl_reset(n);
    n->real_have = 0u;
    n->real_n = 0u;
    n->sim_ms = now_ms;
}

/* ------------------------------------------------------------------ samples */

static void process(struct node_impl *n, const ch_sample_t *s)
{
    char buf[CH_OUT_MAX];
    ch_out_t o;
    ch_sample_t in = *s;
    uint8_t pattern;

    if (n->fault_left > 0u) {
        n->fault_left--;
        in.valid = 0u;
    }
    s = &in;
    ctl_step(&n->ctl, s, &o);
    n->last_s = *s;
    n->last_o = o;
    n->have_last = 1u;
    n->eps_c = o.eps_c;
    n->mu_c = o.mu_c;

    if (o.log_ready && (n->src == CH_SRC_REAL || (n->src == CH_SRC_SIM && n->persist))) {
        uint8_t sim = (uint8_t)(n->src == CH_SRC_SIM);
        uint32_t old_hi = n->ring.hi;
        (void)ring_append(&n->ring, o.log_slot, o.log_record, sim ? 1u : n->ts, sim);
        after_ring_change(n, old_hi);
    }

    for (unsigned i = 0; i < 7u; i++) {
        int len;
        if (!(o.events & (1u << i))) continue;
        if ((1u << i) == CH_EVT_YIELD_ADVISORY)
            len = proto_format_evt_day(buf, (uint16_t)sizeof buf, s->t, src_char(n->src), EVT_NAME[i],
                                       o.thi_d, o.gain_d, o.advisory_day);
        else
            len = proto_format_evt(buf, (uint16_t)sizeof buf, s->t, src_char(n->src), EVT_NAME[i], o.thi_d, o.gain_d);
        if (len > 0) (void)publish(n, CH_TOPIC_EVT, buf, 0u);
    }
    publish_tel(n);
    pattern = (uint8_t)((o.why == CH_WHY_BLOCKED ? CH_PAT_FOG_REFUSED : 0) |
                        (o.alert ? CH_PAT_ALERT : 0) | (o.fault ? CH_PAT_FAILSAFE : 0));
    n->io->set_outputs(n->io->ctx, o.fan, o.fog, pattern);
}

static void sim_sample(struct node_impl *n, const ch_sample_t *in, uint32_t now_ms)
{
    ch_sample_t s = *in;
    if (n->src != CH_SRC_SIM) { n->rej++; return; }
    n->sim_ms = now_ms;
    if (n->have_last && s.n == n->last_s.n && s.t == n->last_s.t) {
        publish_tel(n);                    /* a resend: answer from memory, do not step again */
        return;
    }
    process(n, &s);
}

static void real_sample(struct node_impl *n, uint32_t now_ms)
{
    ch_sample_t s;
    memset(&s, 0, sizeof s);
    s.n = n->real_n++;
    s.t = n->clk_s;
    s.valid = (uint8_t)(n->io->read_real(n->io->ctx, &s.t_c, &s.rh_c) == 0);
    if (!s.valid) { s.t_c = 0; s.rh_c = 0u; }
    n->real_have = 1u;
    n->real_ms = now_ms;
    process(n, &s);
}

/* ----------------------------------------------------------------- commands */

#define THR_MIN_D   500
#define THR_MAX_D   1100
#define THR_GAP_D   20
#define DELTA_MAX_D 100
#define TIME_MIN    1600000000u
#define FAULT_SAMPLES 6u

/* Design 4.2 command table: a line is checked whole before anything is applied. */
static int command_valid(const ch_cmd_t *c)
{
    if ((c->present & CH_CMD_SRC) && c->src == CH_SRC_DEMO) return 0;
    if (c->present & CH_CMD_THR) {
        for (unsigned i = 0; i < 3u; i++)
            if (c->thr_d[i] < THR_MIN_D || c->thr_d[i] > THR_MAX_D) return 0;
        if (c->thr_d[1] - c->thr_d[0] < THR_GAP_D || c->thr_d[2] - c->thr_d[1] < THR_GAP_D) return 0;
    }
    if ((c->present & CH_CMD_DELTA) && (c->delta_d < 0 || c->delta_d > DELTA_MAX_D)) return 0;
    if ((c->present & CH_CMD_TIME) && c->time < TIME_MIN) return 0;
    return 1;
}

static void set_time(struct node_impl *n, uint32_t epoch)
{
    uint8_t first = (uint8_t)!n->ts;
    n->clk_s = epoch;
    n->clk_acc_ms = 0u;
    n->ts = 1u;
    if (first && n->src == CH_SRC_REAL)
        ctl_time_sync_reset(&n->ctl);
}

static void command(struct node_impl *n, const ch_cmd_t *c, uint32_t now_ms)
{
    uint8_t cfg_changed = 0u;
    if (!command_valid(c)) {
        n->rej++;
        publish_stat(n);
        return;
    }
    if ((c->present & CH_CMD_SRC) && c->src != n->src)
        enter_source(n, c->src, now_ms);
    if ((c->present & CH_CMD_CTL) && c->ctl != n->cfg.ctl) {
        ch_config_t e;
        n->cfg.ctl = c->ctl;
        e = ctl_cfg(n);
        ctl_set_config(&n->ctl, &e);           /* a controller change resets the state */
        n->have_last = 0u;
        n->eps_c = n->cfg.eps0_c;
        n->mu_c = n->cfg.mu0_c;
    }
    if (c->present & CH_CMD_THR) {
        n->cfg.thr_d[0] = c->thr_d[0];
        n->cfg.thr_d[1] = c->thr_d[1];
        n->cfg.thr_d[2] = c->thr_d[2];
        cfg_changed = 1u;
    }
    if (c->present & CH_CMD_DELTA) { n->cfg.delta_d = c->delta_d; cfg_changed = 1u; }
    if (c->present & CH_CMD_LEARN) { n->cfg.learn = c->learn; cfg_changed = 1u; }
    if (cfg_changed) {
        ch_config_t e = ctl_cfg(n);
        ctl_set_config(&n->ctl, &e);           /* same controller: keeps the learned state */
    }
    if (c->present & CH_CMD_PERSIST) n->persist = c->persist;
    if (c->present & CH_CMD_TIME) set_time(n, c->time);
    if (c->present & CH_CMD_RESET) {
        ctl_reset(n);
        n->fault_left = 0u;
    }
    if (c->present & CH_CMD_SYNC) {
        ring_close_and_note(n);
        sync_start(n);
    }
    if (c->present & CH_CMD_FAULT) n->fault_left = FAULT_SAMPLES;
    publish_stat(n);
    if (c->present & CH_CMD_HANG) n->io->hang(n->io->ctx);
}

/* -------------------------------------------------------------------- calls */

void node_init(ch_node_t *nd, const ch_node_io_t *io, const ch_boot_t *boot, uint32_t now_ms)
{
    struct node_impl *n = impl(nd);
    memset(nd, 0, sizeof *nd);
    n->io = io;
    n->boot = *boot;
    n->now_ms = now_ms;
    n->boot_pending = 1u;
    ring_init(&n->ring, &io->store);
    ctl_config_default(&n->cfg);
    n->src = CH_SRC_REAL;
    n->sim_ms = now_ms;
    ctl_reset(n);
    io->set_outputs(io->ctx, 1u, 0u, (uint8_t)CH_PAT_FAILSAFE);
}

void node_on_connect(ch_node_t *nd, uint32_t now_ms)
{
    struct node_impl *n = impl(nd);
    clock_advance(n, now_ms);
    n->connected = 1u;
    sync_start(n);
    (void)publish(n, CH_TOPIC_LWT, "online", 1u);
    publish_stat(n);
    if (n->boot_pending) {
        n->boot_pending = 0u;
        publish_node_event(n, "BOOT", src_char(n->src));
        if (n->boot.reset_cause == CH_RESET_WDT)
            publish_node_event(n, "WDT_RESET", src_char(n->src));
    }
}

void node_on_disconnect(ch_node_t *nd)
{
    impl(nd)->connected = 0u;
}

void node_on_line(ch_node_t *nd, const char *line, uint32_t now_ms)
{
    struct node_impl *n = impl(nd);
    ch_msg_t m;
    uint8_t kind;
    clock_advance(n, now_ms);
    kind = proto_parse(line, &m);
    switch (kind) {
    case CH_MSG_SAMPLE: sim_sample(n, &m.sample, now_ms); break;
    case CH_MSG_CMD:    command(n, &m.cmd, now_ms); break;
    case CH_MSG_ACK:    on_ack(n, m.ack_seq); break;
    default:
        n->rej++;
        if (line != NULL && line[0] == 'C') publish_stat(n);
        break;
    }
}

void node_tick(ch_node_t *nd, uint32_t now_ms)
{
    struct node_impl *n = impl(nd);
    clock_advance(n, now_ms);
    if (n->src == CH_SRC_SIM) {
        if (now_ms - n->sim_ms >= CH_SIM_TIMEOUT_MS) {
            publish_node_event(n, "SIM_TIMEOUT", 'S');
            enter_source(n, CH_SRC_REAL, now_ms);
            publish_stat(n);
        }
    } else if (n->src == CH_SRC_REAL) {
        if (!n->real_have || now_ms - n->real_ms >= CH_REAL_PERIOD_MS)
            real_sample(n, now_ms);
    }
    sync_tick(n, now_ms);
}

/* Plan 3 (design 4.6): read the acknowledged sequence, and restore it after a reset. */
uint32_t node_ack(const ch_node_t *nd)
{
    return ((const struct node_impl *)(const void *)nd)->ack;
}

void node_restore_ack(ch_node_t *nd, uint32_t ack)
{
    struct node_impl *n = impl(nd);
    uint32_t low = (n->ring.lo > 1u ? n->ring.lo : 1u) - 1u;
    if (n->ring.hi == 0u) ack = 0u;                     /* the same limits as on_ack */
    else if (ack < low) ack = low;
    else if (ack > n->ring.hi) ack = n->ring.hi;
    n->ack = ack;                                       /* nothing else: no publish, no sync start */
}
