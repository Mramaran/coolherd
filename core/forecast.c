#include <math.h>
#include <string.h>
#include "internal.h"

void fc_init(ch_fc_t *fc)
{
    memset(fc, 0, sizeof *fc);
    fc->hour = -1;
    fc->mask_day = 0xFFFFFFFFu;
}

void fc_reset_window(ch_fc_t *fc)
{
    memset(fc->means, 0, sizeof fc->means);
    fc->n_means = 0u;
    fc->min_sum = 0.0f;
    fc->min_n = 0u;
    fc->hour_sum = 0.0f;
    fc->hour_n = 0u;
    fc->hour = -1;
}

static void finish_hour(ch_fc_t *fc)
{
    if (fc->hour < 0 || fc->hour_n < CH_FC_MIN_HOUR)
        return;
    uint32_t h = (uint32_t)fc->hour;
    uint32_t bit = 1u << h;
    float mean = fc->hour_sum / (float)fc->hour_n;
    if (fc->prof_set & bit)
        fc->prof[h] += 0.3f * (mean - fc->prof[h]);
    else
        fc->prof[h] = mean;
    fc->prof_set |= bit;
    if (fc->mask_day != fc->hour_day) {
        fc->mask_day = fc->hour_day;
        fc->day_mask = 0u;
    }
    fc->day_mask |= bit;
    if (fc->day_mask == 0xFFFFFFu) {
        if (fc->prof_days < 255u)
            fc->prof_days++;
        fc->day_mask = 0u;
    }
}

void fc_push(ch_fc_t *fc, float thi, uint32_t local_s, uint32_t day)
{
    int8_t hour = (int8_t)((local_s / 3600u) % 24u);
    if (fc->hour != hour || fc->hour_day != day) {
        finish_hour(fc);
        fc->hour = hour;
        fc->hour_day = day;
        fc->hour_sum = 0.0f;
        fc->hour_n = 0u;
    }
    fc->hour_sum += thi;
    if (fc->hour_n < 0xFFFFu)
        fc->hour_n++;

    fc->min_sum += thi;
    if (++fc->min_n == CH_SAMPLES_PER_MIN) {
        float m = fc->min_sum / (float)CH_SAMPLES_PER_MIN;
        fc->min_sum = 0.0f;
        fc->min_n = 0u;
        if (fc->n_means == CH_FC_MEANS) {
            memmove(fc->means, fc->means + 1, (CH_FC_MEANS - 1u) * sizeof fc->means[0]);
            fc->means[CH_FC_MEANS - 1u] = m;
        } else {
            fc->means[fc->n_means++] = m;
        }
    }
}

/* Least-squares slope of the means against minute index, THI per minute. */
static float slope(const ch_fc_t *fc)
{
    uint32_t n = fc->n_means;
    if (n < 3u)
        return 0.0f;
    float xm = (float)(n - 1u) / 2.0f, ym = 0.0f;
    for (uint32_t i = 0; i < n; i++)
        ym += fc->means[i];
    ym /= (float)n;
    float num = 0.0f, den = 0.0f;
    for (uint32_t i = 0; i < n; i++) {
        float dx = (float)i - xm;
        num += dx * (fc->means[i] - ym);
        den += dx * dx;
    }
    return num / den;
}

/* Linear interpolation between hour centres (hh:30), wrapping at midnight. */
static float profile(const ch_fc_t *fc, uint32_t sec)
{
    sec %= 86400u;
    uint32_t shifted = sec + 86400u - 1800u;      /* seconds since the previous centre */
    uint32_t h0 = (shifted / 3600u) % 24u;
    uint32_t h1 = (h0 + 1u) % 24u;
    float frac = (float)(shifted % 3600u) / 3600.0f;
    return fc->prof[h0] + frac * (fc->prof[h1] - fc->prof[h0]);
}

float fc_forecast(const ch_fc_t *fc, float thi_now, uint32_t local_s)
{
    float sl = slope(fc);
    if (fc->prof_days < 2u)
        return thi_now + sl * (float)CH_FC_HORIZON_MIN;
    return thi_now + 0.5f * sl * (float)CH_FC_HORIZON_MIN
         + 0.5f * (profile(fc, local_s + CH_FC_HORIZON_MIN * 60u) - profile(fc, local_s));
}
