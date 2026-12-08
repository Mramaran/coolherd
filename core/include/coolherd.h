/* core/include/coolherd.h */
#ifndef COOLHERD_H
#define COOLHERD_H
#include <stdint.h>

#define CH_SAMPLE_PERIOD_S  10u
#define CH_PULSE_ON         6u     /* samples */
#define CH_PULSE_OFF        24u
#define CH_SETTLE           12u    /* samples from pulse start searched for the trough */
#define CH_DRIFT_WIN        6u     /* samples before a pulse used to estimate drift */
#define CH_FC_MEANS         30u    /* one-minute means kept */
#define CH_SAMPLES_PER_MIN  6u
#define CH_FC_HORIZON_MIN   30u
#define CH_PROBE_WAIT       360u
#define CH_SLOT_S           900u
#define CH_GAP_S            120u   /* a forward jump above this, or any backward step, is a discontinuity */
#define CH_STATE_BYTES      512u

enum { CH_CTL_COOLHERD = 0, CH_CTL_TIMER = 1, CH_CTL_THERMO = 2, CH_CTL_THI = 3 };
enum { CH_WHY_NONE = 0, CH_WHY_FOGGING = 1, CH_WHY_BLOCKED = 2, CH_WHY_OFF_PHASE = 3,
       CH_WHY_PROBE = 4, CH_WHY_FAILSAFE = 5, CH_WHY_PRECOOL = 6 };
enum { CH_EVT_ZONE = 1 << 0, CH_EVT_FOG_BLOCKED = 1 << 1, CH_EVT_HEAT_SEVERE = 1 << 2,
       CH_EVT_SENSOR_FAULT = 1 << 3, CH_EVT_FAILSAFE_ON = 1 << 4,
       CH_EVT_NIGHT_NO_RECOVERY = 1 << 5, CH_EVT_YIELD_ADVISORY = 1 << 6 };

typedef struct {
    uint32_t n;        /* sequence number */
    uint32_t t;        /* epoch seconds */
    int16_t  t_c;      /* degC x100 */
    uint16_t rh_c;     /* %RH x100 */
    uint8_t  valid;    /* 0 = sensor fault */
} ch_sample_t;

typedef struct {
    uint8_t  ctl;            /* CH_CTL_*            default CH_CTL_COOLHERD */
    uint8_t  learn;          /* update eps and mu   default 1 */
    uint8_t  use_forecast;   /* pre-cooling         default 1 */
    uint8_t  reserved;
    int16_t  thr_d[3];       /* THI x10             default 720, 780, 840 */
    int16_t  hyst_d;         /*                     default 10 */
    int16_t  delta_d;        /* zone 2 gate         default 10 (1.0 THI); post-hoc choice 2026-12-08, pre-registered 20 */
    int16_t  delta_max_d;    /* zone 3 gate         default 10 (1.0 THI); unchanged, pre-registered 10 */
    uint16_t eps0_c;         /* start value x100    default 50 */
    uint16_t mu0_c;          /* start value x100    default 100 */
    uint16_t severe_thih_d;  /* THI-hours x10       default 1000 */
    int32_t  tz_offset_s;    /*                     default 19800 */
} ch_config_t;

typedef struct {
    uint32_t n;
    uint32_t log_slot;       /* valid when log_ready */
    uint32_t log_record;     /* valid when log_ready */
    uint32_t advisory_day;   /* local day index of the expected yield drop; valid with CH_EVT_YIELD_ADVISORY */
    int16_t  thi_d, tw_c, thp_d, fc_d, gain_d;
    uint16_t eps_c, mu_c, events, thih_today_d;
    uint8_t  zone, why, fan, fog, fault, alert, log_ready, reserved;
} ch_out_t;

typedef struct { uint32_t w[CH_STATE_BYTES / 4u]; } ch_state_t;   /* opaque storage */

typedef struct { float t2, rh2, thi2, gain; } psy_pred_t;

float psy_es(float t);                 /* kPa */
float psy_thi(float t, float rh);
float psy_tw(float t, float rh);       /* Stull 2011, rh clamped to 5..99 */
void  psy_predict(float t, float rh, float eps, float mu, psy_pred_t *out);

uint8_t  zone_next(uint8_t zone, float thi_up, float thi_now, const ch_config_t *cfg);

