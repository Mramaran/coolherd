import time, pytest
from host import coolherd_ffi as ch
from host.link import emu as em, twin
from host.link.logger import BlockStore, Logger
from host.link.mqtt import Link
from host.link.lines import parse_kv
from host.twin.sheds import DEMO_SHED
from host.twin.weather import load

R = ch.lib.logrec_pack(87.7, 88.2, 80.0, 15, 3, 0)
def blk(seq, slot, n=14, synced=1, sim=1): return seq, ch.lib.loghdr_pack(slot, synced, sim), [R] * n + [0xFFFFFFFF] * (14 - n)

def until(pred, timeout=10.0):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        if pred(): return
        time.sleep(0.05)
    raise AssertionError("condition not reached")

def stat_field(link, key, want, timeout=5.0):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        m = link.get(0.2)
        if m and m[0] == "stat" and parse_kv(m[1])[key] == want: return
    raise AssertionError(f"no stat with {key}={want}")

def test_ack_is_the_highest_gap_free_sequence():
    s = BlockStore(); assert s.ack() == 0
    assert s.add(*blk(1, 100)) == "new" and s.ack() == 1
    assert s.add(*blk(3, 128)) == "new" and s.ack() == 1 and s.missing() == [2]
    assert s.add(*blk(2, 114)) == "new" and s.ack() == 3 and s.missing() == []

def test_duplicates_are_harmless_and_conflicts_are_caught():
    s = BlockStore(); s.add(*blk(1, 100))
    assert s.add(*blk(1, 100)) == "dup" and s.add(*blk(1, 999)) == "conflict"
    assert s.records()[0].slot == 100

def test_blocks_overwritten_on_the_device_are_put_on_record_and_skipped():        # Review Focus 2
    s = BlockStore(); s.add(*blk(1, 100)); s.set_lo(9)
    assert s.ack() == 8 and s.lost() == [2, 3, 4, 5, 6, 7, 8]
    s.add(*blk(9, 300)); assert s.ack() == 9 and s.missing() == []

def test_records_decode_and_slots_are_checked():
    s = BlockStore(); s.add(*blk(1, 100, sim=0)); s.add(*blk(2, 116, n=2, sim=0)); s.add(*blk(3, 500, synced=0, sim=0))
    r = s.records()
    assert len(r) == 14 + 2 + 14 and (r[0].seq, r[0].slot, r[0].t, r[0].src) == (1, 100, 90000, "R") and r[13].slot == 113
    assert (r[0].thi_mean, r[0].thi_max, r[0].rh_mean, r[0].fan_min, r[0].fog_pulses, r[0].fault) == (87.75, 88.25, 80.0, 15, 3, 0)
    assert r[-1].t is None and r[-1].synced == 0
    assert s.missing_slots(100, 117) == [114, 115] and s.missing_slots(100, 113) == []

def test_files_carry_the_label_and_never_the_word_measured(tmp_path):
    s = BlockStore(); s.add(*blk(1, 100)); s.add(*blk(2, 200, sim=0)); s.set_lo(1)
    paths = s.write(str(tmp_path), "emu-0.2")
    assert sorted(p.rsplit("/", 1)[1] for p in paths) == ["blocks.csv", "records_R.csv", "records_S.csv"]
    assert (tmp_path / "records_S.csv").read_text().splitlines()[0] == "# SIL: same C source on PC, shed simulated"
    assert (tmp_path / "records_R.csv").read_text().splitlines()[0] == "# EMULATOR: no sensor, value from the command line"
    assert all("measured" not in (tmp_path / n).read_text().lower() for n in ("blocks.csv", "records_S.csv", "records_R.csv"))
    with pytest.raises(ValueError): s.write(str(tmp_path), "mystery-1")

def test_a_persisted_run_arrives_complete_and_is_acknowledged(broker, emu, tmp_path):
    lg = Logger(broker.settings, str(tmp_path)); lg.start()
    wx = load("host/tests/fixtures/wx_small.csv")
    twin.run(broker.settings, wx, DEMO_SHED, ch.config_default(), wx.start, 2 / 24, 1, persist=True)   # 8 slots, 7 closed
    c = Link(broker.settings, "cmd"); c.start(subscribe=("stat",)); c.publish("in", "C;sync=1")
    until(lambda: lg.store.ack() == 1 and lg.sync_done >= 1)
    c.publish("in", "C;learn=1"); stat_field(c, "ack", "1")
    lg.stop(); c.stop()
    rows = (tmp_path / "records_S.csv").read_text().splitlines()
    assert rows[0] == "# SIL: same C source on PC, shed simulated" and len(rows) == 2 + 7
    assert (lg.bad_lines, lg.conflicts, lg.store.missing()) == (0, 0, [])

def test_the_logger_gives_an_unsynced_board_the_time(broker, tmp_path):
    e = em.Emulator(broker.settings, real=(2500, 5000)); e.start()
    lg = Logger(broker.settings, str(tmp_path), now=lambda: 1651390200.7); lg.start()
    c = Link(broker.settings, "w"); c.start(subscribe=("stat",))
    stat_field(c, "ts", "1")
    lg.stop(); e.stop(); c.stop()

def test_a_malformed_log_line_is_counted_and_not_acknowledged(broker, tmp_path):   # Review Focus 3
    lg = Logger(broker.settings, str(tmp_path)); lg.start()
    c = Link(broker.settings, "bad"); c.start(subscribe=("in",))
    c.publish("log", "seq=1;hdr=0C1BFF7A;rec=" + "0" * 112); c.publish("log", "seq=1;hdr=CC1BFF7A;rec=xyz")
    until(lambda: lg.bad_lines == 2)
    assert c.get(0.5) is None and lg.store.ack() == 0
    lg.stop(); c.stop()

# Final review, finding 2: a restarted logger keeps what it already held, and files are written as blocks arrive.
class _FakeLink:
    def __init__(self): self.sent = []
    def publish(self, name, line, retain=False): self.sent.append((name, line))

def test_a_restarted_logger_keeps_its_earlier_blocks_and_writes_as_it_goes(tmp_path):
    from host.link.mqtt import Settings
    from host.link.lines import parse_log
    s = BlockStore(); s.add(*blk(1, 100)); s.add(*blk(2, 114)); s.write(str(tmp_path), "emu-0.2")
    lg = Logger(Settings("127.0.0.1", 1, "u", "p"), str(tmp_path))
    assert lg.store.ack() == 2
    lg._link = _FakeLink(); lg.fw = "emu-0.2"
    seq, hdr, words = blk(3, 128)
    lg.handle("log", f"seq={seq};hdr={hdr:08X};rec=" + "".join(f"{w:08X}" for w in words))
    assert lg._link.sent == [("in", "A;3")]
    text = (tmp_path / "blocks.csv").read_text().splitlines()
    assert [l.split(",")[0] for l in text[2:]] == ["1", "2", "3"]

def test_a_file_of_mixed_sources_names_both_labels(tmp_path):     # final review, minor 10
    s = BlockStore(); s.add(*blk(1, 100)); s.add(*blk(2, 200, sim=0)); s.write(str(tmp_path), "emu-0.2")
    first = (tmp_path / "blocks.csv").read_text().splitlines()[0]
    assert "SIL: same C source on PC, shed simulated" in first and "EMULATOR: no sensor, value from the command line" in first
    s2 = BlockStore(); s2.add(*blk(1, 100)); s2.write(str(tmp_path / "one"), "emu-0.2")
    assert (tmp_path / "one" / "blocks.csv").read_text().splitlines()[0] == "# SIL: same C source on PC, shed simulated"
