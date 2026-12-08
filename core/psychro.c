#include <math.h>
#include "coolherd.h"

#define PSY_GAMMA 0.06707715f   /* 0.000662 * 101.325 kPa/K */

float psy_es(float t)
{
    return 0.61094f * expf(17.625f * t / (t + 243.04f));
}

float psy_thi(float t, float rh)
{
    return (1.8f * t + 32.0f) - (0.55f - 0.0055f * rh) * (1.8f * t - 26.0f);
}

float psy_tw(float t, float rh)
{
    if (rh < 5.0f)  rh = 5.0f;
    if (rh > 99.0f) rh = 99.0f;
    return t * atanf(0.151977f * sqrtf(rh + 8.313659f)) + atanf(t + rh) - atanf(rh - 1.676331f)
         + 0.00391838f * rh * sqrtf(rh) * atanf(0.023101f * rh) - 4.686035f;
}

void psy_predict(float t, float rh, float eps, float mu, psy_pred_t *out)
{
    float tw = psy_tw(t, rh);
    float d  = t - tw;
    if (d < 0.0f) d = 0.0f;
    float dt = eps * d;
    float t2 = t - dt;
    float e  = rh / 100.0f * psy_es(t);
    float e2 = e + mu * PSY_GAMMA * dt;
    float rh2 = 100.0f * e2 / psy_es(t2);
    if (rh2 > 100.0f) rh2 = 100.0f;
    out->t2 = t2;
    out->rh2 = rh2;
    out->thi2 = psy_thi(t2, rh2);
    out->gain = psy_thi(t, rh) - out->thi2;
}