void     ctl_config_default(ch_config_t *cfg);
uint32_t ctl_state_size(void);                     /* sizeof(ch_state_t) */
void     ctl_abi_sizes(uint16_t out[3]);           /* sizeof sample, config, out */
void     ctl_init(ch_state_t *st, const ch_config_t *cfg);        /* full reset */
void     ctl_set_config(ch_state_t *st, const ch_config_t *cfg);  /* full reset if ctl or tz_offset_s changes, else keeps learned state */
void     ctl_step(ch_state_t *st, const ch_sample_t *s, ch_out_t *out);
void     ctl_time_sync_reset(ch_state_t *st);              /* first time sync: clear clock-indexed state only */

typedef struct { float thi_mean, thi_max, rh_mean; uint8_t fan_min, fog_pulses, fault, written; } ch_logrec_t;

/* Spec 3.3 "Compact flash log": 4-byte record, header word 0. */
uint32_t logrec_pack(float thi_mean, float thi_max, float rh_mean, uint8_t fan_min, uint8_t fog_pulses, uint8_t fault);
void     logrec_unpack(uint32_t rec, ch_logrec_t *out);
uint32_t loghdr_pack(uint32_t slot, uint8_t synced, uint8_t sim);

/* Spec 3.3 "MQTT topics": downlink parser and uplink formatters. Payloads carry no commas or quotes. */
#define CH_LINE_MAX 160u
enum { CH_MSG_BAD = 0, CH_MSG_SAMPLE = 1, CH_MSG_CMD = 2, CH_MSG_ACK = 3 };
enum { CH_SRC_REAL = 0, CH_SRC_SIM = 1, CH_SRC_DEMO = 2 };
enum { CH_CMD_SRC = 1 << 0, CH_CMD_CTL = 1 << 1, CH_CMD_TIME = 1 << 2, CH_CMD_THR = 1 << 3,
       CH_CMD_DELTA = 1 << 4, CH_CMD_RESET = 1 << 5, CH_CMD_LEARN = 1 << 6, CH_CMD_PERSIST = 1 << 7,
       CH_CMD_SYNC = 1 << 8, CH_CMD_FAULT = 1 << 9, CH_CMD_HANG = 1 << 10 };
typedef struct { uint32_t time; uint16_t present; int16_t thr_d[3]; int16_t delta_d;
                 uint8_t src, ctl, learn, persist; } ch_cmd_t;
typedef struct { ch_sample_t sample; ch_cmd_t cmd; uint32_t ack_seq; uint8_t type; } ch_msg_t;

uint8_t proto_parse(const char *line, ch_msg_t *msg);
int proto_format_tel(char *buf, uint16_t cap, const ch_sample_t *s, const ch_out_t *o, char src, char ctl);
int proto_format_evt(char *buf, uint16_t cap, uint32_t t, char src, const char *code, int16_t thi_d, int16_t gain_d);
int proto_format_log(char *buf, uint16_t cap, uint32_t seq, uint32_t hdr, const uint32_t *rec, uint8_t nrec);
uint16_t proto_abi_size(void);          /* sizeof(ch_msg_t) */

/* Plan 2 (design 4.3): status line, advisory day, outbound size limit. */
#define CH_OUT_MAX 224u                 /* every outbound line fits, terminator included */
#define CH_FW_MAX  23u                  /* characters in a firmware name */
typedef struct {
    const char *fw;                     /* [A-Za-z0-9._-], 1..CH_FW_MAX characters */
    uint32_t boot, wdt, rej, lo, hi, ack;
    int16_t  thr_d[3], delta_d;
    uint16_t eps_c, mu_c;
    char     src, ctl;                  /* 'S'|'R'|'D' and 'C'|'T'|'H'|'I' */
    uint8_t  learn, persist, ts;
} ch_stat_t;
int proto_format_stat(char *buf, uint16_t cap, const ch_stat_t *s);
int proto_format_evt_day(char *buf, uint16_t cap, uint32_t t, char src, const char *code,
                         int16_t thi_d, int16_t gain_d, uint32_t day);
uint16_t proto_stat_size(void);         /* sizeof(ch_stat_t) */

