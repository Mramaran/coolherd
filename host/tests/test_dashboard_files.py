import hashlib, re
from pathlib import Path

D = Path("dashboard")
OWN = [D / "index.html", D / "app.js", D / "style.css"]

def test_the_page_loads_only_its_own_files():                      # the demo network has no internet
    for f in OWN:
        assert not re.search(r"https?://|//cdn|@import", f.read_text(encoding="utf-8")), f
    html = (D / "index.html").read_text(encoding="utf-8")
    assert 'src="vendor/mqtt.min.js"' in html and '<script type="module" src="app.js">' in html

def test_received_text_is_never_written_as_html():
    js = (D / "app.js").read_text(encoding="utf-8")
    for banned in ("innerHTML", "outerHTML", "insertAdjacentHTML", "document.write"):
        assert banned not in js

def test_no_secret_is_kept_beyond_the_session():
    js = (D / "app.js").read_text(encoding="utf-8")
    assert "localStorage" not in js and "sessionStorage" in js

def test_the_vendored_client_matches_its_recorded_checksum():
    digest = hashlib.sha256((D / "vendor" / "mqtt.min.js").read_bytes()).hexdigest()
    assert digest in (D / "vendor" / "README.md").read_text(encoding="utf-8")

def test_the_readme_tells_a_person_to_stop_the_system_broker_themselves():
    text = Path("host/link/README.md").read_text(encoding="utf-8")
    assert "sudo systemctl stop mosquitto" in text and "COOLHERD_MQTT_USER" in text and "COOLHERD_MQTT_PASS" in text

def test_the_page_has_no_ai_slop_styling():
    css = (D / "style.css").read_text(encoding="utf-8").lower()
    for banned in ("gradient", "backdrop-filter", "#7a4fb3", "#7c5cd6", "text-shadow"):
        assert banned not in css, banned
    for token in ("--paper", "--ink", "--rule", "--bar", "--z0", "--z3", "--fog", "--fan", "tabular-nums", "prefers-reduced-motion"):
        assert token in css, token

def test_the_page_listens_to_the_twin_context():
    js = (D / "app.js").read_text(encoding="utf-8")
    assert "'ctx'" in js and "ctxView" in js and "fogLimit" in js and "devicePixelRatio" in js

def test_the_fan_and_fogger_icons_are_inline_and_respect_reduced_motion():
    html = (D / "index.html").read_text(encoding="utf-8")
    for act in ("dec-fan", "dec-fog"):
        i = html.index(f'id="{act}"')
        assert "<svg" in html[i:i + 1500] and f'id="{act}-t"' in html[i:i + 1500], act
    assert "<img" not in html
    css = (D / "style.css").read_text(encoding="utf-8")
    rm = css[css.index("prefers-reduced-motion"):]
    assert "@keyframes" in css and ".spin" in rm and ".mist" in rm
    import re
    assert re.search(r"\.act\.spin \.blades\s*\{\s*animation:\s*none", rm) and re.search(r"\.act\.mist \.drops circle\s*\{\s*animation:\s*none", rm)
    js = (D / "app.js").read_text(encoding="utf-8")
    assert "'dec-fan-t'" in js and "'dec-fog-t'" in js and "holdOn" in js
