import time, pytest
from host.link import emu as em
from host.link.lines import parse_kv, parse_tel
from host.link.mqtt import Link

def listen(broker, names):
    l = Link(broker.settings, "t-" + "-".join(names)); l.start(subscribe=names); return l

def collect(link, done, timeout=5.0):
    """Every message up to and including the first one for which done(message) is true."""
    got = []; end = time.monotonic() + timeout
    while time.monotonic() < end:
        m = link.get(0.2)
        if m:
            got.append(m)
            if done(m): return got
    raise AssertionError(f"no matching message; saw {got}")

def wait(link, done, timeout=5.0): return collect(link, done, timeout)[-1]

def drain(link, quiet=0.4):
    while link.get(quiet): pass

def test_parse_real():
    assert em.parse_real("25.0:50.0") == (2500, 5000) and em.parse_real("-5:0") == (-500, 0)
    for bad in ["25", "25:50:1", "x:50", "70:50", "25:101"]:
        with pytest.raises(ValueError): em.parse_real(bad)

def test_a_late_subscriber_sees_the_emulator_online_with_its_firmware_name(broker, emu):
    l = listen(broker, ("lwt", "stat")); got = {}
    while len(got) < 2:
        name, line = wait(l, lambda m: True); got[name] = line
    st = parse_kv(got["stat"])
    assert got["lwt"] == "online" and (st["fw"], st["src"]) == ("emu-0.2", "R"); l.stop()

def test_without_a_sensor_real_mode_is_a_fault(broker, emu):
    l = listen(broker, ("tel",))
    l.publish("in", "C;src=sim;reset=1"); l.publish("in", "C;src=real")      # entering REAL takes a sample at once
    t = parse_tel(wait(l, lambda m: "src=R" in m[1])[1])
    assert (t.fault, t.fan, t.fog, t.why) == (1, 1, 0, 5); l.stop()

def test_a_sample_over_mqtt_is_answered_over_mqtt(broker, emu):
    l = listen(broker, ("tel", "stat")); l.publish("in", "C;src=sim;reset=1")
    wait(l, lambda m: m[0] == "stat" and parse_kv(m[1])["src"] == "S")
    l.publish("in", "S;0;1651390200;4000;2000")
    t = parse_tel(wait(l, lambda m: m[0] == "tel" and "src=S" in m[1])[1])
    assert (t.n, t.t) == (0, 1651390200); l.stop()

def test_a_dead_emulator_goes_offline(broker):
    e = em.Emulator(broker.settings); e.start(); l = listen(broker, ("lwt",))
    wait(l, lambda m: m[1] == "online"); e.abort()
    assert wait(l, lambda m: m[1] == "offline"); l.stop()

def test_a_hang_is_silent_and_ends_in_a_watchdog_boot_not_in_offline(broker):
    e = em.Emulator(broker.settings, wdt_s=1.5); e.start(); l = listen(broker, ("evt", "stat", "lwt", "tel")); drain(l)
    l.publish("in", "C;hang=1")
    wait(l, lambda m: m[0] == "stat")                    # the answer to the command, published before the hang
    quiet = []; end = time.monotonic() + 1.0
    while time.monotonic() < end:
        m = l.get(0.1)
        if m: quiet.append(m)
    assert quiet == []                                   # nothing during the hang, and no last-will
    got = collect(l, lambda m: m[0] == "evt" and "WDT_RESET" in m[1])
    assert ("lwt", "offline") not in got
    assert [parse_kv(m[1])["wdt"] for m in got if m[0] == "stat"] == ["1"]
    e.stop(); l.stop()

def test_stopping_and_starting_on_the_same_flash_file_is_a_power_cycle(broker, tmp_path):   # Review Focus 2
    p = str(tmp_path / "flash.bin")
    e = em.Emulator(broker.settings, flash_path=p); e.start(); l = listen(broker, ("stat",))
    l.publish("in", "C;src=sim;persist=1;reset=1")
    for i in range(20): l.publish("in", f"S;{i};{1651390200 + 900 * i};3000;5000")
    l.publish("in", "C;sync=1")
    assert parse_kv(wait(l, lambda m: parse_kv(m[1])["hi"] == "2")[1])["boot"] == "1"
    e.stop()
    e2 = em.Emulator(broker.settings, flash_path=p); e2.start()
    st = parse_kv(wait(l, lambda m: parse_kv(m[1])["boot"] == "2")[1])
    assert (st["lo"], st["hi"], st["src"]) == ("1", "2", "R") and e2.node.flash.errors == []
    e2.stop(); l.stop()

def test_a_hung_emulator_does_not_spin_the_cpu(broker):          # final review, minor 5
    e = em.Emulator(broker.settings, wdt_s=3.0); e.start(); l = listen(broker, ("stat",)); drain(l)
    l.publish("in", "C;hang=1"); wait(l, lambda m: True)
    c0 = time.process_time(); time.sleep(1.0); used = time.process_time() - c0
    e.stop(); l.stop()
    assert used < 0.5

def test_the_emulator_reconnects_after_the_broker_restarts(tmp_path):   # final review, minor 6
    from host.link import broker as br
    from host.tests.conftest import ROOT
    import shutil, tempfile
    from pathlib import Path
    d = Path(tempfile.mkdtemp(prefix="b-", dir=ROOT / "build" / "test-broker"))
    b = br.start(d)
    e = em.Emulator(b.settings); e.start()
    br.stop(b)
    time.sleep(1.0)
    b2 = br.start(d, port=b.settings.port, ws_port=b.settings.ws_port, user=b.settings.user, password=b.settings.password)
    try:
        l = Link(b2.settings, "after"); l.start(subscribe=("stat", "lwt"))
        got = collect(l, lambda m: m[0] == "stat" and parse_kv(m[1])["boot"] == "1", timeout=10.0)
        assert ("lwt", "online") in got
        l.stop()
    finally:
        e.stop(); br.stop(b2); shutil.rmtree(d, ignore_errors=True)
