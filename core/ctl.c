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
    cfg->delta_d = 20;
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
}

void ctl_set_config(ch_state_t *st, const ch_config_t *cfg)
{
    impl(st)->cfg = *cfg;
}

void ctl_step(ch_state_t *st, const ch_sample_t *s, ch_out_t *out)
{
    memset(out, 0, sizeof *out);
    impl(st)->last_n = s->n;
    out->n = s->n;
}
