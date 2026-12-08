/* generated HAL header file - do not edit */
#ifndef HAL_DATA_H_
#define HAL_DATA_H_
#include <stdint.h>
#include "bsp_api.h"
#include "common_data.h"
#include "r_iwdt.h"
#include "r_wdt_api.h"
#include "r_agt.h"
#include "r_timer_api.h"
#include "r_flash_hp.h"
#include "r_flash_api.h"
#include "rm_comms_i2c.h"
#include "rm_comms_api.h"
#include "rm_hs400x.h"
#include "rm_hs400x_api.h"
#include "r_sci_uart.h"
#include "r_uart_api.h"
FSP_HEADER
/** WDT on IWDT Instance. */
extern const wdt_instance_t g_iwdt;

/** Access the IWDT instance using these structures when calling API functions directly (::p_api is not used). */
extern iwdt_instance_ctrl_t g_iwdt_ctrl;
extern const wdt_cfg_t g_iwdt_cfg;

#ifndef NULL
void NULL(wdt_callback_args_t *p_args);
#endif
/** AGT Timer Instance */
extern const timer_instance_t g_tick_timer;

/** Access the AGT instance using these structures when calling API functions directly (::p_api is not used). */
extern agt_instance_ctrl_t g_tick_timer_ctrl;
extern const timer_cfg_t g_tick_timer_cfg;

#ifndef tick_callback
void tick_callback(timer_callback_args_t *p_args);
#endif
/* Flash on Flash HP Instance */
extern const flash_instance_t g_flash;

/** Access the Flash HP instance using these structures when calling API functions directly (::p_api is not used). */
extern flash_hp_instance_ctrl_t g_flash_ctrl;
extern const flash_cfg_t g_flash_cfg;

#ifndef NULL
void NULL(flash_callback_args_t *p_args);
#endif
/* I2C Communication Device */
extern const rm_comms_instance_t g_comms_i2c_device0;
extern rm_comms_i2c_instance_ctrl_t g_comms_i2c_device0_ctrl;
extern const rm_comms_cfg_t g_comms_i2c_device0_cfg;
#ifndef rm_hs400x_comms_i2c_callback
void rm_hs400x_comms_i2c_callback(rm_comms_callback_args_t *p_args);
#endif
/* HS400X Sensor */
extern const rm_hs400x_instance_t g_hs400x_sensor0;
extern rm_hs400x_instance_ctrl_t g_hs400x_sensor0_ctrl;
extern const rm_hs400x_cfg_t g_hs400x_sensor0_cfg;
#ifndef hs400x_comms_i2c_callback
void hs400x_comms_i2c_callback(rm_hs400x_callback_args_t *p_args);
#endif
/** UART on SCI Instance. */
extern const uart_instance_t g_uart_wifi;

/** Access the UART instance using these structures when calling API functions directly (::p_api is not used). */
extern sci_uart_instance_ctrl_t g_uart_wifi_ctrl;
extern const uart_cfg_t g_uart_wifi_cfg;
extern const sci_uart_extended_cfg_t g_uart_wifi_cfg_extend;

#ifndef uart_callback
void uart_callback(uart_callback_args_t *p_args);
#endif
void hal_entry(void);
void g_hal_init(void);
FSP_FOOTER
#endif /* HAL_DATA_H_ */
