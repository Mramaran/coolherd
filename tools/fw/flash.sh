#!/usr/bin/env bash
# The only way an image reaches the BGK-RA6E2 (design section 5.3). Prints the file, its size, SHA-256 and the
# ranges it writes; refuses anything outside code flash 0x00000000-0x0003FFFF unless --allow-ofs0, which then
# allows exactly 0x0100A100-0x0100A103 and shows that word beside the board's option words read live (read-only).
# A person must type yes at the terminal (/dev/tty): no pipe, script or agent can answer. On yes: J-Link
# loadfile, r, g; then the written ranges are read back with savebin and compared with the file's bytes.
# Exit 0 only when the read-back matches. Every generated J-Link command file is checked before JLinkExe runs.
# The input must be named *.srec (J-Link picks the file format from the extension). It is copied once into the
# temp dir as image.srec, and the SHA-256, the ranges, the extracted read-back reference and loadfile all use
# that copy, so the file that was shown is the file that is written.
#   usage: tools/fw/flash.sh <srec> [--allow-ofs0]
set -euo pipefail
cd "$(dirname "$0")/../.."

JLINK=(JLinkExe -NoGui 1 -device R7FA6E2BB -if SWD -speed 4000 -autoconnect 1)
BACKUP=build/board_backup/2026-12-08
RANGES=tools/fw/srec_ranges.py
# name address words (design section 2, as in backup.sh)
OPTS=("OFS0 0x0100A100 1" "OSIS 0x0100A120 4" "OFS1_SEC 0x0100A200 1" "BPS_SEC 0x0100A240 1" "PBPS_SEC 0x0100A260 1")

die() { echo "flash.sh: $*" >&2; exit "${CODE:-1}"; }

SREC= ALLOW_OFS0=0
for a in "$@"; do
    case $a in
        --allow-ofs0) ALLOW_OFS0=1 ;;
        -*) die "unknown option $a" ;;
        *) [ -z "$SREC" ] || die "only one file"; SREC=$a ;;
    esac
done
[ -n "$SREC" ] || die "usage: tools/fw/flash.sh <srec> [--allow-ofs0]"
[ -f "$SREC" ] || die "no such file: $SREC"
[[ $SREC == *.srec ]] || die "the file name must end in .srec (J-Link takes the format from the extension): $SREC"
SREC=$(realpath -e -- "$SREC")
# The path goes into a J-Link command file: allow only characters that cannot split or extend a command.
[[ $SREC =~ ^[A-Za-z0-9._/+-]+$ ]] || die "path has characters not allowed in a J-Link command file: $SREC"

mkdir -p build
TMP=$(mktemp -d build/flash.XXXXXX)
TMP=$(realpath -e -- "$TMP")
IMG=$TMP/image.srec
JLINK_RAN=0
cleanup() {
    rm -f "$TMP/write.jlink"
    if [ "$JLINK_RAN" = 0 ]; then rm -rf "$TMP"; fi
}
trap cleanup EXIT
cp -- "$SREC" "$IMG"

echo "file:    $SREC"
echo "size:    $(stat -c %s "$IMG") bytes"
echo "sha256:  $(sha256sum "$IMG" | cut -d' ' -f1)"
echo "ranges:"
python3 -I "$RANGES" "$IMG" | sed 's/^/  /' || CODE=3 die "malformed S-record file, nothing written"

if [ "$ALLOW_OFS0" = 1 ]; then
    python3 -I "$RANGES" "$IMG" --exact 0100A100-0100A103 --extract "$TMP/image" >/dev/null \
        || CODE=3 die "--allow-ofs0 takes a file that writes exactly 0x0100A100-0x0100A103 and nothing else; nothing written"
else
    python3 -I "$RANGES" "$IMG" --within 00000000-0003FFFF --extract "$TMP/image" >/dev/null \
        || CODE=3 die "a range lies outside code flash 0x00000000-0x0003FFFF (option words need --allow-ofs0); nothing written"
fi

command -v JLinkExe >/dev/null || CODE=3 die "JLinkExe not found; nothing written"

# Generated command files may hold only the lines listed for their purpose.
check_cmdfile() {  # $1 = file, $2 = extended regex every line must match in full
    if grep -Eiw 'erase|w1|w2|w4|wreg|setpc|unlock|restore|exec|loadbin|h|halt' "$1" >/dev/null; then
        CODE=2 die "forbidden command in $1, aborting before JLinkExe"
    fi
    if grep -Evx "$2" "$1" >/dev/null; then
        CODE=2 die "unexpected line in $1, aborting before JLinkExe"
    fi
}

