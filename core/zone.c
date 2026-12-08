#include "coolherd.h"
#include "internal.h"

static float enter_level(const ch_config_t *cfg, uint8_t z)
{
    return (float)(cfg->thr_d[z - 1u] + cfg->hyst_d) / 10.0f;
}

static float leave_level(const ch_config_t *cfg, uint8_t z)
{
    return (float)(cfg->thr_d[z - 1u] - cfg->hyst_d) / 10.0f;
}

float zone_enter_level(const ch_config_t *cfg, uint8_t z)
{
    return enter_level(cfg, (uint8_t)(z < 1u ? 1u : (z > 3u ? 3u : z)));
}

uint8_t zone_next(uint8_t zone, float thi_up, float thi_now, const ch_config_t *cfg)
{
    if (zone > 3u)
        zone = 3u;
    for (uint8_t z = 3u; z > zone; z--) {
        if (thi_up >= enter_level(cfg, z))
            return z;
    }
    while (zone > 0u && thi_now < leave_level(cfg, zone) && thi_up < enter_level(cfg, zone))
        zone--;
    return zone;
}
