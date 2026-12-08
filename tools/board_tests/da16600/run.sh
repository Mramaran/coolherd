#!/usr/bin/env bash
# Build, load into SRAM, run, and read back the DA16600 test result.
# Flash is never written: unplug/replug the board to return to the flash image.
set -euo pipefail
cd "$(dirname "$0")"
make -s

ENTRY=$(arm-none-eabi-nm build/da16600.elf | awk '$3=="_start"{print $1}')
STACK=$(arm-none-eabi-nm build/da16600.elf | awk '$3=="__stack_top__"{print $1}')
WAIT_MS=${WAIT_MS:-30000}

cat > build/run.jlink <<EOF
connect
r
h



loadbin build/da16600.bin 0x20000000
wreg MSP 0x$STACK
wreg XPSR 0x01000000
SetPC 0x$ENTRY
g
sleep $WAIT_MS
mem32 0x20000000 307
sleep 3000
mem32 0x20000000 307
exit
EOF

JLinkExe -NoGui 1 -device R7FA6E2BB -if SWD -speed 4000 -autoconnect 1 \
    -CommandFile build/run.jlink > build/run.log 2>&1 || true
python3 -I decode.py build/run.log
