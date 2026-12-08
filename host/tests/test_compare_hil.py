"""tools/fw/compare_hil.py: the N2 comparison of a board trace with the SIL run (Task 11)."""
import dataclasses
import importlib.util
from pathlib import Path

from host.sil import run as sil

ROOT = Path(__file__).resolve().parents[2]
_spec = importlib.util.spec_from_file_location("compare_hil", ROOT / "tools/fw/compare_hil.py")
cmp = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(cmp)

ARGS = ["--weather", "host/tests/fixtures/wx_small.csv", "--shed", "demo", "--ctl", "coolherd",
        "--days", str(1 / 24), "--seed", "1"]


def _trace(tmp_path, rows, name="t.csv"):
    p = tmp_path / name
    sil.write_csv(rows, str(p), label="HIL: controller on RA6E2, shed simulated")
    return str(p)


def _rows():
    return cmp.sil_rows("host/tests/fixtures/wx_small.csv", "demo", "coolherd", 1 / 24, 1)


def test_a_trace_equal_to_the_sil_run_has_no_differences(tmp_path, capsys):
    rows = _rows()
    assert len(rows) == 360
    assert cmp.main(["--trace", _trace(tmp_path, rows)] + ARGS) == 0
    out = capsys.readouterr().out
    assert "rows compared: 360 (trace 360, SIL 360)" in out
    assert "equal on every compared row" in out
    for line in out.split("other columns:")[1].splitlines()[1:]:
        assert line.split()[1:] == ["0", "0"], line


def test_one_flipped_fan_value_fails_and_names_the_row(tmp_path, capsys):
    rows = _rows()
    k = 100
    rows[k] = dataclasses.replace(rows[k], fan=1 - rows[k].fan)
    assert cmp.main(["--trace", _trace(tmp_path, rows)] + ARGS) == 1
    out = capsys.readouterr().out
    assert f"first decision difference at row {k} (n={rows[k].n}, t={rows[k].t}): fan trace={rows[k].fan}" in out


def test_a_short_trace_fails(tmp_path, capsys):
    rows = _rows()[:300]
    assert cmp.main(["--trace", _trace(tmp_path, rows)] + ARGS) == 1
    assert "different numbers of rows" in capsys.readouterr().out


def test_other_columns_are_counted_not_failed(tmp_path, capsys):
    rows = _rows()
    rows[5] = dataclasses.replace(rows[5], t_in=rows[5].t_in + 0.25)
    assert cmp.main(["--trace", _trace(tmp_path, rows)] + ARGS) == 0
    line = next(l for l in capsys.readouterr().out.splitlines() if l.strip().startswith("t_in "))
    assert line.split()[1] == "1" and abs(float(line.split()[2]) - 0.25) < 1e-9


def test_a_bad_weather_file_exits_2_without_a_traceback(tmp_path, capsys):
    trace = _trace(tmp_path, _rows())
    bad = tmp_path / "wx.csv"
    bad.write_text("not,a,weather,file\n1,2\n")
    argv = ["--trace", trace, "--weather", str(bad)] + ARGS[2:]
    assert cmp.main(argv) == 2
    assert cmp.main(["--trace", trace, "--weather", str(tmp_path / "missing.csv")] + ARGS[2:]) == 2
    err = capsys.readouterr().err
    assert err.count("SIL run failed") == 2 and "Traceback" not in err
    assert len(err.strip().splitlines()) == 2
