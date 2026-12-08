import dataclasses, socket, pytest
from host.link import broker as br, labels
from host.link.mqtt import Link, LinkError, Settings, topic, from_env

def test_labels():
    assert labels.label_for("emu-0.2", "S") == "SIL: same C source on PC, shed simulated"
    assert labels.label_for("ra6e2-1.0", "S") == "HIL: controller on RA6E2, shed simulated"
    assert labels.label_for("ra6e2-1.0", "R") == "REAL SENSOR: HS4001 on RA6E2, no shed attached"
    assert labels.label_for("emu-0.2", "R") == "EMULATOR: no sensor, value from the command line"
    for fw, src in [("fw-1", "S"), ("", "S"), ("emu-0.2", "D"), ("EMU-0.2", "S")]:
        with pytest.raises(ValueError): labels.label_for(fw, src)
    assert all("measured" not in t.lower() for t in (labels.SIL, labels.HIL, labels.REAL, labels.EMU_REAL))

def test_topics():
    assert topic("coolherd", "tel") == "coolherd/ch/tel"
    for user, name in [("a/b", "tel"), ("a+", "tel"), ("a#", "tel"), ("a b", "tel"), ("", "tel"), ("a", "bogus")]:
        with pytest.raises(ValueError): topic(user, name)

def test_settings_from_env_need_a_user_and_password(monkeypatch):
    for v in ("COOLHERD_MQTT_HOST", "COOLHERD_MQTT_PORT", "COOLHERD_MQTT_USER", "COOLHERD_MQTT_PASS"):
        monkeypatch.delenv(v, raising=False)
    with pytest.raises(LinkError, match="COOLHERD_MQTT_USER"): from_env()
    monkeypatch.setenv("COOLHERD_MQTT_USER", "u"); monkeypatch.setenv("COOLHERD_MQTT_PASS", "p")
    assert from_env() == Settings("127.0.0.1", 1883, "u", "p")

def test_config_file_has_auth_and_both_listeners_and_no_password(tmp_path):
    text = br.write_config(tmp_path, 1883, 9001, "u", "s3cret").read_text()
    for want in ["allow_anonymous false", "listener 1883 127.0.0.1", "listener 9001 127.0.0.1", "protocol websockets", "persistence false"]:
        assert want in text
    assert "s3cret" not in text and "s3cret" not in (tmp_path / "passwd").read_text()

def test_round_trip_and_arrival_order(broker):
    a = Link(broker.settings, "a"); a.start(subscribe=("tel", "evt"))
    b = Link(broker.settings, "b"); b.start()
    b.publish("evt", "code=ZONE"); b.publish("tel", "n=1"); b.publish("tel", "n=2")
    assert [a.get(2.0) for _ in range(3)] == [("evt", "code=ZONE"), ("tel", "n=1"), ("tel", "n=2")] and a.get(0.2) is None
    a.stop(); b.stop()

def test_websocket_listener_carries_the_same_messages(broker):
    a = Link(broker.settings, "ws", transport="websockets"); a.start(subscribe=("tel",))
    b = Link(broker.settings, "tcp"); b.start(); b.publish("tel", "n=7")
    assert a.get(2.0) == ("tel", "n=7"); a.stop(); b.stop()

def test_retained_status_and_last_will(broker):
    dev = Link(broker.settings, "dev", will=("lwt", "offline")); dev.start()
    dev.publish("lwt", "online", retain=True); dev.publish("stat", "fw=emu-0.2", retain=True)
    late = Link(broker.settings, "late"); late.start(subscribe=("lwt", "stat"))
    assert {late.get(2.0), late.get(2.0)} == {("lwt", "online"), ("stat", "fw=emu-0.2")}
    dev.abort()
    assert late.get(5.0) == ("lwt", "offline"); late.stop()

def test_a_wrong_password_or_a_missing_broker_is_a_clear_error_not_a_hang(broker):   # Review Focus 5
    bad = dataclasses.replace(broker.settings, password="wrong")
    with pytest.raises(LinkError, match="refused"): Link(bad, "x").start(timeout=3.0)
    s = socket.socket(); s.bind(("127.0.0.1", 0)); port = s.getsockname()[1]; s.close()
    with pytest.raises(LinkError, match="no broker"): Link(dataclasses.replace(broker.settings, port=port), "y").start(timeout=2.0)
