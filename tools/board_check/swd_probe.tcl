# Read-only, non-intrusive SWD probe. Run:
#   openocd -f ra6e2_swd.cfg -f swd_probe.tcl
# Never halts, resets, or writes memory, flash or option bytes.
# "Is it running" uses DHCSR.S_RETIRE_ST and DWT_PCSR, which the debugger can
# read while the core keeps executing.

init

proc word {addr} { return [lindex [read_memory $addr 32 1] 0] }
proc hex {v} { return [format 0x%08X $v] }

echo "=== Debug port ==="
echo "DPIDR = [hex [ra6e2.dap dpreg 0]]"

echo "=== Core identity (architectural registers) ==="
set cpuid [word 0xE000ED00]
set impl  [expr {($cpuid >> 24) & 0xFF}]
set part  [expr {($cpuid >> 4) & 0xFFF}]
echo "CPUID = [hex $cpuid]  implementer=[format 0x%02X $impl] partno=[format 0x%03X $part]"
if {$impl == 0x41 && $part == 0xD21} {
    echo "  -> Arm Cortex-M33, as expected for RA6E2"
} else {
    echo "  -> NOT a Cortex-M33: check wiring / target"
}

echo "=== Core state (DHCSR, read twice 100 ms apart) ==="
set d1 [word 0xE000EDF0]
sleep 100
set d2 [word 0xE000EDF0]
foreach {name d} [list first $d1 second $d2] {
    echo "DHCSR $name = [hex $d]  halted=[expr {($d>>17)&1}] sleeping=[expr {($d>>18)&1}] lockup=[expr {($d>>19)&1}] retired_since_last_read=[expr {($d>>24)&1}] reset_since_last_read=[expr {($d>>25)&1}]"
}
if {(($d2 >> 24) & 1) == 1} {
    echo "  -> core executed instructions between reads: firmware is running"
} elseif {(($d2 >> 18) & 1) == 1} {
    echo "  -> core is in sleep (WFI/WFE): firmware likely idle-waiting"
} else {
    echo "  -> no instructions retired: core stopped or stuck"
}

echo "=== Code flash vector table ==="
set sp [word 0x00000000]
set rv [word 0x00000004]
echo "initial SP = [hex $sp]   reset handler = [hex $rv]"
if {$sp == 0xFFFFFFFF && $rv == 0xFFFFFFFF} {
    echo "  -> reads all-ones: probably no program (erased reads are undefined on RA, so not proof)"
} else {
    echo "  -> a program image is present"
}

echo "=== PC samples without halting (DWT_PCSR) ==="
set demcr [word 0xE000EDFC]
echo "DEMCR = [hex $demcr]  TRCENA=[expr {($demcr>>24)&1}]"
if {(($demcr >> 24) & 1) == 1} {
    for {set i 0} {$i < 5} {incr i} {
        echo "  PCSR = [hex [word 0xE000101C]]"
        sleep 100
    }
} else {
    echo "  TRCENA is 0, so DWT is off; skipped rather than writing DEMCR"
}

echo "=== Done: nothing was written. Note: if the core was in LOCKUP, OpenOCD's own"
echo "    poll halts it to clear the lockup; unplug/replug the board to restart it. ==="
shutdown
