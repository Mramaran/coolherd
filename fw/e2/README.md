# fw/e2: generating the FSP bare-metal project (Task 8 Step 1, about 15 minutes)

Who: a person, once, in e² studio 2026-10.1 with FSP 6.6.0. Nothing here has been run; every name below was read from the installed packs, not from a running configurator. If the screen shows anything different from what is written here, **stop and tell the controller**. Do not pick a similar-looking option.

Where each name comes from (the "pack" column): `P:<tag>:L<n>` means line `n` of the member file in the table. Read a line with

    unzip -p ~/.local/share/renesas/e2_studio/internal/projectgen/ra/packs/<pack file> '<member>' | sed -n '<n>p'

| tag | pack file | member |
|---|---|---|
| UART | Renesas.RA.6.6.0.pack | `.module_descriptions/Renesas##HAL Drivers##all##r_sci_uart####6.6.0.xml` |
| SCII2C | Renesas.RA.6.6.0.pack | `.module_descriptions/Renesas##HAL Drivers##all##r_sci_i2c####6.6.0.xml` |
| IICM | Renesas.RA.6.6.0.pack | `.module_descriptions/Renesas##HAL Drivers##all##r_iic_master####6.6.0.xml` |
| HS | Renesas.RA.6.6.0.pack | `.module_descriptions/Renesas##Middleware##all##rm_hs400x####6.6.0.xml` |
| CI2C | Renesas.RA.6.6.0.pack | `.module_descriptions/Renesas##Middleware##all##rm_comms_i2c####6.6.0.xml` |
| FLASH | Renesas.RA.6.6.0.pack | `.module_descriptions/Renesas##HAL Drivers##all##r_flash_hp####6.6.0.xml` |
| AGT | Renesas.RA.6.6.0.pack | `.module_descriptions/Renesas##HAL Drivers##all##r_agt####6.6.0.xml` |
| GPT | Renesas.RA.6.6.0.pack | `.module_descriptions/Renesas##HAL Drivers##all##r_gpt####6.6.0.xml` |
| IWDT | Renesas.RA.6.6.0.pack | `.module_descriptions/Renesas##HAL Drivers##all##r_iwdt####6.6.0.xml` |
| COMMON | Renesas.RA.6.6.0.pack | `.module_descriptions/Renesas##Common##all##fsp_common####6.6.0.xml` |
| TPL | Renesas.RA.6.6.0.pack | `.templates/baremetal_minimal/baremetal_minimal.pdpt` |
| MCUFSP | Renesas.RA_mcu_ra6e2.6.6.0.pack | `.module_descriptions/Renesas##BSP##ra6e2##fsp####6.6.0.xml` |
| MCULNK | Renesas.RA_mcu_ra6e2.6.6.0.pack | `.module_descriptions/Renesas##BSP##ra6e2##linker####6.6.0.xml` |
| MCUDEV | Renesas.RA_mcu_ra6e2.6.6.0.pack | `.module_descriptions/Renesas##BSP##ra6e2##device##R7FA6E2BB3CFM##6.6.0.xml` |
| MCUPIN | Renesas.RA_mcu_ra6e2.6.6.0.pack | `.mcu/.pinmapping/PinCfgR7FA6E2xxxxFM.xml` |
| BGKCFG | Renesas.RA_board_ra6e2_bgk.6.6.0.pack | `.module_descriptions/Renesas##BSP##Board##ra6e2_bgk####6.6.0##configuration.xml` |
| BGK | Renesas.RA_board_ra6e2_bgk.6.6.0.pack | `.module_descriptions/Renesas##BSP##Board##ra6e2_bgk####6.6.0.xml` |

Not in the packs, so taken from the task brief or from how e² studio normally looks (marked **[UI]** below): the wizard screens, the words "New Stack", "Stacks", "BSP", "Clocks", "Pins" tab names, and the Properties view. If a **[UI]** word is not what you see, say so; it does not change any value.

---

## 0. Before you start

1. The e² workspace must be **outside** the repository (for example `~/e2studio_workspace`). Do not create it inside the repo.
2. The project location must be **exactly `fw/e2` inside the repository** (`<repo>/fw/e2`). This folder already holds this README.md; that is expected.
3. Write nothing into `fw/e2` by hand except what step 9 says.

