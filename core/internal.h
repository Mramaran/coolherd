#ifndef COOLHERD_INTERNAL_H
#define COOLHERD_INTERNAL_H
#include "coolherd.h"

#define CH_FC_MEANS     30u    /* one-minute means kept */
#define CH_FC_MIN_HOUR  180u   /* samples an hour needs before it updates the profile */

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

/* Real controller state, overlaid on ch_state_t. Later tasks add fields. */
struct ch_impl {
    ch_config_t cfg;
    uint32_t    last_n;
    float       eps, mu;                 /* learned in Task 5; start from cfg eps0_c / mu0_c */
    int16_t     last_thi_d, last_tw_c, last_thp_d, last_fc_d;   /* last good sample */
    ch_fc_t     fc;
    uint32_t    prev_t;                  /* t of the previous good sample */
    uint8_t     have_prev;
    uint8_t     disc;                    /* this good sample was a time discontinuity (shared with Task 5) */
    uint8_t     in_fault;                /* inside a run of bad samples */
    uint8_t     zone;                    /* 0..3 */
    uint8_t     precool;                 /* zone entered on the forecast, air still below its enter level */
};

#endif