/* Plan 2 (design 4.5, spec 3.3 "Compact flash log"): 62-block log ring over a storage interface.
   Flash rules: a word is programmed once and only after a blank check, a block is erased whole,
   a blank word is never read. */
#define CH_STORE_BLOCKS   64u
#define CH_BLOCK_WORDS    16u            /* 2 header words + 14 records */
#define CH_BLOCK_RECS     14u
#define CH_RING_FIRST     2u             /* blocks 0 and 1 are the state block, Plan 3 */
#define CH_RING_BLOCKS    62u
typedef struct {
    void *ctx;
    int (*is_blank)(void *ctx, uint8_t block, uint8_t word);                  /* 1 blank, 0 programmed, <0 error */
    int (*read_word)(void *ctx, uint8_t block, uint8_t word, uint32_t *out);  /* 0 ok */
    int (*prog_word)(void *ctx, uint8_t block, uint8_t word, uint32_t v);     /* 0 ok */
    int (*erase_block)(void *ctx, uint8_t block);                             /* 0 ok */
} ch_store_t;
typedef struct {
    const ch_store_t *st;
    uint32_t top;         /* highest sequence ever started, 0 = none */
    uint32_t lo, hi;      /* oldest and newest CLOSED sequence that can be read, 0 = none */
    uint32_t last_slot;
    uint8_t  open, count, synced, sim;
} ch_ring_t;
void ring_init(ch_ring_t *r, const ch_store_t *st);     /* scan; every block found counts as closed */
int  ring_append(ch_ring_t *r, uint32_t slot, uint32_t record, uint8_t synced, uint8_t sim);   /* 0 ok */
void ring_close(ch_ring_t *r);                          /* closes the open block if it holds a record */
int  ring_read(const ch_ring_t *r, uint32_t seq, uint32_t *hdr, uint32_t rec[CH_BLOCK_RECS]);  /* 0 ok */

/* Plan 2 (design 4.2): the board's behaviour apart from hardware access. Never reads a clock, never blocks;
   time enters only as now_ms (wraps; compared by unsigned difference). Not re-entrant: all five calls
   come from one thread or task. io must outlive the node. */
enum { CH_TOPIC_TEL = 0, CH_TOPIC_EVT = 1, CH_TOPIC_LOG = 2, CH_TOPIC_STAT = 3, CH_TOPIC_LWT = 4 };
enum { CH_RESET_POWER = 0, CH_RESET_WDT = 1 };
enum { CH_PAT_FOG_REFUSED = 1 << 0, CH_PAT_ALERT = 1 << 1, CH_PAT_FAILSAFE = 1 << 2 };
#define CH_REAL_PERIOD_MS  10000u
#define CH_SIM_TIMEOUT_MS  30000u
#define CH_SYNC_WAIT_MS    5000u
#define CH_SYNC_REPEATS    3u
typedef struct { uint32_t boot_count, wdt_count; uint8_t reset_cause; } ch_boot_t;
typedef struct {
    void *ctx;
    int  (*publish)(void *ctx, uint8_t topic, const char *line, uint8_t retain);   /* 0 queued; must not block */
    int  (*read_real)(void *ctx, int16_t *t_c, uint16_t *rh_c);                     /* 0 ok */
    void (*set_outputs)(void *ctx, uint8_t fan, uint8_t fog, uint8_t pattern);
    void (*hang)(void *ctx);
    ch_store_t store;
    const char *fw;
} ch_node_io_t;
#define CH_NODE_BYTES 1024u
typedef struct { uint64_t w[CH_NODE_BYTES / 8u]; } ch_node_t;      /* opaque storage */
uint32_t node_size(void);                                          /* sizeof(ch_node_t) */
void node_init(ch_node_t *nd, const ch_node_io_t *io, const ch_boot_t *boot, uint32_t now_ms);
void node_on_connect(ch_node_t *nd, uint32_t now_ms);
void node_on_disconnect(ch_node_t *nd);
void node_on_line(ch_node_t *nd, const char *line, uint32_t now_ms);
void node_tick(ch_node_t *nd, uint32_t now_ms);
/* Plan 3 (design 4.6) */
uint32_t node_ack(const ch_node_t *nd);                            /* the acknowledged log sequence */
void node_restore_ack(ch_node_t *nd, uint32_t ack);                /* after a reset; limited like an ack line */
#endif
