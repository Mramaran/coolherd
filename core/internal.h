#ifndef COOLHERD_INTERNAL_H
#define COOLHERD_INTERNAL_H
#include "coolherd.h"

/* Real controller state, overlaid on ch_state_t. Later tasks add fields. */
struct ch_impl {
    ch_config_t cfg;
    uint32_t    last_n;
    float       eps, mu;                 /* learned in Task 5; start from cfg eps0_c / mu0_c */
    int16_t     last_thi_d, last_tw_c, last_thp_d, last_fc_d;   /* last good sample */
    uint8_t     in_fault;                /* inside a run of bad samples */
};

#endif
