#!/usr/bin/env bash
# Build, load into SRAM, run, and read back the HS4001 test result.
# Flash is never written: unplug/replug the board to return to the flash image.
set -euo pipefail
cd "$(dirname "$0")"
make -s

ENTRY=$(arm-none-eabi-nm build/hs4001.elf | awk '$3=="_start"{print $1}')
STACK=$(arm-none-eabi-nm build/hs4001.elf | awk '$3=="__stack_top__"{print $1}')
WAIT_MS=${WAIT_MS:-6000}

cat > build/run.jlink <<EOF
connect
r
h
mem16 0x40083204 1
sleep 300
mem16 0x40083204 1
loadbin build/hs4001.bin 0x20000000
wreg MSP 0x$STACK
wreg XPSR 0x01000000
SetPC 0x$ENTRY
g
sleep $WAIT_MS
mem32 0x20000000 23
sleep 3000
mem32 0x20000000 23
exit
EOF

JLinkExe -NoGui 1 -device R7FA6E2BB -if SWD -speed 4000 -autoconnect 1 \
    -CommandFile build/run.jlink > build/run.log 2>&1 || true
python3 -I decode.py build/run.log
