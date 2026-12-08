import pytest
from host.link import lines

SPEC = ("n=4320;t=1651386600;src=S;ctl=C;T=3300;H=8000;thi=877;tw=3001;thp=869;fc=881;"
        "z=3;fan=1;fog=0;why=2;eps=61;mu=140;flt=0;g=8;ev=2")

def test_parse_tel():
    t = lines.parse_tel(SPEC)
    assert (t.n, t.t, t.src, t.ctl, t.t_c, t.rh_c, t.thi_d, t.tw_c, t.thp_d, t.fc_d) == \
           (4320, 1651386600, "S", "C", 3300, 8000, 877, 3001, 869, 881)
    assert (t.zone, t.fan, t.fog, t.why, t.eps_c, t.mu_c, t.fault, t.gain_d, t.events) == (3, 1, 0, 2, 61, 140, 0, 8, 2)
    assert lines.events_to_codes(t.events) == ["FOG_BLOCKED"] and lines.events_to_codes(0b1000001) == ["ZONE", "YIELD_ADVISORY"]

@pytest.mark.parametrize("bad", ["", "n=1;;t=2", "n", "n=1;n=2", 'n="1"', "n=1,t=2", SPEC.replace(";ev=2", ""), SPEC.replace("T=3300", "T=x")])
def test_bad_telemetry_is_refused(bad):
    with pytest.raises(ValueError): lines.parse_tel(bad)

def test_parse_log():
    assert lines.parse_log("seq=1042;hdr=CC1BFF7A;rec=" + "1FD09997" * 14) == (1042, 0xCC1BFF7A, [0x1FD09997] * 14)
    for bad in ["seq=1;hdr=CC1BFF7A;rec=" + "1" * 111, "seq=1;hdr=CC1BFF7A;rec=" + "G" * 112, "seq=1;rec=" + "0" * 112]:
        with pytest.raises(ValueError): lines.parse_log(bad)
