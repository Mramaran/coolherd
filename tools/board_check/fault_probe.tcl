# Read-only fault diagnosis. Run:
#   openocd -f ra6e2_swd.cfg -f fault_probe.tcl
# Reads the architectural fault-status registers; reads core registers only if
# the core is already halted. Never halts, resets, resumes or writes.

init

proc word {addr} { return [lindex [read_memory $addr 32 1] 0] }
proc hex {v} { return [format 0x%08X $v] }

set dhcsr [word 0xE000EDF0]
echo "DHCSR = [hex $dhcsr]  halted=[expr {($dhcsr>>17)&1}] lockup=[expr {($dhcsr>>19)&1}]"

echo "=== Fault status (ARMv8-M SCB) ==="
set cfsr [word 0xE000ED28]
echo "VTOR  = [hex [word 0xE000ED08]]"
echo "CFSR  = [hex $cfsr]  MMFSR=[format 0x%02X [expr {$cfsr & 0xFF}]] BFSR=[format 0x%02X [expr {($cfsr>>8) & 0xFF}]] UFSR=[format 0x%04X [expr {($cfsr>>16) & 0xFFFF}]]"
echo "HFSR  = [hex [word 0xE000ED2C]]"
echo "DFSR  = [hex [word 0xE000ED30]]"
echo "MMFAR = [hex [word 0xE000ED34]]"
echo "BFAR  = [hex [word 0xE000ED38]]"
echo "SFSR  = [hex [word 0xE000EDE4]]"
echo "SFAR  = [hex [word 0xE000EDE8]]"

if {(($dhcsr >> 17) & 1) == 1} {
    echo "=== Core registers (core already halted) ==="
    foreach r {pc lr sp xPSR msp psp control} {
        catch {reg $r}
    }
} else {
    echo "Core is not halted: core registers skipped (would require a halt)"
}

echo "=== Done: nothing was halted, resumed or written ==="
shutdown
