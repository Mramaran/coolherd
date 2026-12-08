#include <math.h>
#include <string.h>
#include "coolherd.h"
#include "internal.h"

_Static_assert(sizeof(struct ch_impl) <= sizeof(ch_state_t), "state too big");
_Static_assert(_Alignof(struct ch_impl) <= _Alignof(ch_state_t), "state alignment");

static struct ch_impl *impl(ch_state_t *st) { return (struct ch_impl *)(void *)st; }

void ctl_config_default(ch_config_t *cfg)
{
    memset(cfg, 0, sizeof *cfg);
    cfg->ctl = CH_CTL_COOLHERD;
    cfg->learn = 1u;
    cfg->use_forecast = 1u;
    cfg->thr_d[0] = 720;
    cfg->thr_d[1] = 780;
    cfg->thr_d[2] = 840;
    cfg->hyst_d = 10;
    cfg->delta_d = 10;
    cfg->delta_max_d = 10;
    cfg->eps0_c = 50u;
    cfg->mu0_c = 100u;
    cfg->severe_thih_d = 1000u;
    cfg->tz_offset_s = 19800;
}

uint32_t ctl_state_size(void) { return (uint32_t)sizeof(ch_state_t); }

void ctl_abi_sizes(uint16_t out[3])
{
    out[0] = (uint16_t)sizeof(ch_sample_t);
    out[1] = (uint16_t)sizeof(ch_config_t);
    out[2] = (uint16_t)sizeof(ch_out_t);
}

void ctl_init(ch_state_t *st, const ch_config_t *cfg)
{
    memset(st, 0, sizeof *st);
    impl(st)->cfg = *cfg;
    fog_init(&impl(st)->fog, cfg);
    fc_init(&impl(st)->fc);
    wel_init(&impl(st)->wel);
    log_init(&impl(st)->log);
}

/* Design 4.4, first time sync: drop the clock-indexed state (forecast window and daily profile, welfare
   counters, the log slot being accumulated, the previous-sample time) and keep configuration, eps, mu,
   the fog cycle, the zone, pre-cooling and the thermostat. */
void ctl_time_sync_reset(ch_state_t *st)
{
    struct ch_impl *c = impl(st);
    fc_init(&c->fc);
    wel_init(&c->wel);
    log_init(&c->log);
    c->prev_t = 0u;
    c->have_prev = 0u;
    c->disc = 0u;
}

/* Spec 3.3: a controller change (C;ctl=) resets the state to defaults; so does a time-zone change,
   since every local-time accumulator would otherwise straddle two clocks. Other changes keep it. */
void ctl_set_config(ch_state_t *st, const ch_config_t *cfg)
{
    struct ch_impl *c = impl(st);
    if (cfg->ctl != c->cfg.ctl || cfg->tz_offset_s != c->cfg.tz_offset_s) {
        ctl_init(st, cfg);
        return;
    }
    c->cfg = *cfg;
}

static int16_t round_i16(float v) { return (int16_t)lroundf(v); }

static int sample_bad(const ch_sample_t *s)
{
    return s->valid == 0u || s->t_c < -1000 || s->t_c > 6000 || s->rh_c > 10000u;
}

