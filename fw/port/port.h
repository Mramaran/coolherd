/* Board port: the only layer that includes FSP headers. Tasks 9-11 add tick, board I/O, UART, sensor and store. */
#ifndef PORT_H
#define PORT_H

#include <stdint.h>

#ifndef CH_FW_NAME
#error "CH_FW_NAME is set by fw/Makefile (FWNAME=...)"
#endif

extern volatile uint32_t g_ticks;

#endif /* PORT_H */
