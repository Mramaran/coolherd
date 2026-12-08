# Read-only pin configuration scan. Run:
#   openocd -f ra6e2_swd.cfg -f pin_scan.tcl
# Lists every pin whose PmnPFS shows GPIO output (PMR=0, PDR=1) or a
# peripheral function (PMR=1). Polling is turned off so OpenOCD cannot halt
# the core on its own. Nothing is written.
#
# Register facts from renesas/fsp R7FA6E2BB.h (master, read 2026-12-04):
#   R_PORTn = 0x40080000 + n*0x20; PCNTR1: PDR [15:0], PODR [31:16]
#   R_PFS   = 0x40080800; PORT[n].PIN[m].PmnPFS at + n*0x40 + m*4
#   PmnPFS bits: PODR 0, PIDR 1, PDR 2, PCR 4, NCODR 6, ISEL 14, ASEL 15,
#                PMR 16, PSEL [28:24]

init
poll off

proc hex {v} { return [format 0x%08X $v] }

echo "DHCSR = [hex [lindex [read_memory 0xE000EDF0 32 1] 0]]"
echo "pin    PmnPFS      mode           dir  out  in"
for {set port 0} {$port < 15} {incr port} {
    set words [read_memory [expr {0x40080800 + $port*0x40}] 32 16]
    for {set pin 0} {$pin < 16} {incr pin} {
        set v [lindex $words $pin]
        set pmr  [expr {($v >> 16) & 1}]
        set pdr  [expr {($v >> 2) & 1}]
        set podr [expr {$v & 1}]
        set pidr [expr {($v >> 1) & 1}]
        set psel [expr {($v >> 24) & 0x1F}]
        set name [format "P%d%02d" $port $pin]
        if {$pmr} {
            echo [format "%-6s %s  periph PSEL=%02d" $name [hex $v] $psel]
        } elseif {$pdr} {
            echo [format "%-6s %s  GPIO output    out  %d    %d" $name [hex $v] $podr $pidr]
        }
    }
}
echo "=== Done: nothing written ==="
shutdown
