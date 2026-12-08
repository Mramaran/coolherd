#ifndef COOLHERD_INTERNAL_H
#define COOLHERD_INTERNAL_H
#include "coolherd.h"

#define CH_FC_MEANS     30u    /* one-minute means kept */
#define CH_FC_MIN_HOUR  180u   /* samples an hour needs before it updates the profile */
#define PSY_GAMMA       0.06707715f   /* psychrometer constant, 0.000662 * 101.325 kPa/K */

/* Forecast state: window of one-minute means plus the learned daily profile. */
typedef struct {
    float    means[CH_FC_MEANS];   /* oldest first */
    float    min_sum;              /* partial minute */
    float    hour_sum;             /* partial hour */
    float    prof[24];             /* hourly mean THI */
    uint32_t prof_set;             /* bit h: prof[h] holds a value */
    uint32_t day_mask;             /* bit h: hour h updated on day mask_day */
    uint32_t mask_day;
    uint32_t hour_day;             /* day of the hour being accumulated */
    uint16_t hour_n;
    uint8_t  n_means, min_n;
    int8_t   hour;                 /* hour being accumulated, -1 none */
    uint8_t  prof_days;            /* complete days, saturating */
} ch_fc_t;

void  fc_init(ch_fc_t *fc);
void  fc_reset_window(ch_fc_t *fc);
void  fc_push(ch_fc_t *fc, float thi, uint32_t local_s, uint32_t day);
float fc_forecast(const ch_fc_t *fc, float thi_now, uint32_t local_s);

/* Fog decision: pulse cycle, eps/mu learning and probe. */
typedef struct {
    float    eps, mu;                       /* current learned values */
    float    hist_t[CH_DRIFT_WIN + 1u];     /* last good samples, oldest first, current last */
    float    hist_e[CH_DRIFT_WIN + 1u];
    float    t0, tw0, e0, drift_t, drift_e; /* recorded at pulse start */
    float    t_min, e_min;                  /* trough so far */
    uint16_t blocked_n;                     /* consecutive blocked samples, saturating */
    uint8_t  hist_n;
    uint8_t  active;                        /* a pulse cycle is running */
    uint8_t  k;                             /* sample index inside the cycle, 0 = pulse start */
    uint8_t  probe;                         /* the running pulse is a probe */
    uint8_t  learning;                      /* the running pulse will update eps/mu at k = CH_SETTLE */
    uint8_t  k_min;
    uint8_t  blocked;                       /* previous sample's fog code was BLOCKED */
} ch_fog_t;

typedef struct {
    uint8_t fog, why, blocked_event, pulse_started;
    float   thp, gain;                      /* from eps/mu as they were before this sample's update */
} fog_res_t;

void fog_init(ch_fog_t *f, const ch_config_t *cfg);
void fog_cancel(ch_fog_t *f);
void fog_disc(ch_fog_t *f);                 /* time discontinuity: drop drift history and this pulse's learning */
void fog_step(ch_fog_t *f, uint8_t zone, float t, float rh, uint8_t gate,
              const ch_config_t *cfg, fog_res_t *res);

/* Real controller state, overlaid on ch_state_t. Later tasks add fields. */
struct ch_impl {
    ch_config_t cfg;
    uint32_t    last_n;
    int16_t     last_thi_d, last_tw_c, last_thp_d, last_fc_d;   /* last good sample */
    ch_fc_t     fc;
    ch_fog_t    fog;
    uint32_t    prev_t;                  /* t of the previous good sample */
    uint8_t     have_prev;
    uint8_t     disc;                    /* this good sample was a time discontinuity (shared with Task 5) */
    uint8_t     in_fault;                /* inside a run of bad samples */
    uint8_t     zone;                    /* 0..3 */
    uint8_t     precool;                 /* zone entered on the forecast, air still below its enter level */
};

#endif
