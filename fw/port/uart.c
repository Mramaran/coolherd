/* SCI9 to the DA16600 through r_sci_uart (g_uart_wifi: channel 9, 115200 8N1, callback uart_callback,
 * no DTC, no FIFO; fw/e2/ra_gen/hal_data.c). No read() is ever started, so every received byte arrives in the
 * callback as UART_EVENT_RX_CHAR (r_sci_uart.c, RXI handler) and goes into a 512-byte ring. A write copies the
 * bytes into a 320-byte buffer and starts the driver; the buffer is busy until UART_EVENT_TX_COMPLETE (TEI, the
 * last stop bit has left), not UART_EVENT_TX_DATA_EMPTY (last byte only moved to the shift register).
 * The callback runs at interrupt priority 2 and only moves bytes and counts. One core, one producer (the
 * callback) and one consumer (uart_read): compiler barriers order the ring data against the index updates. */
#include <string.h>

#include "hal_data.h"

#include "port.h"

#define UART_RX_RING  512U             /* power of two: indices wrap by mask */
#define UART_TX_BUF   320U

#define UART_ERR_EVENTS (UART_EVENT_ERR_PARITY | UART_EVENT_ERR_FRAMING | UART_EVENT_ERR_OVERFLOW | \
                         UART_EVENT_BREAK_DETECT)

static uint8_t           s_rx[UART_RX_RING];
static volatile uint16_t s_rx_head;    /* written only by the callback */
static volatile uint16_t s_rx_tail;    /* written only by uart_read */
static uint8_t           s_tx[UART_TX_BUF];
static volatile uint8_t  s_tx_busy;
static volatile uint32_t s_errors;
static uint8_t           s_open;

/* FSP error of R_SCI_UART_Open, 0 = FSP_SUCCESS; non-static so read_sym.py can read it on the board. */
volatile uint32_t g_uart_init_err = 0xFFFFFFFFU;
/* Bytes dropped because the receive ring was full (also counted in uart_errors). */
volatile uint32_t g_uart_rx_overflow;

void uart_callback(uart_callback_args_t *p_args)
{
    uint32_t ev = (uint32_t) p_args->event;

    if (ev & (uint32_t) UART_ERR_EVENTS)
    {
        s_errors++;                    /* the character delivered with an error event is dropped */
    }
    else if (ev & (uint32_t) UART_EVENT_RX_CHAR)
    {
        uint16_t head = s_rx_head;
        uint16_t next = (uint16_t) ((head + 1U) & (UART_RX_RING - 1U));
        if (next == s_rx_tail)
        {
            s_errors++;
            g_uart_rx_overflow++;
        }
        else
        {
            s_rx[head] = (uint8_t) p_args->data;
            __COMPILER_BARRIER();      /* the byte is stored before the new head makes it visible */
            s_rx_head  = next;
        }
    }
    else
    {
        /* UART_EVENT_RX_COMPLETE (never: no read() is started) and UART_EVENT_TX_DATA_EMPTY need nothing. */
    }

    if (ev & (uint32_t) UART_EVENT_TX_COMPLETE)
    {
        s_tx_busy = 0U;
    }
}

void uart_init(void)
{
    fsp_err_t err = g_uart_wifi.p_api->open(g_uart_wifi.p_ctrl, g_uart_wifi.p_cfg);
    s_open          = (uint8_t) (FSP_SUCCESS == err);
    g_uart_init_err = (uint32_t) err;
}

uint16_t uart_read(uint8_t *buf, uint16_t cap)
{
    uint16_t n    = 0U;
    uint16_t tail = s_rx_tail;
    uint16_t head = s_rx_head;

    __COMPILER_BARRIER();              /* no s_rx load moves above the head load */
    if (NULL == buf)
    {
        return 0U;
    }
    while (n < cap && tail != head)
    {
        buf[n++] = s_rx[tail];
        tail     = (uint16_t) ((tail + 1U) & (UART_RX_RING - 1U));
    }
    __COMPILER_BARRIER();              /* the bytes are copied out before the slots are given back */
    s_rx_tail = tail;
    return n;
}

int uart_write(const char *bytes, uint16_t len)
{
    if (!s_open || s_tx_busy || NULL == bytes || 0U == len || len > UART_TX_BUF)
    {
        return -1;
    }
    memcpy(s_tx, bytes, len);
    s_tx_busy = 1U;                    /* before the start: TX_COMPLETE can only follow it */
    if (FSP_SUCCESS != g_uart_wifi.p_api->write(g_uart_wifi.p_ctrl, s_tx, len))
    {
        s_tx_busy = 0U;
        return -1;
    }
    return 0;
}

uint32_t uart_errors(void)
{
    return s_errors;
}
