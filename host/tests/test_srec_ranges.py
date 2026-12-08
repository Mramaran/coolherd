"""tools/fw/srec_ranges.py: the range checker flash.sh relies on before anything reaches the board."""
import importlib.util
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
_spec = importlib.util.spec_from_file_location("srec_ranges", ROOT / "tools/fw/srec_ranges.py")
sr = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(sr)


def rec(kind, addr, data=b""):
    """One S-record line with a correct byte count and checksum."""
    alen = {"0": 2, "1": 2, "2": 3, "3": 4, "5": 2, "6": 3, "7": 4, "8": 3, "9": 2}[kind]
    body = bytes([alen + len(data) + 1]) + addr.to_bytes(alen, "big") + data
    return f"S{kind}{body.hex().upper()}{(~sum(body)) & 0xFF:02X}"


def write(tmp_path, lines, name="t.srec"):
    p = tmp_path / name
    p.write_text("".join(l + "\n" for l in lines))
    return str(p)


CODE = [rec("0", 0, b"hdr"), rec("3", 0x0, bytes(range(16))), rec("3", 0x10, b"\xAA\xBB"), rec("7", 0x0)]


def test_good_file_prints_merged_range(tmp_path, capsys):
    assert sr.main([write(tmp_path, CODE), "--within", "00000000-0003FFFF"]) == 0
    assert capsys.readouterr().out == "0x00000000-0x00000011 (18 bytes)\n"


def test_s0_is_not_a_range(tmp_path):
    assert sr.parse(write(tmp_path, [rec("0", 0x1234, b"name"), rec("3", 0x100, b"\x01")])) == [(0x100, 0x100)]


def test_extract_writes_range_bytes(tmp_path):
    out = tmp_path / "x"
    assert sr.main([write(tmp_path, CODE), "--extract", str(out)]) == 0
    assert (out / "0x00000000.bin").read_bytes() == bytes(range(16)) + b"\xAA\xBB"


def test_bad_checksum(tmp_path):
    line = rec("3", 0x0, b"\x01\x02")
    bad = line[:-2] + f"{(int(line[-2:], 16) ^ 1):02X}"
    assert sr.main([write(tmp_path, [bad])]) == 1


def test_bad_byte_count(tmp_path):
    line = rec("3", 0x0, b"\x01\x02")
    # count one too high, checksum fixed up so only the count is wrong
    body = bytearray(bytes.fromhex(line[2:-2]))
    body[0] += 1
    bad = "S3" + body.hex().upper() + f"{(~sum(body)) & 0xFF:02X}"
    assert sr.main([write(tmp_path, [bad])]) == 1


def test_space_inside_record(tmp_path):
    line = rec("3", 0x0, b"\x01\x02")
    assert sr.main([write(tmp_path, [line[:8] + " " + line[8:]])]) == 1


def test_trailing_space(tmp_path):
    assert sr.main([write(tmp_path, [rec("3", 0x0, b"\x01") + " "])]) == 1


def test_non_hex_character(tmp_path):
    line = rec("3", 0x0, b"\x01\x02")
    assert sr.main([write(tmp_path, [line[:10] + "G" + line[11:]])]) == 1


def test_s5_count_matches(tmp_path):
    lines = [rec("3", 0x0, b"\x01"), rec("3", 0x1, b"\x02"), rec("5", 2), rec("7", 0)]
    assert sr.main([write(tmp_path, lines)]) == 0


def test_s5_count_mismatch(tmp_path):
    lines = [rec("3", 0x0, b"\x01"), rec("3", 0x1, b"\x02"), rec("5", 3), rec("7", 0)]
    assert sr.main([write(tmp_path, lines)]) == 1


def test_s6_count_mismatch(tmp_path):
    assert sr.main([write(tmp_path, [rec("3", 0x0, b"\x01"), rec("6", 0)])]) == 1


def test_range_outside_within(tmp_path, capsys):
    lines = CODE[:-1] + [rec("3", 0x0100A100, b"\xFF\xFF\xFF\xFF"), rec("7", 0)]
    assert sr.main([write(tmp_path, lines), "--within", "00000000-0003FFFF"]) == 2
    assert "outside" in capsys.readouterr().err


def test_range_past_end_of_code_flash(tmp_path):
    assert sr.main([write(tmp_path, [rec("3", 0x3FFFE, b"\x01\x02\x03")]), "--within", "00000000-0003FFFF"]) == 2


def test_exact_matches(tmp_path):
    p = write(tmp_path, [rec("3", 0x0100A100, b"\x5D\xFF\xFF\xFF"), rec("7", 0)])
    assert sr.main([p, "--exact", "0100A100-0100A103"]) == 0


def test_exact_mismatch(tmp_path):
    assert sr.main([write(tmp_path, CODE), "--exact", "0100A100-0100A103"]) == 2


def test_empty_file(tmp_path):
    assert sr.main([write(tmp_path, [])]) == 2


def test_overlap(tmp_path):
    assert sr.main([write(tmp_path, [rec("3", 0x0, b"\x01\x02"), rec("3", 0x1, b"\x03")])]) == 1


def test_not_an_srecord(tmp_path):
    assert sr.main([write(tmp_path, ["hello"])]) == 1
