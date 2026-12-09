#!/usr/bin/env bash
# Read-only backup of the BGK-RA6E2 board (check B0): code flash, data flash, option words.
# Reads twice (a/, b/), compares, writes SHA256SUMS. Nothing is ever written to the board:
# the J-Link command file may only contain connect, h, savebin, mem32, sleep, exit, and this
# script greps its own generated file for write-type commands before it calls JLinkExe.
# It halts the core (the command file's `h`) and never resumes it, so the firmware stays stopped afterwards:
# unplug and re-plug the board after a backup (which also restarts the IWDT, see fw/README.md).
set -euo pipefail
cd "$(dirname "$0")/../.."

DATE=${BACKUP_DATE:-$(date +%F)}
OUT=build/board_backup/$DATE
CODE_SIZE=262144   # 0x40000, design section 2
DATA_SIZE=4096     # 0x1000
# name address words (design section 2)
OPTS=("OFS0 0x0100A100 1" "OSIS 0x0100A120 4" "OFS1_SEC 0x0100A200 1" "BPS_SEC 0x0100A240 1" "PBPS_SEC 0x0100A260 1")

if [ -e "$OUT" ]; then
    echo "refusing to overwrite existing backup $OUT" >&2
    exit 1
fi
mkdir -p "$OUT/a" "$OUT/b"

read_once() {  # $1 = directory
    local d=$1 cmd=$1/read.jlink
    {
        echo "connect"
        echo "h"
        echo ""
        echo ""
        echo ""
        echo "savebin $d/code.bin 0x0 0x40000"
        echo "savebin $d/data.bin 0x08000000 0x1000"
        local o
        for o in "${OPTS[@]}"; do
            set -- $o
            echo "mem32 $2 $3"
        done
        echo "exit"
    } > "$cmd"

    if grep -Eiw 'loadfile|loadbin|erase|w1|w2|w4|wreg|r|setpc|g|unlock|restore|exec' "$cmd" >/dev/null; then
        echo "forbidden command in $cmd, aborting before JLinkExe" >&2
        exit 2
    fi
    if grep -Evx '(connect|h|)|savebin .*|mem32 .*|sleep .*|exit' "$cmd" >/dev/null; then
        echo "unexpected line in $cmd, aborting before JLinkExe" >&2
        exit 2
    fi

    JLinkExe -NoGui 1 -device R7FA6E2BB -if SWD -speed 4000 -autoconnect 1 \
        -CommandFile "$cmd" > "$d/jlink.log" 2>&1 || true
}

# Write option_words.txt ("<name> <address> <hex words>") from one read's log.
parse_opts() {  # $1 = directory
    python3 -I - "$1/jlink.log" "$1/option_words.txt" "${OPTS[@]}" <<'PY'
import re, sys
log, out, *opts = sys.argv[1:]
words = {}
for line in open(log, errors="replace"):
    m = re.match(r"\s*([0-9A-Fa-f]{8}) = ((?:[0-9A-Fa-f]{8}\s*)+)", line)
    if m:
        a = int(m.group(1), 16)
        for i, w in enumerate(m.group(2).split()):
            words[a + 4 * i] = w.upper()
res = []
for o in opts:
    name, addr, n = o.split()
    a, n = int(addr, 16), int(n)
    got = [words.get(a + 4 * i) for i in range(n)]
    if None in got:
        sys.exit(f"option word {name} missing from {log}")
    res.append(f"{name} {addr} {' '.join(got)}")
open(out, "w").write("\n".join(res) + "\n")
PY
}

read_once "$OUT/a"
read_once "$OUT/b"

fail=0
for d in a b; do
    cs=$(stat -c %s "$OUT/$d/code.bin" 2>/dev/null || echo missing)
    ds=$(stat -c %s "$OUT/$d/data.bin" 2>/dev/null || echo missing)
    echo "$d: code.bin $cs bytes, data.bin $ds bytes"
    [ "$cs" = "$CODE_SIZE" ] || { echo "$d/code.bin size is not $CODE_SIZE" >&2; fail=1; }
    [ "$ds" = "$DATA_SIZE" ] || { echo "$d/data.bin size is not $DATA_SIZE" >&2; fail=1; }
    parse_opts "$OUT/$d" || fail=1
done
[ "$fail" = 0 ] || { echo "BLOCKED: sizes or option words not as expected; see $OUT/*/jlink.log" >&2; exit 3; }

if cmp -s "$OUT/a/code.bin" "$OUT/b/code.bin"; then echo "code.bin: both reads identical"
else echo "code.bin: READS DIFFER" >&2; fail=1; fi
if cmp -s "$OUT/a/option_words.txt" "$OUT/b/option_words.txt"; then echo "option words: both reads identical"
else echo "option words: READS DIFFER" >&2; fail=1; fi
if cmp -s "$OUT/a/data.bin" "$OUT/b/data.bin"; then echo "data.bin: both reads identical"
else echo "data.bin: reads differ (noted, not a failure: erased data flash does not read as a fixed value)"; fi
[ "$fail" = 0 ] || { echo "BLOCKED: reads disagree in code flash or option words" >&2; exit 4; }

cp "$OUT/a/code.bin" "$OUT/code.bin"
cp "$OUT/a/data.bin" "$OUT/data.bin"
cp "$OUT/a/option_words.txt" "$OUT/option_words.txt"
( cd "$OUT" && sha256sum code.bin data.bin option_words.txt a/code.bin a/data.bin b/code.bin b/data.bin a/option_words.txt b/option_words.txt a/jlink.log b/jlink.log > SHA256SUMS )
echo "backup written to $OUT"
cat "$OUT/option_words.txt"
