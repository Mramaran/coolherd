#include <math.h>
#include <string.h>
#include "internal.h"

static uint32_t clampu(float v, float scale, float offset, uint32_t hi)
{
    float x = (v - offset) * scale;
    if (!(x > 0.0f))    /* also catches NaN */
        return 0u;
    if (x >= (float)hi)
        return hi;
    long r = lroundf(x);
    return r > (long)hi ? hi : (uint32_t)r;
}

uint32_t logrec_pack(float thi_mean, float thi_max, float rh_mean, uint8_t fan_min, uint8_t fog_pulses, uint8_t fault)
{
    uint32_t fm = fan_min > 15u ? 15u : fan_min;
    uint32_t fp = fog_pulses > 7u ? 7u : fog_pulses;
    return clampu(thi_mean, 4.0f, 50.0f, 255u)
         | (clampu(thi_max, 4.0f, 50.0f, 255u) << 8)
         | (clampu(rh_mean, 1.0f, 0.0f, 100u) << 16)
         | (fm << 23)
         | (fp << 27)
         | ((uint32_t)(fault != 0u) << 30);
}

void logrec_unpack(uint32_t rec, ch_logrec_t *out)
{
    out->thi_mean = (float)(rec & 0xFFu) / 4.0f + 50.0f;
    out->thi_max = (float)((rec >> 8) & 0xFFu) / 4.0f + 50.0f;
    out->rh_mean = (float)((rec >> 16) & 0x7Fu);
    out->fan_min = (uint8_t)((rec >> 23) & 0xFu);
    out->fog_pulses = (uint8_t)((rec >> 27) & 0x7u);
    out->fault = (uint8_t)((rec >> 30) & 1u);
    out->written = (uint8_t)((rec >> 31) == 0u);
}

uint32_t loghdr_pack(uint32_t slot, uint8_t synced, uint8_t sim)
{
    return (0xCu << 28) | ((uint32_t)(synced != 0u) << 27) | ((uint32_t)(sim != 0u) << 26)
         | (slot & 0x03FFFFFFu);
}

void log_init(ch_log_t *l) { memset(l, 0, sizeof *l); }

static uint32_t finish(const ch_log_t *l)
{
    float tm = 0.0f, tx = 0.0f, rm = 0.0f;
    uint8_t fault = l->fault;
    if (l->good_n > 0u) {
        tm = l->thi_sum / (float)l->good_n;
        tx = l->thi_max;
        rm = l->rh_sum / (float)l->good_n;
    } else {
        fault = 1u;
    }
    uint32_t fan_min = ((uint32_t)l->fan_n + CH_SAMPLES_PER_MIN / 2u) / CH_SAMPLES_PER_MIN;
    return logrec_pack(tm, tx, rm, (uint8_t)(fan_min > 15u ? 15u : fan_min), l->fog_n, fault);
}

void log_step(ch_log_t *l, const ch_sample_t *s, int bad, float thi, ch_out_t *out)
{
    uint32_t slot = s->t / CH_SLOT_S;
    if (l->active && slot != l->slot) {
        out->log_ready = 1u;
        out->log_slot = l->slot;
        out->log_record = finish(l);
        uint8_t pf = l->prev_fog;
        log_init(l);
        l->prev_fog = pf;
    }
    if (!l->active) {
        l->active = 1u;
        l->slot = slot;
    }
    if (bad) {
        l->fault = 1u;
    } else {
        l->thi_sum += thi;
        l->rh_sum += (float)s->rh_c / 100.0f;
        if (l->good_n == 0u || thi > l->thi_max)
            l->thi_max = thi;
        if (l->good_n < 65535u)
            l->good_n++;
    }
    if (out->fan == 1u && l->fan_n < 65535u)
        l->fan_n++;
    if (out->fog == 1u && l->prev_fog == 0u && l->fog_n < 255u)
        l->fog_n++;
    l->prev_fog = out->fog;
}
