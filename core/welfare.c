#include <math.h>
#include <string.h>
#include "coolherd.h"
#include "internal.h"

#define WEL_NIGHT_FULL   0x3FFu    /* all 10 night hours closed */
#define WEL_SEVERE_N     720u      /* samples at or above CH_WELFARE_THI_SEVERE that make a severe day */
#define WEL_RECOVERY_K   5.0f      /* THI points the night minimum must lie below the day mean */

void wel_init(ch_wel_t *w)
{
    memset(w, 0, sizeof *w);
    w->hour = -1;
}

void wel_disc(ch_wel_t *w)
{
    w->hsum = 0.0f;
    w->hn = 0u;
    w->hour = -1;
    w->night_bad = 1u;
    w->dsum = 0.0f;        /* a day mean spanning the gap would judge the next night against stale air */
    w->dn = 0u;
    w->dmean_ok = 0u;
}

static int night_slot(int h)
{
    return h >= 20 ? h - 20 : (h < 6 ? h + 4 : -1);
}

uint16_t wel_step(ch_wel_t *w, float thi, uint32_t local_s, uint32_t day,
                  const ch_config_t *cfg, uint32_t *advisory_day)
{
    uint16_t ev = 0u;
    int h = (int)(local_s / 3600u);
    *advisory_day = 0u;

    /* New local day: judge the finished one, then reset its counters. */
    if (w->have_day && day != w->day) {
        if (day > w->day &&
            (w->thih >= (float)cfg->severe_thih_d / 10.0f || w->sev_n >= WEL_SEVERE_N)) {
            ev |= CH_EVT_YIELD_ADVISORY;
            *advisory_day = w->day + 3u;
        }
        w->thih = 0.0f;
        w->sev_n = 0u;
        if (!w->in_night && h >= 6 && h < 20) {   /* stale samples of an earlier day */
            w->dsum = 0.0f;
            w->dn = 0u;
        }
    }
    w->day = day;
    w->have_day = 1u;

    /* Close the finished clock hour first. */
    if (w->hour >= 0 && (w->hour != h || w->hday != day)) {
        if (w->hn > 0u && w->in_night && !w->night_bad) {
            int k = night_slot(w->hour);
            if (k >= 0) {
                float m = w->hsum / (float)w->hn;
                if (w->nmask == 0u || m < w->nmin)
                    w->nmin = m;
                w->nmask = (uint16_t)(w->nmask | (1u << k));
            }
        }
        w->hsum = 0.0f;
        w->hn = 0u;
        w->hour = -1;
    }

    if (w->in_night && h >= 6 && h < 20) {        /* night over */
        if (h == 6 && !w->night_bad && w->nmask == WEL_NIGHT_FULL && w->dmean_ok &&
            w->nmin > w->dmean - WEL_RECOVERY_K)
            ev |= CH_EVT_NIGHT_NO_RECOVERY;
        w->in_night = 0u;
        w->dmean_ok = 0u;
        w->dsum = 0.0f;
        w->dn = 0u;
    } else if (!w->in_night && (h >= 20 || h < 6)) {   /* night starts: freeze the day mean */
        w->dmean_ok = (uint8_t)(w->dn > 0u);
        w->dmean = w->dn > 0u ? w->dsum / (float)w->dn : 0.0f;
        w->dsum = 0.0f;
        w->dn = 0u;
        w->nmin = 0.0f;
        w->nmask = 0u;
        w->night_bad = 0u;
        w->in_night = 1u;
    }

    /* Accumulate this sample. */
    if (w->hour < 0) {
        w->hour = (int8_t)h;
        w->hday = day;
    }
    w->hsum += thi;
    if (w->hn < 65535u)
        w->hn++;
    if (h >= 6 && h < 20) {
        w->dsum += thi;
        if (w->dn < 65535u)
            w->dn++;
    }
    float over = thi - CH_WELFARE_THI_BASE;
    if (over > 0.0f)
        w->thih += over * 10.0f / 3600.0f;
    if (thi >= CH_WELFARE_THI_SEVERE && w->sev_n < 65535u)
        w->sev_n++;
    return ev;
}