static void step_core(struct ch_impl *c, const ch_sample_t *s, ch_out_t *out)
{
    memset(out, 0, sizeof *out);
    c->last_n = s->n;
    out->n = s->n;
    if (sample_bad(s)) {
        fog_cancel(&c->fog);
        base_thermo_reset_cycle(&c->thermo);
        out->eps_c = (uint16_t)lroundf(c->fog.eps * 100.0f);
        out->mu_c = (uint16_t)lroundf(c->fog.mu * 100.0f);
        out->fan = 1u;
        out->fog = 0u;
        out->why = CH_WHY_FAILSAFE;
        out->fault = 1u;
        out->thi_d = c->last_thi_d;
        out->tw_c = c->last_tw_c;
        out->thp_d = c->last_thp_d;
        out->fc_d = c->last_fc_d;
        out->zone = c->zone;             /* design 4.3: report the zone held before the fault */
        if (!c->in_fault)
            out->events |= (uint16_t)(CH_EVT_SENSOR_FAULT | CH_EVT_FAILSAFE_ON);
        c->in_fault = 1u;
        return;
    }
    c->in_fault = 0u;

    float t = (float)s->t_c / 100.0f;
    float rh = (float)s->rh_c / 100.0f;
    c->last_thi_d = out->thi_d = round_i16(psy_thi(t, rh) * 10.0f);
    c->last_tw_c = out->tw_c = round_i16(psy_tw(t, rh) * 100.0f);

    /* Discontinuity rule, evaluated once per good sample; later modules read c->disc. */
    c->disc = (uint8_t)(c->have_prev && (s->t < c->prev_t || s->t - c->prev_t > CH_GAP_S));
    c->prev_t = s->t;
    c->have_prev = 1u;
    if (c->disc) {
        fc_reset_window(&c->fc);
        fog_disc(&c->fog);
        wel_disc(&c->wel);
    }

    int64_t local = (int64_t)s->t + (int64_t)c->cfg.tz_offset_s;
    if (local < 0)
        local = 0;
    uint32_t local_s = (uint32_t)(local % 86400);
    uint32_t day = (uint32_t)(local / 86400);
    float thi = psy_thi(t, rh);
    fc_push(&c->fc, thi, local_s, day);
    out->events |= wel_step(&c->wel, thi, local_s, day, &c->cfg, &out->advisory_day);
    {
        long th = lroundf(c->wel.thih * 10.0f);
        out->thih_today_d = (uint16_t)(th > 65535L ? 65535L : th);
    }
    float fc = fc_forecast(&c->fc, thi, local_s);
    c->last_fc_d = out->fc_d = round_i16(fc * 10.0f);

    fog_res_t fr;
    memset(&fr, 0, sizeof fr);
    if (c->cfg.ctl == CH_CTL_COOLHERD || c->cfg.ctl == CH_CTL_THI) {
        float thi_up = thi;
        if (c->cfg.ctl == CH_CTL_COOLHERD && c->cfg.use_forecast && fc > thi_up)
            thi_up = fc;
        uint8_t old = c->zone;
        uint8_t zn = zone_next(old, thi_up, thi, &c->cfg);
        if (zn != old) {
            out->events |= CH_EVT_ZONE;
            if (zn == 3u)
                out->events |= CH_EVT_HEAT_SEVERE;
            c->zone = zn;
            c->precool = (uint8_t)(zn > old && thi < zone_enter_level(&c->cfg, zn));
        } else if (c->precool && (zn == 0u || thi >= zone_enter_level(&c->cfg, zn))) {
            c->precool = 0u;
        }
        out->zone = c->zone;
        out->fan = (uint8_t)(c->zone >= 1u);
        out->alert = (uint8_t)(c->zone == 3u);
        fog_step(&c->fog, c->zone, t, rh, (uint8_t)(c->cfg.ctl == CH_CTL_COOLHERD), &c->cfg, &fr);
        out->fog = fr.fog;
        if (fr.blocked_event)
            out->events |= CH_EVT_FOG_BLOCKED;
        uint8_t fog_why = fr.why;
        if (fog_why == CH_WHY_NONE && c->precool)
            fog_why = CH_WHY_PRECOOL;
        out->why = fog_why;
    } else {
        if (c->cfg.ctl == CH_CTL_TIMER)
            base_timer(local_s, &out->fan, &out->fog);
        else
            base_thermo_step(&c->thermo, t, &out->fan, &out->fog);
        c->zone = zone_next(c->zone, thi, thi, &c->cfg);
        out->zone = c->zone;
        out->why = out->fog ? CH_WHY_FOGGING : CH_WHY_NONE;
        psy_pred_t p;
        psy_predict(t, rh, c->fog.eps, c->fog.mu, &p);
        fr.thp = p.thi2;
        fr.gain = p.gain;
    }
    /* thp/gain use eps/mu as they were before this sample's update; eps_c/mu_c are after it. */
    c->last_thp_d = out->thp_d = round_i16(fr.thp * 10.0f);
    out->gain_d = round_i16(fr.gain * 10.0f);
    out->eps_c = (uint16_t)lroundf(c->fog.eps * 100.0f);
    out->mu_c = (uint16_t)lroundf(c->fog.mu * 100.0f);
}

void ctl_step(ch_state_t *st, const ch_sample_t *s, ch_out_t *out)
{
    struct ch_impl *c = impl(st);
    step_core(c, s, out);
    int bad = sample_bad(s);
    float thi = 0.0f;
    if (!bad)
        thi = psy_thi((float)s->t_c / 100.0f, (float)s->rh_c / 100.0f);
    log_step(&c->log, s, bad, thi, out);
}
