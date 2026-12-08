/* HS4001 through the FSP rm_hs400x driver (No-Hold measurement, RM_HS400X_CFG_MEASUREMENT_TYPE 2), design 4.4.
 * g_hs400x_sensor0 -> g_comms_i2c_device0 (slave 0x54) -> g_i2c0 (r_sci_i2c channel 0), fw/e2/ra_gen/.
 *
 * Call sequence of rm_hs400x.c: open; measurementStart; on the callback, read; read again while the event is
 * RM_HS400X_EVENT_MEASUREMENT_NOT_COMPLETE; dataCalculate. Without an RTOS rm_comms_i2c does not block once the
 * driver is open, so the callback (I2C interrupt) only records the event and sensor_step advances one state per
 * 100 ms tick. Only open blocks: rm_hs400x waits for each of its three setup transfers with R_BSP_SoftwareDelay.
 *
 * Conversion (RM_HS400X_DataCalculate in this FSP): x = float value; integer_part = (int16_t) x, truncated toward
 * zero; decimal_part = (int16_t) ((x - integer_part) * 100), also truncated toward zero. Both carry the sign of x
 * (-3.756 gives -3 and -75), so hundredths = integer_part * 100 + decimal_part for negative values as well. */
#include "hal_data.h"

#include "port.h"

#define SENSOR_PERIOD_MS     2000U     /* a reading started every 2 s [spec] */
#define SENSOR_STALE_MS      6000U     /* last good reading older than this is a fault [spec] */
/* One request pending longer than this is a driver error for the cycle. A 5-byte transfer at 100 kHz takes under
 * 1 ms, so 3 ticks is a wide margin, and start + one read + one re-read (900 ms) still end before the next start. */
#define SENSOR_PENDING_MS    300U
#define SENSOR_REREAD_MAX    3U        /* reads answered NOT_COMPLETE before the cycle counts as an error */
/* Open retry when the sensor was absent at boot. A failed open costs about 3 ms (NACK), and 2 s keeps recovery
 * within the 6 s fault window. */
#define SENSOR_REOPEN_MS     2000U

#define T_MIN  (-1000)
#define T_MAX  6000
#define RH_MIN 0
#define RH_MAX 10000

#define EVT_NONE 0xFFU                 /* no callback since the last request; rm_hs400x_event_t is 0..4 */

/* Diagnostics, readable with read_sym.py. Stages of g_sensor_err_stage: */
enum
{
    ERR_NONE = 0,
    ERR_OPEN,                          /* code: fsp_err_t of the I2C bus open or RM_HS400X_Open */
    ERR_START_CALL,                    /* code: fsp_err_t of measurementStart */
    ERR_START_EVENT,                   /* code: rm_hs400x_event_t answered to the start */
    ERR_START_TIMEOUT,
    ERR_READ_CALL,                     /* code: fsp_err_t of read */
    ERR_READ_EVENT,                    /* code: rm_hs400x_event_t answered to the read */
    ERR_READ_TIMEOUT,
    ERR_READ_NOT_COMPLETE,             /* code: number of reads */
    ERR_CALCULATE,                     /* code: fsp_err_t of dataCalculate (FSP_ERR_SENSOR_INVALID_DATA = CRC) */
    ERR_RANGE,                         /* code: 1 temperature, 2 humidity */
};
volatile uint32_t g_sensor_open_err = 0xFFFFFFFFU;  /* 0 = FSP_SUCCESS after the last open attempt */
volatile uint32_t g_sensor_err_stage;
volatile uint32_t g_sensor_err_code;
volatile uint32_t g_sensor_cycles;                   /* completed good readings */
volatile uint32_t g_sensor_errors;                   /* cycles ended by an error */

typedef enum
{
    ST_CLOSED,                         /* open failed; retried every SENSOR_REOPEN_MS */
    ST_IDLE,
    ST_WAIT_START,
    ST_WAIT_READ,
} sensor_state_t;

static volatile uint8_t s_evt = EVT_NONE;            /* written by the I2C interrupt */

static uint8_t              s_bus_open;
static sensor_state_t       s_state = ST_CLOSED;
static uint32_t             s_cycle_ms;              /* start of the current cycle, or of the last open attempt */
static uint32_t             s_req_ms;                /* when the pending request was issued */
static uint8_t              s_reads;
static rm_hs400x_raw_data_t s_raw;

static uint8_t  s_have_good;
static uint8_t  s_driver_err;                        /* the last finished cycle failed */
static uint32_t s_good_ms;
static int16_t  s_t_c;
static uint16_t s_rh_c;

void hs400x_comms_i2c_callback(rm_hs400x_callback_args_t *p_args)
{
    s_evt = (uint8_t) p_args->event;
}

static void cycle_failed(uint32_t stage, uint32_t code)
{
    g_sensor_err_stage = stage;
    g_sensor_err_code  = code;
    g_sensor_errors++;
    s_driver_err = 1U;
    s_state      = ST_IDLE;
}

/* A request that never called back may still own the bus; abort it so the next cycle can start. */
static void cycle_timed_out(uint32_t stage)
{
    (void) g_i2c0.p_api->abort(g_i2c0.p_ctrl);
    cycle_failed(stage, 0U);
}

