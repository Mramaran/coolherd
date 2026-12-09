#!/usr/bin/env python3
"""Write an S-record file that writes exactly the OFS0 option word (0x0100A100-0x0100A103) with WORD.

The word is stored little-endian, as the MCU reads it (0xFFFFFF5D -> bytes 5D FF FF FF). The file holds one S3
data record and one S7 terminator (start address 0), with no S0 header, so `tools/fw/srec_ranges.py --exact
0100A100-0100A103` accepts it and `tools/fw/flash.sh <out> --allow-ofs0` can write it. The output is
checked with srec_ranges before it is moved into place.
  usage: tools/fw/make_ofs0_srec.py <hex word, e.g. 0xFFFFFFFF> <out.srec>
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import srec_ranges  # noqa: E402

OFS0_ADDR = 0x0100A100


def record(kind, payload):
    """One S-record line: 'S' kind, byte count, payload (address + data) and the one's-complement checksum."""
    body = bytes([len(payload) + 1]) + payload
    return f"S{kind}{body.hex().upper()}{(~sum(body)) & 0xFF:02X}"


def ofs0_srec(word):
    data = OFS0_ADDR.to_bytes(4, "big") + word.to_bytes(4, "little")
    return record("3", data) + "\n" + record("7", (0).to_bytes(4, "big")) + "\n"


def bits_line(word):
    """Which bits differ from the erased value 0xFFFFFFFF (the board's OFS0 as read in B0)."""
    diff = word ^ 0xFFFFFFFF
    bits = [str(b) for b in range(32) if diff >> b & 1]
    return "bits differing from 0xFFFFFFFF: " + (", ".join(bits) if bits else "none")


def main(argv):
    if len(argv) != 2:
        print(__doc__.strip().splitlines()[-1].strip(), file=sys.stderr)
        return 2
    text, out = argv
    try:
        word = int(text, 16)
    except ValueError:
        print(f"not a hex word: {text}", file=sys.stderr)
        return 2
    if not 0 <= word <= 0xFFFFFFFF:
        print(f"word out of range: {text}", file=sys.stderr)
        return 2
    tmp = out + ".tmp"
    with open(tmp, "w", encoding="ascii", newline="\n") as f:
        f.write(ofs0_srec(word))
    if srec_ranges.main([tmp, "--exact", "0100A100-0100A103"]) != 0:
        os.unlink(tmp)
        print("generated file failed the range check; nothing written", file=sys.stderr)
        return 1
    img = srec_ranges.image(tmp)
    if img[0][2] != word.to_bytes(4, "little"):
        os.unlink(tmp)
        print("generated file does not hold the word; nothing written", file=sys.stderr)
        return 1
    os.replace(tmp, out)
    print(f"{out}: OFS0 0x{OFS0_ADDR:08X} = 0x{word:08X} (bytes {img[0][2].hex(' ').upper()})")
    print(bits_line(word))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
