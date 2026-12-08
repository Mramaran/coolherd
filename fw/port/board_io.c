/* Board pins of Task 8 (fw/e2/ra_gen/pin_data.c, configured by R_IOPORT_Open in hal_warmstart.c):
 * LED1 P104 and LED2 P112 outputs, active high; S1 P304 input, active low with an external pull-up. */
#include "hal_data.h"

#include "coolherd.h"
#include "port.h"

#define PIN_LED1 BSP_IO_PORT_01_PIN_04
#define PIN_LED2 BSP_IO_PORT_01_PIN_12
#define PIN_S1   BSP_IO_PORT_03_PIN_04

/* OFS0 bit 1 = 0 selects IWDT auto-start after reset (r_iwdt.c L33 IWDT_PRV_OFS0_AUTO_START_MASK; B0 decoding).
 * This part has no IWDT register-start mode (bsp_feature.h L386), so OFS0 is the only way the IWDT runs.
 * The value is the one this ELF was built with: 0xFFFFFFFF for WDT=0 (fw/Makefile), the generated word for WDT=1. */
#define WDT_AUTO_START ((BSP_CFG_OPTION_SETTING_OFS0 & 0x2U) == 0U)

static uint8_t s_wdt_open;
static uint8_t s_cause_read;
static uint8_t s_cause;

void bio_init(void)
{
    bio_leds(0, 0);
#if WDT_AUTO_START
    /* In auto-start mode with OFS0 NMI disabled R_IWDT_Open only marks the driver open (r_iwdt.c L215-228). */
    s_wdt_open = (FSP_SUCCESS == R_IWDT_Open(&g_iwdt_ctrl, &g_iwdt_cfg));
#else
    s_wdt_open = 0;
#endif
}

void bio_leds(uint8_t led1, uint8_t led2)
{
    (void) R_IOPORT_PinWrite(&g_ioport_ctrl, PIN_LED1, led1 ? BSP_IO_LEVEL_HIGH : BSP_IO_LEVEL_LOW);
    (void) R_IOPORT_PinWrite(&g_ioport_ctrl, PIN_LED2, led2 ? BSP_IO_LEVEL_HIGH : BSP_IO_LEVEL_LOW);
}

uint8_t bio_s1_pressed(void)
{
    bsp_io_level_t level = BSP_IO_LEVEL_HIGH;
    if (FSP_SUCCESS != R_IOPORT_PinRead(&g_ioport_ctrl, PIN_S1, &level))
    {
        return 0;
    }
    return (uint8_t) (BSP_IO_LEVEL_LOW == level);
}

uint8_t bio_reset_cause(void)
{
    if (!s_cause_read)
    {
        uint16_t rstsr1 = R_SYSTEM->RSTSR1;
        s_cause = CH_RESET_POWER;
        if (rstsr1 & R_SYSTEM_RSTSR1_IWDTRF_Msk)
        {
            s_cause = CH_RESET_WDT;
            /* R7FA6E2BB.h: "Writable only to clear the flag. Confirm the value is 1 and then write 0."
             * The other flags are written back as read: writing 1 to them has no effect. */
            R_SYSTEM->RSTSR1 = (uint16_t) (rstsr1 & (uint16_t) ~R_SYSTEM_RSTSR1_IWDTRF_Msk);
        }
        s_cause_read = 1;
    }
    return s_cause;
}

void bio_wdt_refresh(void)
{
#if WDT_AUTO_START
    if (s_wdt_open)
    {
        (void) R_IWDT_Refresh(&g_iwdt_ctrl);
    }
#endif
}

uint8_t bio_wdt_running(void)
{
    return s_wdt_open;
}
