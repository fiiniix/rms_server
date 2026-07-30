# Relay Monitor System (RMS)

The **Relay Monitor System (RMS)** is a Django + Channels + MQTT
backend that monitors **NR Electric PCS-9611** (and compatible)
numerical protection relays deployed in substations. The system
ingests live measurements, fault records and discrete events
from the field, persists them in a relational database, and
exposes a real-time dashboard to operations staff.

This project is the successor of the legacy **DTMS** (Distribution
Transformer Monitoring System). The `authentications` app and
its multi-tenant, multi-company model have been preserved
unchanged so that existing users, companies and roles continue
to work as before.

## Architecture

```
                    +---------------------------+
                    |   Substation (Field)     |
                    |  +---------------------+  |
                    |  |   PCS-9611 Relay    |  |
                    |  +---------------------+  |
                    |  |  Modbus / IEC-103   |  |
                    |  +---------------------+  |
                    |  | Raspberry Pi Pico   |  |
                    |  |  or Arduino Nano    |  |
                    |  +---------------------+  |
                    +-----------+---------------+
                                |
                                | (RS-485, Modbus RTU, IEC-103)
                                v
                +-----------------------------+
                |      MQTT Broker            |
                |  (Mosquitto / EMQX / etc.)  |
                +-------------+---------------+
                              |
                              |  (MQTT)
                              v
                +-----------------------------+
                |   Django + Channels backend |
                |   (this repository)         |
                |                             |
                |  * relaySystem.mqtt_consumer|
                |  * relaySystem.api (HTTPS)  |
                |  * relaySystem.consumers    |
                |    (WebSocket push)         |
                +-------------+---------------+
                              |
                              v
                +-----------------------------+
                |   Dashboard (HTML / Chart.js)|
                +-----------------------------+
```

## What's new compared to DTMS

| Old (DTMS)                       | New (RMS)                                       |
|----------------------------------|-------------------------------------------------|
| `dtms` Django project            | `rms` Django project                            |
| `iotPowerSystem` app             | `relaySystem` app                               |
| `Station` / `Data` models        | `Relay` / `RelayData` + `RelayEvent`, `RelayFaultRecord`, `RelayDevice`, `RelayCommand` |
| Single protocol                  | Modbus RTU **and** IEC 60870-103                |
| Direct HTTP upload               | MQTT broker + REST/HTTP fallback                |
| Domain `dtms.fiiniix.com`        | Domain `rms.fiiniix.com` (DTMS still accepted)  |
| `authentications` app            | **Unchanged**                                   |

## Repository layout

```
.
├── authentications/        # multi-tenant user / company / RBAC (unchanged)
├── relaySystem/            # relay models, views, REST API, MQTT consumer,
│   │                       # Modbus / IEC-103 protocol code
│   ├── api/                # REST API (ingest + read)
│   ├── protocols/          # modbus.py + iec103.py
│   ├── mqtt_consumer.py    # MQTT bridge
│   ├── signals.py          # notification triggers
│   ├── consumers.py        # WebSocket consumers
│   └── models.py           # Relay, RelayData, RelayEvent, RelayFaultRecord
├── rms/                    # Django project (settings, urls, asgi, wsgi)
├── message/                # messaging app (unchanged)
├── templates/              # HTML templates
├── static/                 # static files
├── firmware/               # firmware for the field devices
│   ├── pico/               # MicroPython firmware for the Raspberry Pi Pico
│   └── nano/               # Arduino sketches for the Arduino Nano
├── manage.py
├── requirements.txt
└── README.md
```

## Launch paths

You can run the realtime stack in either of these two ways:

- `launch/native-redis7/` for a normal local setup with Redis 7 installed on the machine
- `launch/docker/` for a Docker-backed Redis 7 container

The application expects Redis 7 or newer for Channels/WebSocket fan-out.

A single-command launcher is also available at `launch_all.py`:

```bash
python launch_all.py
python launch_all.py --mode docker
```

## Quick start (development)

1.  Create and activate a Python 3.10+ virtualenv::

        python -m venv .venv
        .venv\Scripts\activate     # Windows
        source .venv/bin/activate  # Linux / macOS

2.  Install dependencies::

        pip install -r requirements.txt

3.  Apply migrations::

        python manage.py migrate

4.  Create a superuser::

        python manage.py createsuperuser

5.  Start an MQTT broker (Mosquitto example)::

        docker run --rm -it -p 1883:1883 eclipse-mosquitto:2

6.  Start the MQTT consumer (in a second terminal)::

        python manage.py runmqtt

7.  Start the Django server::

        python manage.py runserver

8.  Browse to <http://localhost:8000> and log in.

