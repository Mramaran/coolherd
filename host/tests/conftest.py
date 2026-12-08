import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]


def pytest_sessionstart(session):
    r = subprocess.run(["make", "-s", "lib", "fwlib"], cwd=ROOT, capture_output=True, text=True)
    if r.returncode != 0:
        pytest.exit("make lib fwlib failed:\n" + r.stdout + r.stderr, returncode=2)


@pytest.fixture(scope="session")
def broker():
    """A private Mosquitto on two free ports with a random password; never the system service.

    Its folder is under build/, because the distribution's AppArmor profile lets /usr/sbin/mosquitto read
    only /etc/mosquitto plus what /etc/apparmor.d/local/mosquitto allows (see host/link/README.md)."""
    import os
    import shutil
    import tempfile

    if shutil.which("mosquitto") is None and not Path("/usr/sbin/mosquitto").exists():
        if os.environ.get("COOLHERD_NO_BROKER") == "1":
            pytest.skip("COOLHERD_NO_BROKER=1: broker tests skipped")
        pytest.fail("mosquitto not found: install the mosquitto package, or set COOLHERD_NO_BROKER=1 to skip broker tests")
    from host.link import broker as br

    base = ROOT / "build" / "test-broker"
    base.mkdir(parents=True, exist_ok=True)
    d = Path(tempfile.mkdtemp(prefix="b-", dir=base))
    b = br.start(d)
    yield b
    br.stop(b)
    shutil.rmtree(d, ignore_errors=True)


@pytest.fixture
def emu(broker):
    from host.link.emu import Emulator

    e = Emulator(broker.settings)
    e.start()
    yield e
    e.stop()
