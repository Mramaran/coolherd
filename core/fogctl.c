#include <string.h>
#include "coolherd.h"
#include "internal.h"

#define EPS_MIN       0.05f
#define EPS_MAX       0.95f
#define MU_MIN        1.0f
#define MU_MAX        4.0f
#define LEARN_RATE    0.25f
#define EPS_MIN_DEP   2.0f    /* T0 - Tw0 needed to learn eps */
#define MU_MIN_FALL   0.5f    /* fall needed to learn mu */
#define PROBE_MIN_DEP 3.0f    /* T - Tw needed for a probe pulse */
#define CYCLE         (CH_PULSE_ON + CH_PULSE_OFF)

static float clampf(float v, float lo, float hi)
{
    if (v < lo) return lo;
    if (v > hi) return hi;
    return v;
}

void fog_init(ch_fog_t *f, const ch_config_t *cfg)
{
    memset(f, 0, sizeof *f);
    f->eps = clampf((float)cfg->eps0_c / 100.0f, EPS_MIN, EPS_MAX);
    f->mu = clampf((float)cfg->mu0_c / 100.0f, MU_MIN, MU_MAX);
}

void fog_cancel(ch_fog_t *f)
{
    f->active = 0u;
    f->k = 0u;
    f->probe = 0u;
    f->learning = 0u;
    f->blocked_n = 0u;
    f->blocked = 0u;
}

void fog_disc(ch_fog_t *f)
{
    f->hist_n = 0u;
    f->learning = 0u;
}

static void hist_push(ch_fog_t *f, float t, float e)
{
    const uint8_t cap = (uint8_t)(CH_DRIFT_WIN + 1u);
    if (f->hist_n == cap) {
        memmove(&f->hist_t[0], &f->hist_t[1], (cap - 1u) * sizeof f->hist_t[0]);
        memmove(&f->hist_e[0], &f->hist_e[1], (cap - 1u) * sizeof f->hist_e[0]);
        f->hist_n--;
    }
    f->hist_t[f->hist_n] = t;
    f->hist_e[f->hist_n] = e;
    f->hist_n++;
}

static void start_pulse(ch_fog_t *f, float t, float tw, float e, uint8_t probe,
                        const ch_config_t *cfg)
{
    f->active = 1u;
    f->k = 0u;
    f->probe = probe;
    f->learning = cfg->learn ? 1u : 0u;
    if (!f->learning)
        return;
    f->t0 = t;
    f->tw0 = tw;
    f->e0 = e;
    if (f->hist_n == CH_DRIFT_WIN + 1u) {
        f->drift_t = (t - f->hist_t[0]) / (float)CH_DRIFT_WIN;
        f->drift_e = (e - f->hist_e[0]) / (float)CH_DRIFT_WIN;
    } else {
        f->drift_t = 0.0f;
        f->drift_e = 0.0f;
    }
    f->t_min = t;
    f->e_min = e;
    f->k_min = 0u;
}

static void learn(ch_fog_t *f)
{
    float km = (float)f->k_min;
    float fall = f->t0 + f->drift_t * km - f->t_min;
    float dep = f->t0 - f->tw0;
    if (dep >= EPS_MIN_DEP) {
        float eps_obs = fall / dep;
        f->eps = clampf(f->eps + LEARN_RATE * (eps_obs - f->eps), EPS_MIN, EPS_MAX);
    }
    if (fall >= MU_MIN_FALL) {
        float mu_obs = (f->e_min - f->e0 - f->drift_e * km) / (PSY_GAMMA * fall);
        f->mu = clampf(f->mu + LEARN_RATE * (mu_obs - f->mu), MU_MIN, MU_MAX);
    }
}

void fog_step(ch_fog_t *f, uint8_t zone, float t, float rh, uint8_t gate,
              const ch_config_t *cfg, fog_res_t *res)
{
    psy_pred_t p;
    float tw = psy_tw(t, rh);
    float e = rh / 100.0f * psy_es(t);
    psy_predict(t, rh, f->eps, f->mu, &p);
    memset(res, 0, sizeof *res);
    res->thp = p.thi2;
    res->gain = p.gain;
    res->why = CH_WHY_NONE;

    hist_push(f, t, e);

    if (zone < 2u) {
        fog_cancel(f);
        return;
    }

    if (f->active) {
        f->k++;
        if (f->k >= CYCLE) {
            f->active = 0u;
            f->probe = 0u;
            f->learning = 0u;
        }
    }

    uint8_t blocked_now = 0u;
    if (!f->active) {
        float need = (float)(zone == 2u ? cfg->delta_d : cfg->delta_max_d) / 10.0f;
        if (!gate || p.gain >= need) {
            start_pulse(f, t, tw, e, 0u, cfg);
            res->pulse_started = 1u;
        } else if (cfg->learn && f->blocked_n >= CH_PROBE_WAIT && t - tw >= PROBE_MIN_DEP) {
            start_pulse(f, t, tw, e, 1u, cfg);
            res->pulse_started = 1u;
        } else {
            blocked_now = 1u;
        }
    }

    if (blocked_now) {
        res->why = CH_WHY_BLOCKED;
        res->blocked_event = (uint8_t)!f->blocked;
        f->blocked = 1u;
        if (f->blocked_n < UINT16_MAX)
            f->blocked_n++;
        return;
    }
    f->blocked = 0u;
    f->blocked_n = 0u;

    if (!cfg->learn)
        f->learning = 0u;   /* learn switched off mid-pulse: this pulse teaches nothing */
    if (f->learning && f->k <= CH_SETTLE) {
        if (t < f->t_min) {
            f->t_min = t;
            f->e_min = e;
            f->k_min = f->k;
        }
        if (f->k == CH_SETTLE) {
            learn(f);
            f->learning = 0u;
        }
    }

    if (f->k < CH_PULSE_ON) {
        res->fog = 1u;
        res->why = f->probe ? CH_WHY_PROBE : CH_WHY_FOGGING;
    } else {
        res->why = CH_WHY_OFF_PHASE;
    }
}
