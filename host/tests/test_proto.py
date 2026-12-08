import ctypes, pytest
from host import coolherd_ffi as ch

def parse(line):
    m = ch.Msg(); return ch.lib.proto_parse(line.encode(), ctypes.byref(m)), m

def test_sample_line():
    kind, m = parse("S;4320;1651386600;3300;8000")
    s = m.sample
    assert kind == ch.MSG_SAMPLE and (s.n, s.t, s.t_c, s.rh_c, s.valid) == (4320, 1651386600, 3300, 8000, 1)
    assert parse("S;1;1651386600;-250;9000")[1].sample.t_c == -250

def test_command_lines():
    kind, m = parse("C;src=sim;ctl=thermo;time=1651386600")
    assert kind == ch.MSG_CMD and m.cmd.present == ch.CMD_SRC | ch.CMD_CTL | ch.CMD_TIME
    assert (m.cmd.src, m.cmd.ctl, m.cmd.time) == (ch.SRC_SIM, ch.CTL_THERMO, 1651386600)
    kind, m = parse("C;thr=72:78:84;delta=20;learn=0")
    assert list(m.cmd.thr_d) == [720, 780, 840] and (m.cmd.delta_d, m.cmd.learn) == (20, 0)
    assert parse("C;reset=1")[1].cmd.present == ch.CMD_RESET
    assert parse("C;fault=sensor")[1].cmd.present == ch.CMD_FAULT

def test_ack_line():
    kind, m = parse("A;1042")
    assert kind == ch.MSG_ACK and m.ack_seq == 1042

BAD = ["", "S", "S;1;2;3", "S;1;2;3;4;5", "S;x;1651386600;3300;8000", "S;1;1651386600;99999;8000",
       "S;1;99999999999;3300;8000", "S;1;1651386600;3300;-5", "Q;1", "C;", "C;colour=red",
       "C;ctl=pid", "C;thr=72:78", "C;learn=2", "A;", "A;12x", "S;" + "1" * 200]

@pytest.mark.parametrize("line", BAD)
def test_malformed_lines_are_rejected(line):                      # Review Focus 3
    assert parse(line)[0] == ch.MSG_BAD

def test_telemetry_line_matches_the_spec_example():
    s = ch.Sample(n=4320, t=1651386600, t_c=3300, rh_c=8000, valid=1)
    o = ch.Out(n=4320, thi_d=877, tw_c=3001, thp_d=869, fc_d=881, zone=3, fan=1, fog=0,
               why=2, eps_c=61, mu_c=140, fault=0)
    buf = ctypes.create_string_buffer(200)
    n = ch.lib.proto_format_tel(buf, 200, ctypes.byref(s), ctypes.byref(o), b"S", b"C")
    want = (b"n=4320;t=1651386600;src=S;ctl=C;T=3300;H=8000;thi=877;tw=3001;thp=869;fc=881;"
            b"z=3;fan=1;fog=0;why=2;eps=61;mu=140;flt=0")
    assert buf.value == want and n == len(want) and b"," not in buf.value and b'"' not in buf.value

def test_event_and_log_lines():
    buf = ctypes.create_string_buffer(200)
    ch.lib.proto_format_evt(buf, 200, 1651386600, b"S", b"FOG_BLOCKED", 877, 8)
    assert buf.value == b"t=1651386600;src=S;code=FOG_BLOCKED;thi=877;gain=8"
    rec = (ctypes.c_uint32 * 2)(0x1FD09997, 0x00000001)
    ch.lib.proto_format_log(buf, 200, 1042, 0xCC1BFF7A, rec, 2)
    assert buf.value == b"seq=1042;hdr=CC1BFF7A;rec=1FD0999700000001"

def test_formatting_never_overruns():                             # Review Focus 3
    s = ch.Sample(n=4320, t=1651386600, t_c=3300, rh_c=8000, valid=1); o = ch.Out()
    buf = ctypes.create_string_buffer(b"\xAA" * 64, 64)
    assert ch.lib.proto_format_tel(buf, 32, ctypes.byref(s), ctypes.byref(o), b"S", b"C") == -1
    assert buf.raw[32:] == b"\xAA" * 32
