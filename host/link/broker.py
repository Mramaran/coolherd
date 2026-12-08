"""Write a Mosquitto configuration and start a private broker (design 4.10).

Never uses the system service and never touches /etc/mosquitto."""
import argparse
import os
import secrets
import shutil
import signal
import socket
import subprocess
import sys
import time
from dataclasses import dataclass
from pathlib import Path

from host.link.mqtt import LinkError, Settings


@dataclass
class Broker:
    dir: Path
    settings: Settings
    proc: subprocess.Popen


def write_config(dir: Path, port: int, ws_port: int, user: str, password: str, bind: str = "127.0.0.1") -> Path:
    dir = Path(dir)
    dir.mkdir(parents=True, exist_ok=True)
    passwd = dir / "passwd"
    if passwd.exists():
        passwd.unlink()
    exe = shutil.which("mosquitto_passwd")
    if exe is None:
        raise LinkError("mosquitto_passwd not found: install the mosquitto package")
    old = os.umask(0o077)
    try:
        r = subprocess.run([exe, "-b", "-c", str(passwd), user, password], capture_output=True, text=True)
    finally:
        os.umask(old)
    if r.returncode != 0:
        raise LinkError(f"mosquitto_passwd failed: {r.stderr.strip()}")
    os.chmod(passwd, 0o600)
    conf = dir / "mosquitto.conf"
    conf.write_text("\n".join([
        "per_listener_settings false",
        "allow_anonymous false",
        f"password_file {passwd}",
        "persistence false",
        "log_dest stderr",
        f"listener {port} {bind}",
        f"listener {ws_port} {bind}",
        "protocol websockets",
    ]) + "\n")
    return conf


def _free_port(bind: str) -> int:
    with socket.socket() as s:
        s.bind((bind if bind != "0.0.0.0" else "127.0.0.1", 0))
        return s.getsockname()[1]


def _accepts(host: str, port: int) -> bool:
    try:
        with socket.create_connection((host, port), timeout=0.2):
            return True
    except OSError:
        return False


def start(dir: Path, port: int = 0, ws_port: int = 0, user: str = "coolherd", password: str | None = None,
          bind: str = "127.0.0.1") -> Broker:
    exe = shutil.which("mosquitto") or ("/usr/sbin/mosquitto" if Path("/usr/sbin/mosquitto").exists() else None)
    if exe is None:
        raise LinkError("mosquitto not found: install the mosquitto package")
    dir = Path(dir)
    port = port or _free_port(bind)
    ws_port = ws_port or _free_port(bind)
    password = password if password is not None else secrets.token_hex(16)
    conf = write_config(dir, port, ws_port, user, password, bind)
    log = open(dir / "mosquitto.log", "wb")
    proc = subprocess.Popen([exe, "-c", str(conf)], stdout=log, stderr=subprocess.STDOUT)
    log.close()
    host = "127.0.0.1" if bind == "0.0.0.0" else bind
    end = time.monotonic() + 5.0
    while time.monotonic() < end:
        if proc.poll() is not None:
            raise LinkError(f"mosquitto exited: {(dir / 'mosquitto.log').read_text(errors='replace')[-500:]}")
        if _accepts(host, port) and _accepts(host, ws_port):
            return Broker(dir, Settings(host, port, user, password, ws_port), proc)
        time.sleep(0.05)
    proc.terminate()
    proc.wait(5)
    raise LinkError(f"mosquitto did not open {host}:{port} and {ws_port} within 5 s")


def stop(b: Broker) -> None:
    if b.proc.poll() is None:
        b.proc.terminate()
        try:
            b.proc.wait(5)
        except subprocess.TimeoutExpired:
            b.proc.kill()
            b.proc.wait(5)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Run a private Mosquitto broker for CoolHerd.")
    ap.add_argument("--dir", required=True)
    ap.add_argument("--bind", default="127.0.0.1")
    ap.add_argument("--port", type=int, default=1883)
    ap.add_argument("--ws-port", type=int, default=9001)
    a = ap.parse_args(argv)
    user, password = os.environ.get("COOLHERD_MQTT_USER"), os.environ.get("COOLHERD_MQTT_PASS")
    if not user or not password:
        print("set COOLHERD_MQTT_USER and COOLHERD_MQTT_PASS", file=sys.stderr)
        return 2
    b = start(Path(a.dir), a.port, a.ws_port, user, password, a.bind)
    print(f"broker on {a.bind}:{a.port} (MQTT) and {a.bind}:{a.ws_port} (WebSocket); Ctrl-C stops it")
    def _term(_sig, _frame):
        raise KeyboardInterrupt

    signal.signal(signal.SIGTERM, _term)
    try:
        while b.proc.poll() is None:
            time.sleep(0.5)
        print(f"mosquitto exited with {b.proc.returncode}; see {Path(a.dir) / 'mosquitto.log'}", file=sys.stderr)
    except KeyboardInterrupt:
        pass
    finally:
        stop(b)
    return 0


if __name__ == "__main__":
    sys.exit(main())