static void sensor_open(uint32_t now_ms)
{
    fsp_err_t err = FSP_SUCCESS;

    s_cycle_ms = now_ms;
    if (!s_bus_open)
    {
        /* rm_comms_i2c needs the bus driver open (rm_comms_i2c_bus_status_check); g_common_init does not open it. */
        err = g_i2c0.p_api->open(g_i2c0.p_ctrl, g_i2c0.p_cfg);
        s_bus_open = (uint8_t) (FSP_SUCCESS == err);
    }
    else
    {
        /* rm_hs400x does not abort a setup transfer that timed out, which would leave SCI0 busy and make every
         * later slaveAddressSet fail with FSP_ERR_IN_USE; abort it first. A failed RM_HS400X_Open also leaves the
         * comms device open; close it so the next open starts clean. */
        (void) g_i2c0.p_api->abort(g_i2c0.p_ctrl);
        (void) g_comms_i2c_device0.p_api->close(g_comms_i2c_device0.p_ctrl);
    }
    if (FSP_SUCCESS == err)
    {
        err = g_hs400x_sensor0.p_api->open(g_hs400x_sensor0.p_ctrl, g_hs400x_sensor0.p_cfg);
    }
    g_sensor_open_err = (uint32_t) err;
    if (FSP_SUCCESS == err)
    {
        s_state = ST_IDLE;
        s_cycle_ms = now_ms - SENSOR_PERIOD_MS;      /* first reading on the next step */
    }
    else
    {
        g_sensor_err_stage = ERR_OPEN;
        g_sensor_err_code  = (uint32_t) err;
        s_driver_err       = 1U;
        s_state            = ST_CLOSED;
    }
}

void sensor_init(void)
{
    sensor_open(tick_now_ms());
}

static void issue_read(uint32_t now_ms)
{
    s_evt    = EVT_NONE;
    s_req_ms = now_ms;
    s_reads++;
    fsp_err_t err = g_hs400x_sensor0.p_api->read(g_hs400x_sensor0.p_ctrl, &s_raw);
    if (FSP_SUCCESS == err)
    {
        s_state = ST_WAIT_READ;
    }
    else
    {
        cycle_failed(ERR_READ_CALL, (uint32_t) err);
    }
}

static void collect(uint32_t now_ms)
{
    rm_hs400x_data_t data;
    fsp_err_t err = g_hs400x_sensor0.p_api->dataCalculate(g_hs400x_sensor0.p_ctrl, &s_raw, &data);
    if (FSP_SUCCESS != err)
    {
        cycle_failed(ERR_CALCULATE, (uint32_t) err);
        return;
    }
    int32_t t  = (int32_t) data.temperature.integer_part * 100 + (int32_t) data.temperature.decimal_part;
    int32_t rh = (int32_t) data.humidity.integer_part * 100 + (int32_t) data.humidity.decimal_part;
    if (t < T_MIN || t > T_MAX)
    {
        cycle_failed(ERR_RANGE, 1U);
        return;
    }
    if (rh < RH_MIN || rh > RH_MAX)
    {
        cycle_failed(ERR_RANGE, 2U);
        return;
    }
    s_t_c        = (int16_t) t;
    s_rh_c       = (uint16_t) rh;
    s_good_ms    = now_ms;
    s_have_good  = 1U;
    s_driver_err = 0U;
    g_sensor_cycles++;
    s_state = ST_IDLE;
}

void sensor_step(uint32_t now_ms)
{
    uint8_t evt = s_evt;

    switch (s_state)
    {
        case ST_CLOSED:
            if ((uint32_t) (now_ms - s_cycle_ms) >= SENSOR_REOPEN_MS)
            {
                sensor_open(now_ms);
            }
            break;

        case ST_IDLE:
            if ((uint32_t) (now_ms - s_cycle_ms) >= SENSOR_PERIOD_MS)
            {
                s_cycle_ms = now_ms;
                s_reads    = 0U;
                s_evt      = EVT_NONE;
                s_req_ms   = now_ms;
                fsp_err_t err = g_hs400x_sensor0.p_api->measurementStart(g_hs400x_sensor0.p_ctrl);
                if (FSP_SUCCESS == err)
                {
                    s_state = ST_WAIT_START;
                }
                else
                {
                    cycle_failed(ERR_START_CALL, (uint32_t) err);
                }
            }
            break;

        case ST_WAIT_START:
            if (EVT_NONE == evt)
            {
                if ((uint32_t) (now_ms - s_req_ms) >= SENSOR_PENDING_MS)
                {
                    cycle_timed_out(ERR_START_TIMEOUT);
                }
            }
            else if ((uint8_t) RM_HS400X_EVENT_SUCCESS == evt)
            {
                issue_read(now_ms);    /* at least one tick after the start: the conversion has had >= 100 ms */
            }
            else
            {
                cycle_failed(ERR_START_EVENT, evt);
            }
            break;

        case ST_WAIT_READ:
            if (EVT_NONE == evt)
            {
                if ((uint32_t) (now_ms - s_req_ms) >= SENSOR_PENDING_MS)
                {
                    cycle_timed_out(ERR_READ_TIMEOUT);
                }
            }
            else if ((uint8_t) RM_HS400X_EVENT_SUCCESS == evt)
            {
                collect(now_ms);
            }
            else if ((uint8_t) RM_HS400X_EVENT_MEASUREMENT_NOT_COMPLETE == evt)
            {
                if (s_reads >= SENSOR_REREAD_MAX)
                {
                    cycle_failed(ERR_READ_NOT_COMPLETE, s_reads);
                }
                else
                {
                    issue_read(now_ms);
                }
            }
            else
            {
                cycle_failed(ERR_READ_EVENT, evt);
            }
            break;

        default:
            s_state = ST_IDLE;
            break;
    }
}

int sensor_read(int16_t *t_c, uint16_t *rh_c)
{
    if (!s_have_good || s_driver_err)
    {
        return -1;
    }
    if ((uint32_t) (tick_now_ms() - s_good_ms) > SENSOR_STALE_MS)
    {
        return -1;
    }
    *t_c  = s_t_c;
    *rh_c = s_rh_c;
    return 0;
}
