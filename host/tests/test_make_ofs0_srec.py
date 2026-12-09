"""tools/fw/make_ofs0_srec.py: the bit report and the exact S-record bytes (no board, no J-Link)."""
import importlib.util
from pathlib import Path

import pytest

_PATH = Path(__file__).resolve().parents[2] / "tools" / "fw" / "make_ofs0_srec.py"
_spec = importlib.util.spec_from_file_location("make_ofs0_srec", _PATH)
mod = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(mod)


@pytest.mark.parametrize("word, expected", [
    (0xFFFFFFFF, "none"),
    (0xFFFFFF5F, "5, 7"),
    (0xFFFFFF5D, "1, 5, 7"),
])
def test_bits_line(word, expected):
    assert mod.bits_line(word) == f"bits differing from 0xFFFFFFFF: {expected}"


def test_exact_s3_line_and_checksum():
    lines = mod.ofs0_srec(0xFFFFFF5F).split("\n")
    assert lines[0] == "S3090100A1005FFFFFFFF8"
    assert lines[1] == "S70500000000FA"
    assert lines[2] == ""


def test_main_writes_file_and_prints_bits(tmp_path, capsys):
    out = tmp_path / "ofs0.srec"
    assert mod.main(["0xFFFFFF5D", str(out)]) == 0
    assert out.read_text() == mod.ofs0_srec(0xFFFFFF5D)
    printed = capsys.readouterr().out.splitlines()
    assert printed[-2].endswith("OFS0 0x0100A100 = 0xFFFFFF5D (bytes 5D FF FF FF)")
    assert printed[-1] == "bits differing from 0xFFFFFFFF: 1, 5, 7"