## Adding a new PCS-9611 relay

1.  Log in as a superuser.
2.  Go to **Admin → Relay → Add Relay** and fill in the relay
    metadata (code, model, function, area office, etc.) and
    the communication parameters (Modbus slave ID, IEC-103
    link address, serial port, baud rate, etc.).
3.  Register the field device (Raspberry Pi Pico or Arduino
    Nano) in **Admin → Relay Device** so the server can mark
    it as online and report its last-seen time.
4.  Flash the firmware in `firmware/pico/` (or
    `firmware/nano/rms_relay_mqtt/`) with the relay's code
    and your company's `slug`.

The relay will start streaming data within seconds.

## API

The REST API is mounted under `/api/v1/`:

| Endpoint                                       | Description                                   |
|------------------------------------------------|-----------------------------------------------|
| `GET  /api/v1/health/`                         | Liveness probe                                |
| `POST /api/v1/ingest/data/`                    | HTTP fallback for non-MQTT devices            |
| `POST /api/v1/ingest/event/`                   | HTTP fallback for relay events                |
| `GET  /api/v1/relays/`                         | List relays the user can see                  |
| `GET  /api/v1/relays/<code>/`                  | Relay details                                 |
| `GET  /api/v1/relays/<code>/latest/`           | Latest measurement snapshot                   |
| `GET  /api/v1/relays/<code>/data/`             | Historical measurements (most recent first)   |
| `GET  /api/v1/relays/<code>/events/`           | Event log (trips, alarms, ...)                |
| `GET  /api/v1/relays/<code>/faults/`           | Fault-record metadata (with COMTRADE links)   |
| `GET  /api/v1/devices/`                        | Field-device inventory and last-seen status   |

The ingest endpoints accept a shared `X-RMS-Token` header
(defined in `settings.MQTT_INGEST_TOKEN`) so devices do not
need per-device user accounts.

## MQTT topic structure

The field devices publish to::

    rms/{company_slug}/{relay_code}/{protocol}/{data_type}

where:

* `company_slug` - the `Company.slug` of the relay's owning company
* `relay_code`   - the `Relay.code` (matches the field-device config)
* `protocol`     - one of `modbus_rtu`, `modbus_tcp`, `iec_103`
* `data_type`    - hardware publishes `data`, `event`, `fault`, `status`, and `command_ack`; the server publishes `command`

The payload is a JSON object whose keys match the corresponding
Django model field names (see `relaySystem/models.py`).


## MQTT communication roles

RMS uses MQTT for both telemetry and relay operation commands:

* Cloud MQTT broker: Mosquitto, EMQX, HiveMQ, or another MQTT broker reachable by the hardware and Django server.
* Hardware client: each single relay gateway or multi-relay collector connects to the broker and publishes telemetry/status.
* Django bridge client: `python manage.py runmqtt` connects to the same broker, subscribes to `rms/#`, saves data to the database, and broadcasts updates to the GUI through WebSockets.
* Control path: the REST/API command endpoint publishes `command` messages to the broker; hardware subscribes to its own command topic and responds on `command_ack`.

Command topic::

    rms/{company_slug}/{relay_code}/{protocol}/command

Command acknowledgement topic::

    rms/{company_slug}/{relay_code}/{protocol}/command_ack

The command acknowledgement payload should include `command_id`, plus optional `ok`/`success`, `message`, and any relay response fields.


## MQTT + Radio DNP3 fallback

RMS supports a hybrid field transport design:

* MQTT is the primary cloud path from hardware to server.
* Radio DNP3 is the local fallback path between stations when internet is down.
* Firmware should securely broadcast buffered packets only to trusted station nodes.
* A station that has network access can replay buffered samples to RMS through the normal MQTT topic.

When firmware replays or forwards a sample, include these payload fields so RMS can store the delivery history:

```json
{
  "ingress_transport": "radio_dnp3_replay",
  "buffered": true,
  "source_device_id": "rms-gateway-001",
  "radio_route": "AEDC-STATION-001>AEDC-STATION-002>MQTT",
  "firmware_sequence": "rms-gateway-001-10422"
}
```

Live MQTT samples should use `ingress_transport: "mqtt"` and `buffered: false`.

## Firmware

Two field-firmware families are provided:

* `firmware/pico/`   - MicroPython for the **Raspberry Pi Pico** (or Pico W)
* `firmware/nano/`   - Arduino sketches for the **Arduino Nano**
  (HTTP and MQTT variants)

See the per-directory README for wiring diagrams, flashing
instructions, and payload documentation.

## License

This project is released under the MIT License.

## Author

Fiiniix Engineering — <eng@fiiniix.com>



