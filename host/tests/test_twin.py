import time, pytest
from host import coolherd_ffi as ch
from host.link import emu as em, twin
from host.link.lines import parse_kv
from host.link.mqtt import LinkError
from host.sil import run as sil
from host.twin.sheds import DEMO_SHED
from host.twin.weather import load

WX = load("host/tests/fixtures/wx_small.csv")
def cfg_for(ctl): c = ch.config_default(); c.ctl = ctl; return c

def test_setup_line():
    assert twin.setup_line(cfg_for(ch.CTL_THERMO)) == "C;src=sim;ctl=thermo;thr=72:78:84;delta=10;learn=1;persist=0;reset=1"
    assert twin.setup_line(cfg_for(ch.CTL_THI), persist=True).endswith(";persist=1;reset=1")
    for field, value in [("use_forecast", 0), ("delta_max_d", 20), ("hyst_d", 5), ("tz_offset_s", 0)]:
        c = ch.config_default(); setattr(c, field, value)
        with pytest.raises(ValueError, match=field): twin.setup_line(c)
    c = ch.config_default(); c.thr_d[0] = 725
    with pytest.raises(ValueError): twin.setup_line(c)

@pytest.mark.parametrize("ctl", [ch.CTL_COOLHERD, ch.CTL_TIMER, ch.CTL_THERMO, ch.CTL_THI])
def test_the_mqtt_loop_gives_exactly_the_sil_rows(broker, emu, ctl):
    res = twin.run(broker.settings, WX, DEMO_SHED, cfg_for(ctl), WX.start, 2 / 24, 1)
    assert res.rows == sil.run(WX, DEMO_SHED, cfg_for(ctl), WX.start, 2 / 24, 1)
    assert (res.label, res.fw, res.complete, res.resends) == ("SIL: same C source on PC, shed simulated", "emu-0.2", True, 0)
    assert len(res.rtt_ms) == 720

def test_lost_messages_are_resent_and_change_nothing(broker):                     # Review Focus 1, spec risk 9
    dropped = set()
    def drop(direction, name, line):
        key = None
        if direction == "in" and line.startswith("S;5;"): key = "sample 5"
        if direction == "out" and name == "tel" and line.startswith("n=9;"): key = "telemetry 9"
        if key and key not in dropped:
            dropped.add(key); return True
        return False
    e = em.Emulator(broker.settings, drop=drop); e.start()
    try:
        res = twin.run(broker.settings, WX, DEMO_SHED, cfg_for(ch.CTL_COOLHERD), WX.start, 1 / 24, 1, resend_s=0.2)
    finally:
        e.stop()
    assert res.rows == sil.run(WX, DEMO_SHED, cfg_for(ch.CTL_COOLHERD), WX.start, 1 / 24, 1)
    assert res.resends == 2 and dropped == {"sample 5", "telemetry 9"}

def test_no_board_is_an_error_within_the_timeout(broker):                         # Review Focus 5
    with pytest.raises(LinkError, match="no stat"):
        twin.run(broker.settings, WX, DEMO_SHED, cfg_for(ch.CTL_COOLHERD), WX.start, 1 / 24, 1, stat_timeout_s=1.0)

def test_a_rejected_setup_stops_the_run(broker, emu):
    c = ch.config_default(); c.delta_d = 101
    with pytest.raises(LinkError, match="rejected"): twin.run(broker.settings, WX, DEMO_SHED, c, WX.start, 1 / 24, 1)

def test_a_board_that_leaves_sim_stops_the_run_and_the_trace_says_incomplete(broker, tmp_path):   # Review Focus 5
    holder = {}
    def drop(direction, name, line):
        if direction == "in" and line.startswith("S;20;"): holder["e"].inject("C;src=real")
        return False
    e = holder["e"] = em.Emulator(broker.settings, drop=drop); e.start(); p = tmp_path / "run.csv"
    try:
        with pytest.raises(LinkError, match="left SIM"):
            twin.run(broker.settings, WX, DEMO_SHED, cfg_for(ch.CTL_COOLHERD), WX.start, 1 / 24, 1, resend_s=0.2, out=str(p))
    finally:
        e.stop()
    first = p.read_text().splitlines()[0]
    assert first.startswith("# INCOMPLETE after ") and first.endswith(" of 360 samples; SIL: same C source on PC, shed simulated")
    assert 0 < len(sil.read_csv(str(p))) < 360

