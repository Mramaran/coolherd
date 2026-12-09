"""Connection settings, topic names and a thin paho-mqtt wrapper (design 4.3, 4.10). QoS 0 everywhere."""
import os
import queue
import threading
from dataclasses import dataclass

import paho.mqtt.client as paho

NAMES = ("in", "tel", "evt", "log", "stat", "lwt", "ctx")


class LinkError(RuntimeError):
    pass


@dataclass(frozen=True)
class Settings:
    host: str
    port: int
    user: str
    password: str
    ws_port: int | None = None


def from_env() -> Settings:
    user = os.environ.get("COOLHERD_MQTT_USER")
    if not user:
        raise LinkError("COOLHERD_MQTT_USER is not set")
    password = os.environ.get("COOLHERD_MQTT_PASS")
    if not password:
        raise LinkError("COOLHERD_MQTT_PASS is not set")
    host = os.environ.get("COOLHERD_MQTT_HOST", "127.0.0.1")
    try:
        port = int(os.environ.get("COOLHERD_MQTT_PORT", "1883"))
    except ValueError:
        raise LinkError("COOLHERD_MQTT_PORT is not a number") from None
    return Settings(host, port, user, password)


def topic(user: str, name: str) -> str:
    if name not in NAMES:
        raise ValueError(f"unknown topic name {name!r}")
    if not user or any(c in user for c in "/+#") or any(c.isspace() for c in user):
        raise ValueError(f"user name {user!r} cannot be a topic level")
    return f"{user}/ch/{name}"


class Link:
    def __init__(self, settings: Settings, client_id: str, will: tuple[str, str] | None = None,
                 transport: str = "tcp"):
        self.settings = settings
        self._client_id = client_id
        self._will = will
        self._transport = transport
        self._prefix = topic(settings.user, "in")[:-2]          # "<user>/ch/"
        self._q: queue.Queue[tuple[str, str]] = queue.Queue()
        self._lock = threading.Lock()
        self._started = False
        self._subscribe: tuple[str, ...] = ()
        self.lost = threading.Event()        # set when the broker connection drops without stop() or abort()
        self._c = self._client()

    def _client(self):
        self._connected = threading.Event()
        self._subscribed = threading.Event()
        self._pending_subs = 0
        self._refusal: str | None = None
        self._closing = False
        c = paho.Client(paho.CallbackAPIVersion.VERSION2, client_id=self._client_id, transport=self._transport,
                        reconnect_on_failure=False)
        c.username_pw_set(self.settings.user, self.settings.password)
        if self._will is not None:
            c.will_set(topic(self.settings.user, self._will[0]), self._will[1], qos=0, retain=True)
        c.on_connect = self._on_connect
        c.on_message = self._on_message
        c.on_subscribe = self._on_subscribe
        c.on_disconnect = self._on_disconnect
        return c

    def _on_disconnect(self, _client, _userdata, _flags, _reason_code, _properties):
        if not self._closing and self._connected.is_set():
            self.lost.set()

    def reconnect(self, timeout: float = 2.0) -> bool:
        """After lost: one attempt with a fresh client and the same subscriptions. True when connected again."""
        try:
            self._c.loop_stop()
        except Exception:
            pass
        self._started = False
        self._c = self._client()
        try:
            self.start(self._subscribe, timeout)
        except LinkError:
            return False
        self.lost.clear()
        return True

    # paho callbacks (version 2 API)
    def _on_connect(self, _client, _userdata, _flags, reason_code, _properties):
        if reason_code.is_failure:
            self._refusal = str(reason_code)
        self._connected.set()

    def _on_subscribe(self, _client, _userdata, _mid, _reason_codes, _properties):
        with self._lock:
            self._pending_subs -= 1
            if self._pending_subs <= 0:
                self._subscribed.set()

    def _on_message(self, _client, _userdata, msg):
        if not msg.topic.startswith(self._prefix):
            return
        name = msg.topic[len(self._prefix):]
        if name not in NAMES:
            return
        try:
            line = msg.payload.decode("ascii")
        except UnicodeDecodeError:
            return
        self._q.put((name, line))

    def start(self, subscribe: tuple[str, ...] = (), timeout: float = 5.0) -> None:
        s = self.settings
        self._subscribe = tuple(subscribe)
        port = s.ws_port if self._transport == "websockets" else s.port
        if port is None:
            raise LinkError("no WebSocket port in the settings")
        topics = [topic(s.user, n) for n in subscribe]
        try:
            self._c.connect(s.host, port, keepalive=30)
        except OSError:
            raise LinkError(f"no broker at {s.host}:{port}") from None
        self._c.loop_start()
        self._started = True
        if not self._connected.wait(timeout):
            self._halt()
            raise LinkError(f"no broker at {s.host}:{port}")
        if self._refusal is not None:
            self._halt()
            raise LinkError(f"broker refused the connection: {self._refusal}")
        if topics:
            with self._lock:
                self._pending_subs = len(topics)
            for t in topics:
                self._c.subscribe(t, qos=0)
            if not self._subscribed.wait(timeout):
                self._halt()
                raise LinkError(f"subscription to {', '.join(subscribe)} not confirmed")

    def _halt(self):
        self._closing = True
        try:
            self._c.disconnect()
        finally:
            self._c.loop_stop()
            self._started = False

    def publish(self, name: str, line: str, retain: bool = False) -> paho.MQTTMessageInfo:
        """Queues the message; call wait_for_publish() on the result to know it has been written out."""
        # A retained message is state that a later subscriber must see, so it goes at QoS 1 and this waits for
        # the broker's PUBACK, which comes only after the broker has stored it. Subscribers (QoS 0) see no difference.
        info = self._c.publish(topic(self.settings.user, name), line, qos=1 if retain else 0, retain=retain)
        if retain and self._started and not self.lost.is_set():
            try:
                info.wait_for_publish(2.0)
            except (RuntimeError, ValueError):
                pass
        return info

    def get(self, timeout: float) -> tuple[str, str] | None:
        try:
            return self._q.get(timeout=timeout)
        except queue.Empty:
            return None

    def stop(self) -> None:
        if self._started:
            self._halt()

    def abort(self) -> None:
        """Close the socket without DISCONNECT, as a dead process would: the broker publishes the last-will."""
        if not self._started:
            return
        self._closing = True
        sock = self._c.socket()
        self._c.loop_stop()
        self._started = False
        if sock is not None:
            try:
                sock.close()
            except OSError:
                pass