## 1. New project **[UI]**

File > New > RA C/C++ Project (the brief calls it "new RA C project"). On the wizard screens:

| Setting | Value | Source |
|---|---|---|
| Project name | `coolherd_fsp` (any name; it does not matter) | your choice |
| Use default location | **unchecked**; Location = `<repo>/fw/e2` | brief |
| Board | `BGK-RA6E2` (shown as `RA6 > RA6E2 > BGK-RA6E2`) | P:BGK:L6 |
| Device | `R7FA6E2BB3CFM` (filled in by the board) | P:BGK:L6 |
| FSP version | 6.6.0 | brief |
| Language | C | brief |
| Toolchain | GCC (the GNU Arm Embedded entry) | brief |
| RTOS | `No RTOS` (the template's id is `_none`) | brief; P:TPL:L13 |
| Template | `Bare Metal - Minimal` | P:TPL:L9 |
| Debugger | leave as offered (not used) | |

After Finish, check in the file browser that `<repo>/fw/e2/configuration.xml` exists **directly** in `fw/e2` and not in a sub-folder such as `fw/e2/coolherd_fsp/`. If it is in a sub-folder: stop, tell the controller.

The configurator opens on `configuration.xml`. Tabs: Summary, BSP, Clocks, Pins, Interrupts, Event Links, Stacks, Components **[UI]**.

Priorities used below (UART 2, I2C 3, tick timer 4) are the controller's choice, not taken from a pack; the only pack rule is that a driver with a callback needs a priority that is not Disabled (P:AGT:L33). Every "Priority" list offers `Priority 0 (highest)` to `Priority 15` (P:MCUFSP:L415-431).

## 2. Stacks tab: UART on SCI9, `g_uart_wifi`

Stacks tab > **HAL/Common** thread > **New Stack** > **Connectivity > UART (r_sci_uart)** (P:UART:L45; module id `module.driver.uart_on_sci_uart`; the pack text puts the instance name inside the label, the menu shows it as "UART (r_sci_uart)"). Select the new block, then in Properties:

| Property (as shown) | Set to | Pack |
|---|---|---|
| General\|Name | `g_uart_wifi` (default is `g_uart0`) | P:UART:L148 |
| General\|Channel | `9` (default 0; the device has SCI 0 and 9 only: P:MCUDEV:L179-180) | P:UART:L153 |
| General\|Data Bits | `8bits` (default) | P:UART:L161-162 |
| General\|Parity | `None` (default) | P:UART:L166-167 |
| General\|Stop Bits | `1bit` (default) | P:UART:L171-172 |
| Baud\|Baud Rate | `115200` (default) | P:UART:L175 |
| Interrupts\|Callback | `uart_callback` (default `NULL`) | P:UART:L492 |
| Interrupts\|Receive Interrupt Priority | `Priority 2` | P:UART:L495 |
| Interrupts\|Transmit Data Empty Interrupt Priority | `Priority 2` | P:UART:L499 |
| Interrupts\|Transmit End Interrupt Priority | `Priority 2` | P:UART:L503 |
| Interrupts\|Error Interrupt Priority | `Priority 2` | P:UART:L507 |

"Receive, transmit and error interrupts enabled" is satisfied by setting the four priorities: these four lists have no "Disabled" entry (they use the "mandatory" list, P:MCUFSP:L415). Leave everything else at its default (FIFO, DTC, flow control, RS-485, IrDA, baud modulation, noise filter).

Pins: the board pack already puts P109 on SCI9 TXD and P110 on SCI9 RXD and sets SCI9 to asynchronous UART (P:BGKCFG:L102-105, L143-145). Do not change them. Check that the Pins tab shows no red conflict for P109/P110 once Channel is 9.

## 3. Stacks tab: HS4001 sensor on the I2C driver for P100/P101

Order matters because each block asks for the one below it.

3a. In the same HAL/Common thread: **New Stack > Sensor > HS400X Temperature/Humidity Sensor (rm_hs400x) [Deprecated]** (P:HS:L32; module id `module.driver.hs400x_on_hs400x`). The "[Deprecated]" word is part of the real name and is expected. If this entry is missing: stop, tell the controller.

| Property | Set to | Pack |
|---|---|---|
| Name | leave as generated (`g_hs400x_sensor0`) | P:HS:L56 |
| Temperature Resolution | `14-bit` (default; the design's integer formula assumes 14-bit raw) | P:HS:L59, L63 |
| Humidity Resolution | `14-bit` (default) | P:HS:L65, L69 |
| Comms I2C Callback | leave as generated (`hs400x_comms_i2c_callback`) | P:HS:L78 |
| Common: Measurement Type | `No-Hold Measurement` (default; the design starts a reading every 2 s and reads it later) | P:HS:L9-11 |
| Common: Data type | `Both humidity and temperature` (default) | P:HS:L14-15 |

3b. Select the sensor block. Its slot **Requires I2C Communications Device** (P:HS:L46) offers **New > Connectivity > I2C Communication Device (rm_comms_i2c)** (P:CI2C:L177). Add it. The sensor block overrides this device's Slave Address to `0x54`, Address Mode to `7-Bit` and its callback (P:HS:L47-50). Check in Properties that **Slave Address = 0x54** and **Address Mode = 7-Bit** (P:CI2C:L200, L203-204). Leave Name (`g_comms_i2c_device0`) and the callback as generated.

3c. The device's slot **I2C Shared Bus** (P:CI2C:L190) offers **New > Connectivity > I2C Shared Bus (rm_comms_i2c)** (P:CI2C:L24). Add it.

| Property (bus) | Set to | Pack |
|---|---|---|
| Name | leave as generated (`g_comms_i2c_bus0`) | P:CI2C:L55 |
| Channel | `0` (SCI0; default 0) | P:CI2C:L69 |
| Rate | `Standard` (default; my choice, 100 kHz) | P:CI2C:L70-71 |
| Semaphore for Blocking (RTOS only), Recursive Mutex for Bus (RTOS only), Bus Timeout | leave at default; the code behind them is compiled only when an RTOS is selected (P:CI2C:L78-100 `#if BSP_CFG_RTOS`) | P:CI2C:L61, L65, L58 |

3d. The bus's slot **I2C Communications Peripheral** (P:CI2C:L43) lists every driver that provides `interface.driver.i2c_master`: `r_sci_i2c`, `r_iic_master`, `r_sau_i2c`, `r_iic_b_master`, `r_iica_master`, `r_sci_b_i2c` (files with that `provides` line in the RA pack). **Choose New > Connectivity > I2C Master (r_sci_i2c)** (P:SCII2C:L31; module id `module.driver.i2c_on_sci_i2c`).

Why this one: the board pack puts SCI0 in "simple I2C" mode with P100 on RXD0 (SCL) and P101 on TXD0 (SDA), both N-channel open-drain (P:BGKCFG:L86-91, L140-142). The other candidate that can reach these pins, `r_iic_master`, would use the I3C/IIC alternate function of the same two pins (P:MCUPIN:L1240, L1405) and would fight the board pack's SCI0 setting. Check H1 on the board still decides which peripheral really works (design section 2, fact 2).

If the configurator offers **only** `r_iic_master` (or anything other than `r_sci_i2c`) on that slot: **stop and tell the controller. Do not switch the pins to IIC yourself.**

| Property (r_sci_i2c) | Set to | Pack |
|---|---|---|
| Name | leave as generated | P:SCII2C:L109 |
| Channel | `0` | P:SCII2C:L113 |
| Rate | `Standard` | P:SCII2C:L127-128 |
| Callback | forced to `rm_comms_i2c_callback` by the bus; check it reads that | P:CI2C:L44-45 |
| Interrupt Priority Level | `Priority 3` | P:SCII2C:L267 |
| RX Interrupt Priority Level | leave `Disabled` (used only with DTC) | P:SCII2C:L272 |

**Set Channel and Rate on both the bus and the r_sci_i2c block and check they agree.** The bus forwards its channel and rate to a property named `module.driver.i2c_master.channel` / `.rate` (P:CI2C:L46-47); `r_sci_i2c` does not define that name (it uses `module.driver.i2c.channel`, P:SCII2C:L113), so the value may not propagate.

## 4. Stacks tab: flash, `g_flash`

**New Stack > Storage > Flash (r_flash_hp)** (P:FLASH:L31; module id `module.driver.flash_on_flash_hp`).

| Property | Set to | Pack |
|---|---|---|
| General: Name | `g_flash` (default `g_flash0`) | P:FLASH:L62 |
| Common: Code Flash Programming Enable | `Disabled` (default) | P:FLASH:L9-12 |
| Common: Data Flash Programming Enable | `Enabled` (default) | P:FLASH:L13-15 |
| Data Flash Background Operation | `Disabled` (default is Enabled: change it) | P:FLASH:L65-67 |
| Callback | `NULL` (default; needed only with background operation) | P:FLASH:L69 |
| Flash Ready / Flash Error Interrupt Priority | leave `Disabled`; allowed when background operation is off (P:FLASH:L38-41) | P:FLASH:L75, L79 |

## 5. Stacks tab: 100 ms tick timer, `g_tick_timer`

Recommendation: **AGT**, `Timers > Timer, Low-Power (r_agt)`. Reasons, all from the packs: RA6E2 has AGT channels 0 and 1 (P:MCUDEV:L54-56) and the only counter width offered is AGTW 32-bit (P:MCUFSP:L1064-1066), so 100 ms needs no divider arithmetic; its period can be typed in milliseconds (P:AGT:L325-330); and it has one interrupt (underflow) and one callback, where GPT has eight interrupt priorities and six compare-match blocks to leave alone (P:GPT:L534-1017). The pins P100/P101 also carry AGT0 functions, but the AGT module claims no pin (P:AGT:L386-387, `peripheral` entries with no `pin`), so nothing conflicts.

**New Stack > Timers > Timer, Low-Power (r_agt)** (P:AGT:L31; module id `module.driver.timer_on_agt`).

| Property | Set to | Pack |
|---|---|---|
| General\|Name | `g_tick_timer` (default `g_timer0`) | P:AGT:L165 |
| General\|Counter Bit Width | `AGTW 32-bit` (the only entry) | P:AGT:L168; P:MCUFSP:L1065 |
| General\|Channel | `0` (default; 1 is also valid) | P:AGT:L181 |
| General\|Mode | `Periodic` (default) | P:AGT:L187-188 |
| General\|Period | `100` | P:AGT:L192 |
| General\|Period Unit | `Milliseconds` | P:AGT:L325, L329 |
| General\|Count Source | `PCLKB` (default) | P:AGT:L338; P:MCUFSP:L1056 |
| Interrupts\|Callback | `tick_callback` | P:AGT:L378 |
| Interrupts\|Underflow Interrupt Priority | `Priority 4` | P:AGT:L382 |
| Output (AGTOA, AGTOB, AGTO), Input (measurement, filter, enable pin, trigger edge) | leave defaults (Disabled / Measure Disabled / No Filter / Enable Pin Not Used / Rising) | P:AGT:L341-376 |

The Common settings of this driver (Pin Output Support, Pin Input Support) stay `Disabled` (P:AGT:L9-16).

The configurator reports "Requires Underflow Interrupt (INT) enabled" if the callback is set and the priority is Disabled (P:AGT:L32-34): setting Priority 4 clears it.

If the configurator offers neither AGT nor GPT with an overflow/underflow callback: stop, tell the controller. If AGT is missing but `Timers > Timer, General PWM (r_gpt)` is offered (P:GPT:L38), do not switch without asking; the controller will give the GPT values (Mode `Periodic`, `Period Unit` Milliseconds, `Interrupts|Overflow/Crest Interrupt Priority`, P:GPT:L405, L837, L987).

## 6. Stacks tab: watchdog, `g_iwdt`

**New Stack > Monitoring > Independent Watchdog (r_iwdt)** (P:IWDT:L25; module id `module.driver.watchdog_on_iwdt`).

| Property | Set to | Pack |
|---|---|---|
| Name | `g_iwdt` (default `g_wdt0`) | P:IWDT:L46 |
| NMI callback | `NULL` (default) | P:IWDT:L68 |
| Timeout, Clock Division Ratio, Window Start Position, Window End Position, Reset Control, Stop Control | these six show **"Not available for selected MCU"** on the RA6E2 and cannot be edited here. That is correct, not an error; the real values go on the BSP tab in step 7 | P:IWDT:L50-67; P:MCUFSP:L1159-1176 |

The module is marked with an error "OFS0 settings must be enabled" unless the BSP tab's OFS0 setting is Enabled (P:IWDT:L35-37). It is Enabled by default; step 7 keeps it that way.

## 7. BSP tab (the BSP tab > Properties view **[UI]**)

7a. **RA Common** (P:COMMON:L182):

| Property | Set to | Pack |
|---|---|---|
| Main stack size (bytes) | `0x1000` (default `0x400`) | P:COMMON:L4 |
| Heap size (bytes) | `0` (default; no driver in this stack list asks for a heap: the modules in steps 2 to 6 contain no heap constraint) | P:COMMON:L8 |

Leave the rest of RA Common as the board pack set it (main oscillator not populated, subclock populated: P:BGKCFG:L5-8). Leave `Clocks|HOCO FLL Function` at `Disabled` (P:MCUFSP:L74-76).

7b. **IWDT in OFS0.** Open `OFS Registers > OFS0 (Option Function Select Register 0 Secure) Settings`. The property names below are the full pack strings from P:MCULNK. Keep the OFS0 setting itself `Enabled` (default, P:MCULNK:L4-6), then under `... > Independent WDT`:

| Property | Set to | Pack |
|---|---|---|
| Start Mode | `IWDT is automatically activated after a reset (Autostart mode)` (default is "IWDT is stopped after a reset": change it) | P:MCULNK:L8-10 |
| Timeout Period | `2048 cycles` (already the default) | P:MCULNK:L12, L16 |
| Dedicated Clock Frequency Divisor | `256` (default is 128: change it) | P:MCULNK:L18, L24 |
| Window End Position | leave default ` 0% (no window end position)` | P:MCULNK:L26, L30 |
| Window Start Position | leave default `100% (no window start position)` | P:MCULNK:L32, L36 |
| Reset Interrupt Request Select | `Reset is enabled` (default) | P:MCULNK:L38-40 |
| Stop Control | leave at the default, `Stop counting when in Sleep,Snooze modec, or Software Standby` (the pack's own spelling) | P:MCULNK:L42-44 |

Leave the plain `WDT` group below it (start mode "Stop WDT after a reset (register-start mode)", P:MCULNK:L46-48) and every other `OFS Registers` group (OSIS, OFS1_SEC, BPS_SEC, PBPS_SEC) at their defaults.

**These values enter only the OFS0 word. The OFS0 word is not flashed before Task 14**, so nothing you set in this step changes how the board behaves until then.

Expected result, derived by hand from the pack's formula (P:MCULNK:L196-200), not by running anything: the generated `BSP_CFG_OPTION_SETTING_OFS0` evaluates to `0xFFFFFF5D` (IWDT part `0xA001FF5D`, WDT part `0x5FFE0000`). 2048 counts at divisor 256 on the 15 kHz IWDT clock is the "about 35 s" of design 4.8. The controller checks the generated header in Step 2; you only need to leave the values as above.

## 8. Clocks tab and Pins tab

**Clocks tab.** Set the **HOCO** box to **`HOCO 20MHz`** (P:MCUFSP:L1321-1323; macro `BSP_CFG_HOCO_FREQUENCY` = `(2)`). 20 MHz is the value read from the board's OFS1_SEC (docs/results/2026-12-plan3-bringup.md, section B0: field value 2 = 20 MHz); it is also the pack default (P:MCUFSP:L1319) and the board pack keeps it (P:BGKCFG:L12-13: XTAL node 20 MHz, **PLL source = HOCO**). So there is normally nothing to change; **check it and do not touch the other clock boxes**. The image is not flashed with its option words yet, so the HOCO frequency of the project must equal the board's, or every clock and the UART rate would be off. If the box shows 16 or 18 MHz: set 20 MHz and tell the controller.

Cross-check, derived from P:MCULNK:L235-237 with the defaults and HOCO = 2: the generated OFS1_SEC word is `0xFFFFFDFF`, equal to the word read from the board in B0.

**Pins tab.** The board pack loads the pin configuration `BGK_RA6E2.pincfg` as the active one (P:BGKCFG:L53). It already contains, and you only check, in the Pins tab:

| Pin | Required state | Where the board pack sets it |
|---|---|---|
| P104 (LED1) | Mode `Output mode (Initial Low)` | P:BGKCFG:L92-93 |
| P112 (LED2) | Mode `Output mode (Initial Low)` | P:BGKCFG:L108-109 |
| P005 (module reset line, board name PMOD1_RESET) | Mode `Output mode (Initial High)`; **leave exactly as the board pack sets it**. The DA16600 reset pin is not confirmed (check M1 failed), so software will not use P005 | P:BGKCFG:L74-75 |
| P109 / P110 | SCI9 TXD9 / RXD9, peripheral mode | P:BGKCFG:L102-105 |
| P100 / P101 | SCI0 RXD0 / TXD0, peripheral mode, N-channel open-drain | P:BGKCFG:L86-91 |

The one pin the board pack does **not** configure is **P304 (S1, active low, external pull-up)**: in the Pins tab open **Ports > P3 > P304**, set **Mode = `Input mode`** (P:MCUPIN:L4807) and leave **Pull up/down = `None`** (P:MCUPIN:L4847-4848; the board has its own pull-up). The pin exists on this package (P:MCUPIN:L45, package pin 28).

Any red or yellow conflict marker in the Pins tab: stop, tell the controller.

## 9. The three callbacks (only so that the e² studio build links)

`ra_gen/hal_data.c` points at `uart_callback`, `tick_callback` and `hs400x_comms_i2c_callback` (generated as `.p_callback = ...` / `.p_comms_callback = ...`: P:UART:L609; P:AGT:L450; P:HS:L112), and defines none of them. The project that goes into the repository must therefore carry empty definitions, or the one build in the last line stops at the linker. Do this after the first Generate Project Content (they include `hal_data.h`).

Open `src/hal_entry.c`. This is not in the packs, **TO CONFIRM**: the pack ships a `src/hal_entry.c` only for the Blinky templates, so the Minimal template may or may not generate one.
- If the file exists with an empty `hal_entry`: keep that function and add only the three callbacks below.
- If the file does not exist: create `src/hal_entry.c` with all four functions.

```c
#include "hal_data.h"

void hal_entry(void)
{
    for (;;) {
    }
}

void uart_callback(uart_callback_args_t * p_args)
{
    (void) p_args;
}

void tick_callback(timer_callback_args_t * p_args)
{
    (void) p_args;
}

void hs400x_comms_i2c_callback(rm_hs400x_callback_args_t * p_args)
{
    (void) p_args;
}
```

The prototypes are those printed in the module headers (P:AGT:L426; P:HS:L93; P:UART:L557). `fw/Makefile` will not compile this file; `fw/port/main_loop.c` provides the real `hal_entry` later.

## 10. Stop rules

Stop and tell the controller, do not improvise, if: a module in steps 2 to 6 is missing from the New Stack menu; an option named above is not offered; a property has a value not listed above and is not marked "default"; the configurator shows an error you cannot clear by setting only the values listed; the project ended up in a sub-folder of `fw/e2`; e² studio refuses to use a folder that already contains this README.

## 11. After the build: what to send back

Files that must exist after Generate: `fw/e2/ra_gen/hal_data.c` (names `g_uart_wifi`, `g_flash`, `g_tick_timer`, `g_iwdt`, the sensor instances), `fw/e2/ra_cfg/fsp_cfg/bsp/bsp_mcu_ofs_cfg.h`, `fw/e2/script/fsp.ld`, `fw/e2/script/memory_regions.ld`. You do not need to check them; the controller does in Step 2.

**TO CONFIRM (build log format).** e² studio may print the compiler and linker calls as `arm-none-eabi-gcc @"Debug/....args"` instead of writing every flag into the console. If the Build Console shows `@...args` lines instead of flags, still save the console as below and tell the controller; the flags are then in the `.args` files next to the object files in the build output folder, and the controller will ask for them.

Then Generate Project Content, build once in e² studio, and save the Build Console output (the full compiler and linker command lines) to fw/e2/build_log.txt
