import json
from host.link.lines import EVENT_BITS, NODE_EVENTS

S = json.load(open("dashboard/strings.json", encoding="utf-8"))
KEYS = [f"evt.{c}" for c in EVENT_BITS + NODE_EVENTS] + [f"why.{i}" for i in range(7)] + \
       ["ui.fan_on", "ui.fan_off", "ui.zone", "ui.online", "ui.offline", "ui.draft"]

def test_every_code_has_all_three_languages():
    assert sorted(S["text"]) == sorted(KEYS)
    for k in KEYS:
        assert all(S["text"][k][lang].strip() for lang in ("en", "ta", "hi")), k

def test_tamil_is_tamil_and_hindi_is_hindi():
    for k in KEYS:
        assert any("஀" <= c <= "௿" for c in S["text"][k]["ta"]), k
        assert any("ऀ" <= c <= "ॿ" for c in S["text"][k]["hi"]), k

def test_translations_are_still_marked_as_drafts():
    # A native reader on the team changes these flags, and this test, in one reviewed commit. Nobody else does.
    assert S["languages"]["en"]["reviewed"] is True
    assert S["languages"]["ta"]["reviewed"] is False and S["languages"]["hi"]["reviewed"] is False
