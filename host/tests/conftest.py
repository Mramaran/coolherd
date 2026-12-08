import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]


def pytest_sessionstart(session):
    r = subprocess.run(["make", "-s", "lib"], cwd=ROOT, capture_output=True, text=True)
    if r.returncode != 0:
        pytest.exit("make lib failed:\n" + r.stdout + r.stderr, returncode=2)
