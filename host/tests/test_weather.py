import pytest
from host.twin import weather as wx, psychro as py

FIX = "host/tests/fixtures/wx_small.csv"

def rows():
    lines = open(FIX, encoding="utf-8").read().splitlines()
    i = next(k for k, l in enumerate(lines) if l.startswith("time,"))
    return lines[:i + 1], [l.split(",") for l in lines[i + 1:] if l]

def test_load_and_exact_hours():
    w = wx.load(FIX); _, r = rows()
    assert w.start == 1651386600 and w.end == 1651386600 + 7200     # 12:00 and 14:00 IST
    a = w.at(w.start)
    assert (a.t_out, a.rh_out, a.g, a.wind) == pytest.approx(tuple(float(x) for x in r[0][1:5]), abs=0.05)

def test_interpolation_is_linear_in_temperature_and_humidity_ratio():
    w = wx.load(FIX); _, r = rows()
    t0, rh0, t1, rh1 = float(r[0][1]), float(r[0][2]), float(r[1][1]), float(r[1][2])
    mid = w.at(w.start + 1800)
    assert mid.t_out == pytest.approx((t0 + t1) / 2, abs=1e-6)
    w_mid = (py.w_from(t0, rh0) + py.w_from(t1, rh1)) / 2
    assert mid.rh_out == pytest.approx(py.rh_from(mid.t_out, w_mid), abs=1e-6)

def test_out_of_range_time_is_an_error():
    w = wx.load(FIX)
    with pytest.raises(wx.WeatherError): w.at(w.end + 10)

def broken(tmp_path, edit):
    head, r = rows(); head, r = edit(head, r)
    p = tmp_path / "bad.csv"; p.write_text("\n".join(head + [",".join(x) for x in r]), encoding="utf-8")
    return str(p)

@pytest.mark.parametrize("edit", [
    lambda h, r: (h, [r[0], r[2]]),                                        # a missing hour
    lambda h, r: (h, [r[0], [r[1][0], "", *r[1][2:]], r[2]]),              # an empty cell
    lambda h, r: (h, [r[0], [r[1][0], "nan", *r[1][2:]], r[2]]),           # not a number
    lambda h, r: (h[:-1] + [h[-1].replace("(m/s)", "(km/h)")], r),         # wrong wind unit
    lambda h, r: (h[:-1], r),                                              # no header line
])
def test_bad_files_are_refused(tmp_path, edit):                            # Review Focus 4
    with pytest.raises(wx.WeatherError): wx.load(broken(tmp_path, edit))
