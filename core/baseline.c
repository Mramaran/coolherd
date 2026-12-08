#include "internal.h"

#define TIMER_FAN_ON_S   32400u   /* 09:00:00 local */
#define TIMER_FAN_OFF_S  68400u   /* 19:00:00 */
#define TIMER_FOG_ON_S   39600u   /* 11:00:00 */
#define TIMER_FOG_OFF_S  61200u   /* 17:00:00 */

void base_timer(uint32_t local_s, uint8_t *fan, uint8_t *fog)
{
    *fan = (uint8_t)(local_s >= TIMER_FAN_ON_S && local_s < TIMER_FAN_OFF_S);
    *fog = (uint8_t)(local_s >= TIMER_FOG_ON_S && local_s < TIMER_FOG_OFF_S &&
                     ((local_s - TIMER_FOG_ON_S) / 10u) % 30u < 6u);
}

void base_thermo_reset_cycle(ch_thermo_t *s) { s->k = 0u; }

void base_thermo_step(ch_thermo_t *s, float t, uint8_t *fan, uint8_t *fog)
{
    if (t >= 27.0f)
        s->fan = 1u;
    else if (t < 26.0f)
        s->fan = 0u;

    if (t >= 32.0f) {
        if (!s->fog_en)
            s->k = 0u;
        s->fog_en = 1u;
    } else if (t < 31.0f) {
        s->fog_en = 0u;
    }

    if (s->fog_en) {
        *fog = (uint8_t)(s->k < 6u);
        s->k = (uint8_t)((s->k + 1u) % 30u);
    } else {
        *fog = 0u;
        s->k = 0u;
    }
    *fan = s->fan;
}
