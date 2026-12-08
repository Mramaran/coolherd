#ifndef COOLHERD_INTERNAL_H
#define COOLHERD_INTERNAL_H
#include "coolherd.h"

#define CH_FC_MIN_HOUR  180u   /* samples an hour needs before it updates the profile */
#define CH_WELFARE_THI_BASE    72.0f  /* spec 4: THI-hours count THI above 72, fixed, not the zone threshold */
#define CH_WELFARE_THI_SEVERE  84.0f  /* spec 4: severe-day THI, fixed */
#define PSY_GAMMA       0.06707715f   /* psychrometer constant, 0.000662 * 101.325 kPa/K */

/* THI at which zone z is entered: thr_d[z-1] + hyst_d. z is clamped to 1..3, so z = 0 returns the
   zone-1 level and z > 3 the zone-3 level; callers pass the zone being entered. */
float zone_enter_level(const ch_config_t *cfg, uint8_t z);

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

/* Welfare analytics: THI-hours, night recovery, severe-day advisory. Running sums only. */
typedef struct {
    float    thih;                 /* THI-hours so far on local day `day` */
    float    hsum;                 /* sum of THI in the hour being accumulated */
    float    dsum;                 /* sum of THI over local hours 6..19 */
    float    nmin;                 /* lowest closed hourly mean of the current night */
    float    dmean;                /* frozen preceding day mean, valid when dmean_ok */
    uint32_t day;                  /* local day of thih and sev_n */
    uint32_t hday;                 /* local day of the hour being accumulated */
    uint16_t hn, dn, sev_n;        /* samples: this hour, day mean, thi >= CH_WELFARE_THI_SEVERE today */
    uint16_t nmask;                /* bit k: night hour k closed (20..23 -> 0..3, 0..5 -> 4..9) */
    int8_t   hour;                 /* hour being accumulated, -1 none */
    uint8_t  have_day, in_night, night_bad, dmean_ok;
} ch_wel_t;

void     wel_init(ch_wel_t *w);
void     wel_disc(ch_wel_t *w);    /* time discontinuity: drop the partial hour and day mean, spoil the current night */
uint16_t wel_step(ch_wel_t *w, float thi, uint32_t local_s, uint32_t day,
                  const ch_config_t *cfg, uint32_t *advisory_day);

/* Thermostat baseline: hysteresis flags and the 6-on/24-off fog cycle position. */
typedef struct {
    uint8_t fan, fog_en;
    uint8_t k;                     /* position of the next sample in the cycle, 0 = ON */
    uint8_t pad;
} ch_thermo_t;

void base_timer(uint32_t local_s, uint8_t *fan, uint8_t *fog);
void base_thermo_step(ch_thermo_t *s, float t, uint8_t *fan, uint8_t *fog);
void base_thermo_reset_cycle(ch_thermo_t *s);

/* 15-minute slot accumulator for the flash log record. */
typedef struct {
    float    thi_sum, thi_max, rh_sum;
    uint32_t slot;
    uint16_t good_n, fan_n;
    uint8_t  fog_n, fault, prev_fog, active;
} ch_log_t;

void log_init(ch_log_t *l);
/* Account one sample with its final outputs; sets out->log_* when the previous slot closed. */
void log_step(ch_log_t *l, const ch_sample_t *s, int bad, float thi, ch_out_t *out);

/* Real controller state, overlaid on ch_state_t. Later tasks add fields. */
struct ch_impl {
    ch_config_t cfg;
    uint32_t    last_n;
    int16_t     last_thi_d, last_tw_c, last_thp_d, last_fc_d;   /* last good sample */
    ch_fc_t     fc;
    ch_fog_t    fog;
    ch_wel_t    wel;
    ch_thermo_t thermo;
    ch_log_t    log;
    uint32_t    prev_t;                  /* t of the previous good sample */
    uint8_t     have_prev;
    uint8_t     disc;                    /* this good sample was a time discontinuity (shared with Task 5) */
    uint8_t     in_fault;                /* inside a run of bad samples */
    uint8_t     zone;                    /* 0..3 */
    uint8_t     precool;                 /* zone entered on the forecast, air still below its enter level */
};

#endif