def test_pacing(broker, emu):
    t0 = time.monotonic()
    twin.run(broker.settings, WX, DEMO_SHED, cfg_for(ch.CTL_TIMER), WX.start, 5 / 8640, 1, speed=100.0)   # 5 samples, 0.1 s apart
    assert 0.4 <= time.monotonic() - t0 < 3.0

def test_a_run_that_never_starts_leaves_an_incomplete_trace_not_an_old_one(broker, tmp_path):   # final review, minor 7
    p = tmp_path / "run.csv"; p.write_text("# SIL: same C source on PC, shed simulated\nold\n")
    with pytest.raises(LinkError):
        twin.run(broker.settings, WX, DEMO_SHED, cfg_for(ch.CTL_COOLHERD), WX.start, 1 / 24, 1, stat_timeout_s=0.5, out=str(p))
    assert p.read_text().splitlines()[0].startswith("# INCOMPLETE after 0 of 360 samples")

def test_the_command_line_reports_a_bad_run_without_a_traceback(broker, emu, monkeypatch, tmp_path, capsys):
    s = broker.settings
    for k, v in (("COOLHERD_MQTT_HOST", s.host), ("COOLHERD_MQTT_PORT", str(s.port)),
                 ("COOLHERD_MQTT_USER", s.user), ("COOLHERD_MQTT_PASS", s.password)):
        monkeypatch.setenv(k, v)
    rc = twin.main(["--weather", "host/tests/fixtures/wx_small.csv", "--shed", "demo", "--ctl", "coolherd",
                    "--days", "100", "--seed", "1", "--out", str(tmp_path / "x.csv")])
    assert rc == 1 and "error:" in capsys.readouterr().err


from host.link.mqtt import Link
from host.sil import metrics

def _fogging_ctl():
    for ctl in (ch.CTL_COOLHERD, ch.CTL_THI, ch.CTL_THERMO, ch.CTL_TIMER):
        if sum(r.fog for r in sil.run(WX, DEMO_SHED, cfg_for(ctl), WX.start, 2 / 24, 1)): return ctl
    pytest.fail("no controller fogs in the first 2 h of wx_small.csv; pick a longer window")

def test_ctx_carries_running_water_totals_that_match_metrics(broker, emu):
    ctl = _fogging_ctl(); cfg = cfg_for(ctl)
    sub = Link(broker.settings, "test-ctx"); sub.start(subscribe=("ctx",))
    try:
        res = twin.run(broker.settings, WX, DEMO_SHED, cfg, WX.start, 2 / 24, 1, speed=0.0, city="wx")
        lines = []
        while (m := sub.get(1.0)) is not None: lines.append(parse_kv(m[1]))
    finally:
        sub.stop()
    assert len(lines) == len(res.rows) == 720 and res.ctx_failures == 0
    assert [int(k["n"]) for k in lines] == [r.n for r in res.rows]
    assert {k["city"] for k in lines} == {"wx"} and {k["dm"] for k in lines} == {str(cfg.delta_max_d)}
    m = metrics.summarise(res.rows); days = len(res.rows) / 8640
    assert int(lines[-1]["wl"]) == round(m["water_sprayed_l"] * days * 10) > 0
    assert int(lines[-1]["ww"]) == round(m["water_wasted_l"] * days * 10)
    assert all(int(a["wl"]) <= int(b["wl"]) for a, b in zip(lines, lines[1:]))

def test_no_city_means_no_ctx(broker, emu):
    sub = Link(broker.settings, "test-noctx"); sub.start(subscribe=("ctx",))
    try:
        twin.run(broker.settings, WX, DEMO_SHED, cfg_for(ch.CTL_COOLHERD), WX.start, 1 / 24, 1)
        assert sub.get(0.5) is None
    finally:
        sub.stop()

def test_a_failing_ctx_publish_never_stops_the_run(broker, emu, monkeypatch):
    real = Link.publish
    def flaky(self, name, line, retain=False):
        if name == "ctx": raise RuntimeError("broker hiccup")
        return real(self, name, line, retain)
    monkeypatch.setattr(Link, "publish", flaky)
    res = twin.run(broker.settings, WX, DEMO_SHED, cfg_for(ch.CTL_COOLHERD), WX.start, 1 / 24, 1, city="wx")
    assert res.rows == sil.run(WX, DEMO_SHED, cfg_for(ch.CTL_COOLHERD), WX.start, 1 / 24, 1)
    assert res.complete and res.ctx_failures == 360
