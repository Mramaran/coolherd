# Running the MQTT loop: broker, emulator, twin, logger, dashboard

Everything here runs on one PC with no board. The emulator (`fw=emu-0.2`) stands in for the RA6E2; the firmware of
Plan 3 replaces it and nothing on the PC changes. Every file and panel is labelled from the `fw` prefix and the source
letter; nothing produced here is a measurement.

## 1. Settings, in every terminal

Nothing secret is in the repository. Choose a user name and a password and set them in each terminal you use:

```bash
export COOLHERD_MQTT_USER=coolherd
export COOLHERD_MQTT_PASS='choose-a-password'
# optional: COOLHERD_MQTT_HOST (default 127.0.0.1), COOLHERD_MQTT_PORT (default 1883)
```

The user name is also the first topic level: the board's topics are `<user>/ch/in`, `/tel`, `/evt`, `/log`, `/stat`, `/lwt`.

## 2. Stop the system broker, by hand

The distribution's Mosquitto service already holds 127.0.0.1:1883. The demo broker needs that port, so stop the
service yourself first (nothing in this repository runs sudo):

```bash
sudo systemctl stop mosquitto
```

Start it again when you are done (section 7).

## 3. AppArmor, once per machine

Ubuntu confines `/usr/sbin/mosquitto` with an AppArmor profile that lets it read only `/etc/mosquitto`. The private
brokers (the test fixture and `make broker`) keep their configuration and password file under `build/`, so the profile
needs two local additions, made once by a person:

```bash
echo 'owner /home/mrmaran/mrmaran/Hacakthon/VLSID/build/** r,' | sudo tee -a /etc/apparmor.d/local/mosquitto
echo 'signal (receive) set=(term, int, kill),' | sudo tee -a /etc/apparmor.d/local/mosquitto
sudo apparmor_parser -r /etc/apparmor.d/mosquitto
```

Use the absolute path of your own checkout in the first line. The first rule lets a broker you start read files you own
under `build/`; the second lets the tests stop the broker they started. Without them `make test` fails with
"Unable to open config file", or leaves a test broker running.

## 4. Start the pieces, one terminal each

```bash
make broker       # MQTT on 0.0.0.0:1883, WebSocket on 0.0.0.0:9001, user and password from the environment
make emu          # the emulator, flash kept in build/emu.flash (stop and start = a power cycle)
make dashboard    # serves dashboard/ on http://<this PC>:8000
```

`make broker` listens on all interfaces so that a phone can reach it; anonymous access is off.
The emulator has no sensor: in REAL it reports a sensor fault, which is the truth. `.venv/bin/python -m host.link.emu
--real 25.0:50.0` gives it a constant bench value, and everything downstream still says EMULATOR.

## 5. Twin and logger

```bash
# a paced run for watching the dashboard (20 x real time)
.venv/bin/python -m host.link.twin --weather data/weather/chennai_2022-05-01.csv --shed demo --ctl coolherd \
    --days 0.25 --seed 1 --speed 20 --out results/demo.csv

# the logger: stores log blocks, acknowledges them, gives an unsynced board the time; writes CSV on Ctrl-C
.venv/bin/python -m host.link.logger --out results/log/coolherd
.venv/bin/python -m host.link.logger --out results/log/coolherd --verify --slots 1834878 1834973
```

The twin prints the number of rows and resends and the round trip (median, 95th percentile, maximum). With the emulator
these are PC-to-PC figures; they say nothing about the board. A run that stops early leaves a trace whose first line
starts `# INCOMPLETE`.

## 6. The dashboard, on this PC or a phone

Open `http://localhost:8000/` (or `http://<PC address>:8000/` from a phone on the same hotspot; find the address with
`ip -4 addr`). Type the broker host (the same PC address), WebSocket port 9001, and the user name and password; they are
kept for the browser session only. Add `?controls=1` to the address for the demo buttons (source, controller,
sensor fault, sync). Without it the page only reads.

The banner names what is behind the data: `SIMULATED SHED · CONTROLLER EMULATED ON PC` for the emulator in SIM,
`EMULATOR · NO SENSOR` for the emulator in REAL. Tamil and Hindi texts are drafts and are marked "draft translation"
until a native reader reviews them.

## 7. Afterwards

Stop each `make` target with Ctrl-C, then start the system broker again:

```bash
sudo systemctl start mosquitto
```
