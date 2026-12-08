#ifndef COOLHERD_INTERNAL_H
#define COOLHERD_INTERNAL_H
#include "coolherd.h"

/* Real controller state, overlaid on ch_state_t. Later tasks add fields. */
struct ch_impl {
    ch_config_t cfg;
    uint32_t    last_n;
};

#endif