if [ "$ALLOW_OFS0" = 1 ]; then
    word=$(od -An -tx4 -N4 --endian=little "$TMP/image/0x0100A100.bin" | tr -d ' ' | tr a-f A-F)
    cmd=$TMP/opts.jlink
    {
        echo "connect"
        for o in "${OPTS[@]}"; do set -- $o; echo "mem32 $2 $3"; done
        echo "exit"
    } > "$cmd"
    check_cmdfile "$cmd" '(connect|exit|mem32 0x[0-9A-F]{8} [1-4])'
    JLINK_RAN=1
    "${JLINK[@]}" -CommandFile "$cmd" > "$TMP/opts.log" 2>&1 || true
    echo "option words on the board now (read-only, $TMP/opts.log):"
    python3 -I - "$TMP/opts.log" "$word" "${OPTS[@]}" <<'PY' || CODE=4 die "could not read the board's option words; nothing written"
import re, sys
log, word, *opts = sys.argv[1:]
words = {}
for line in open(log, errors="replace"):
    m = re.match(r"\s*([0-9A-Fa-f]{8}) = ((?:[0-9A-Fa-f]{8}\s*)+)", line)
    if m:
        a = int(m.group(1), 16)
        for i, w in enumerate(m.group(2).split()):
            words[a + 4 * i] = w.upper()
for o in opts:
    name, addr, n = o.split()
    a, n = int(addr, 16), int(n)
    got = [words.get(a + 4 * i) for i in range(n)]
    if None in got:
        sys.exit(f"option word {name} missing from {log}")
    extra = f"   <- this file writes {word}" if name == "OFS0" else ""
    print(f"  {name:9s} {addr}  board {' '.join(got)}{extra}")
PY
else
    echo "option words: this file writes none"
fi

if [ -f "$BACKUP/code.bin" ]; then echo "factory image backup: $BACKUP/ (code.bin, data.bin, option_words.txt)"
else echo "factory image backup: $BACKUP/code.bin NOT FOUND on this machine"; fi
printf 'Type yes to write this to the board: ' 2>/dev/null > /dev/tty || CODE=5 die "no terminal; nothing written"
answer=
IFS= read -r answer < /dev/tty || CODE=5 die "no answer read from the terminal; nothing written"
[ "$answer" = yes ] || CODE=5 die "answer was not yes; nothing written"

write=$TMP/write.jlink
printf 'connect\nloadfile %s\nr\ng\nexit\n' "$IMG" > "$write"
check_cmdfile "$write" "(connect|r|g|exit|loadfile $(printf '%s' "$IMG" | sed 's/[.+]/\\&/g'))"
[ "$(grep -c '^loadfile ' "$write")" = 1 ] || CODE=2 die "more than one loadfile in $write"
JLINK_RAN=1
"${JLINK[@]}" -CommandFile "$write" > "$TMP/write.log" 2>&1 || true
rm -f "$write"

read_cmd=$TMP/readback.jlink
mkdir -p "$TMP/readback"
{
    echo "connect"
    for f in "$TMP"/image/0x*.bin; do
        b=$(basename "$f" .bin)
        echo "savebin $TMP/readback/$b.bin $b 0x$(printf '%X' "$(stat -c %s "$f")")"
    done
    echo "exit"
} > "$read_cmd"
check_cmdfile "$read_cmd" "(connect|exit|savebin $(printf '%s' "$TMP" | sed 's/[.+]/\\&/g')/readback/0x[0-9A-F]{8}\.bin 0x[0-9A-F]{8} 0x[0-9A-F]+)"
"${JLINK[@]}" -CommandFile "$read_cmd" > "$TMP/readback.log" 2>&1 || true

ok=1
for f in "$TMP"/image/0x*.bin; do
    b=$(basename "$f")
    if cmp -s "$f" "$TMP/readback/$b"; then echo "read-back $b: equal ($(stat -c %s "$f") bytes)"
    else echo "read-back $b: DIFFERS or missing" >&2; ok=0; fi
done
echo "J-Link logs: $TMP/write.log, $TMP/readback.log"
[ "$ok" = 1 ] || CODE=6 die "read-back does not match the file"
echo "PASS: board matches $SREC"
