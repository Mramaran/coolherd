# Drive LED1 (P104) and LED2 (P112) from the debugger. Run:
#   openocd -f ra6e2_swd.cfg -f led_test.tcl
#
# Safe because: the factory demo already configures P104 and P112 as GPIO
# outputs (confirmed with pin_scan.tcl), so this only changes their output
# level. Writes go to the port's set/reset register only; no flash, option
# bytes or pin-function registers are touched. Unplugging the board undoes it.
#
# The core is halted first so the running firmware cannot fight the writes.
# It stays halted afterwards; unplug/replug to restart the firmware.
#
# Register facts from renesas/fsp R7FA6E2BB.h (master, read 2026-12-04):
#   R_PORT1 = 0x40080020; PCNTR1 (+0x0): PDR [15:0], PODR [31:16]
#   PCNTR3 (+0x8, write-only): POSR [15:0] sets, PORR [31:16] clears
# LED pins: P104 = LED1, P112 = LED2 (design doc, matched by factory pin
# config). Active-high is assumed: watch the board to confirm.

init
poll off

set PCNTR1 0x40080020
set PCNTR3 0x40080028
set LED1   [expr {1 << 4}]
set LED2   [expr {1 << 12}]

proc on  {mask} { global PCNTR3; write_memory $PCNTR3 32 [list $mask] }
proc off {mask} { global PCNTR3; write_memory $PCNTR3 32 [list [expr {$mask << 16}]] }
proc show {label} {
    global PCNTR1
    set v [lindex [read_memory $PCNTR1 32 1] 0]
    echo [format "%-22s P104=%d P112=%d  (PDR=0x%04X PODR=0x%04X)" $label \
        [expr {($v >> 20) & 1}] [expr {($v >> 28) & 1}] [expr {$v & 0xFFFF}] [expr {($v >> 16) & 0xFFFF}]]
}

# Refuse to run unless both pins are already GPIO outputs (PMR=0, PDR=1).
foreach {name addr} {P104 0x40080850 P112 0x40080870} {
    set pfs [lindex [read_memory $addr 32 1] 0]
    if {(($pfs >> 16) & 1) != 0 || (($pfs >> 2) & 1) != 1} {
        echo [format "ABORT: %s PmnPFS=0x%08X is not a GPIO output; nothing written" $name $pfs]
        shutdown
        return
    }
}

halt
show "start"

echo ">>> LED1 on (2 s)"
on $LED1;  show "LED1 on";  sleep 2000
off $LED1; show "LED1 off"; sleep 500

echo ">>> LED2 on (2 s)"
on $LED2;  show "LED2 on";  sleep 2000
off $LED2; show "LED2 off"; sleep 500

echo ">>> alternate blink x5"
for {set i 0} {$i < 5} {incr i} {
    on $LED1; off $LED2; sleep 300
    off $LED1; on $LED2; sleep 300
}
off [expr {$LED1 | $LED2}]

echo ">>> both on (2 s), then off"
on [expr {$LED1 | $LED2}]; show "both on"; sleep 2000
off [expr {$LED1 | $LED2}]; show "end (both off)"

echo "=== Done. Core left halted; unplug/replug to restart the factory demo. ==="
shutdown
