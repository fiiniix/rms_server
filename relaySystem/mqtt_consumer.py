"""
relaySystem/mqtt_consumer.py

MQTT bridge for the Relay Monitor System (RMS).

This module subscribes to the MQTT broker, receives the JSON payloads
published by the field devices (Raspberry Pi Pico / Arduino Nano),
persists them as RelayData / RelayEvent / RelayFaultRecord and
broadcasts the values to any connected WebSocket clients.

The MQTT topic structure expected is::

    rms/{company_slug}/{relay_code}/{protocol}/{data_type}

where::

    data_type  in {data, event, fault, status}
    protocol   in {modbus_rtu, iec_103, modbus_tcp, ...}

The payload itself is a JSON object whose keys correspond to the
fields of the corresponding Django model.

Usage
-----
Run this consumer as a separate process::

    python manage.py runmqtt

or as a stand-alone script::

    DJANGO_SETTINGS_MODULE=rms.settings python -m relaySystem.mqtt_consumer

The consumer is non-blocking (uses paho-mqtt's threaded loop) so it
can be started in the same process as the ASGI server for
development, or in a dedicated container in production.
"""
import json
import logging
import signal
import sys
import time
from datetime import datetime, date, time as dtime
from django.utils import timezone

import paho.mqtt.client as mqtt

from django.conf import settings

logger = logging.getLogger('mqtt')


# ---------------------------------------------------------------------------
# Topic parsing
# ---------------------------------------------------------------------------
def parse_topic(topic: str):
    """
    Parse an MQTT topic into a dict.

    Example:
        'rms/aedc/PCS-9611-A/modbus_rtu/data'
        -> {
            'root': 'rms',
            'company_slug': 'aedc',
            'relay_code': 'PCS-9611-A',
            'protocol': 'modbus_rtu',
            'data_type': 'data',
        }
    """
    parts = topic.split('/')
    out = {
        'root': parts[0] if len(parts) > 0 else None,
        'company_slug': parts[1] if len(parts) > 1 else None,
        'relay_code': parts[2] if len(parts) > 2 else None,
        'protocol': parts[3] if len(parts) > 3 else None,
        'data_type': parts[4] if len(parts) > 4 else None,
    }
    return out


# ---------------------------------------------------------------------------
# Persistence helpers (delayed import to avoid Django setup before run)
# ---------------------------------------------------------------------------
def _import_models():
    from .models import (
        Relay, RelayData, RelayEvent, RelayFaultRecord, RelayDevice,
        RelayCommand,
    )
    return Relay, RelayData, RelayEvent, RelayFaultRecord, RelayDevice, RelayCommand


def persist_data(relay_code: str, payload: dict, protocol: str):
    """Persist a periodic measurement snapshot."""
    Relay, RelayData, *_ = _import_models()
    try:
        relay = Relay.objects.get(code=relay_code)
    except Relay.DoesNotExist:
        logger.warning("Unknown relay code '%s', dropping data point", relay_code)
        return

    ts = payload.get('timestamp')
    if isinstance(ts, str):
        try:
            ts_dt = datetime.fromisoformat(ts.replace('Z', '+00:00'))
        except ValueError:
            ts_dt = timezone.now()
    elif isinstance(ts, (int, float)):
        ts_dt = datetime.fromtimestamp(ts, tz=timezone.utc)
    else:
        ts_dt = timezone.now()

    RelayData.objects.create(
        relay=relay,
        days=ts_dt.date(),
        hourly=ts_dt.time(),
        timestamp=ts_dt,
        protocol=protocol,
        ingress_transport=payload.get('ingress_transport') or payload.get('transport') or 'mqtt',
        buffered=bool(payload.get('buffered', payload.get('store_and_forward', False))),
        source_device_id=payload.get('source_device_id') or payload.get('device_id'),
        radio_route=payload.get('radio_route') or payload.get('route'),
        firmware_sequence=payload.get('firmware_sequence') or payload.get('sequence'),
        # Voltages
        voltage_ab=payload.get('voltage_ab'),
        voltage_bc=payload.get('voltage_bc'),
        voltage_ca=payload.get('voltage_ca'),
        voltage_an=payload.get('voltage_an') or payload.get('ua'),
        voltage_bn=payload.get('voltage_bn') or payload.get('ub'),
        voltage_cn=payload.get('voltage_cn') or payload.get('uc'),
        # Currents
        current_a=payload.get('current_a') or payload.get('ia'),
        current_b=payload.get('current_b') or payload.get('ib'),
        current_c=payload.get('current_c') or payload.get('ic'),
        current_neutral=payload.get('current_neutral') or payload.get('in'),
        # Power
        active_power=payload.get('active_power') or payload.get('p'),
        reactive_power=payload.get('reactive_power') or payload.get('q'),
        apparent_power=payload.get('apparent_power') or payload.get('s'),
        power_factor=payload.get('power_factor') or payload.get('pf'),
        # Frequency / demand / energy
        frequency_hz=payload.get('frequency_hz') or payload.get('freq'),
        active_power_demand=payload.get('active_power_demand') or payload.get('p_demand'),
        reactive_power_demand=payload.get('reactive_power_demand') or payload.get('q_demand'),
        active_energy_import=payload.get('active_energy_import') or payload.get('kwh_imp'),
        active_energy_export=payload.get('active_energy_export') or payload.get('kwh_exp'),
        reactive_energy_import=payload.get('reactive_energy_import') or payload.get('kvarh_imp'),
        reactive_energy_export=payload.get('reactive_energy_export') or payload.get('kvarh_exp'),
        # Status bits
        breaker_status=bool(payload.get('breaker_status', payload.get('breaker_closed', False))),
        breaker_trip_coil_healthy=bool(payload.get('breaker_trip_coil_healthy', True)),
        breaker_close_coil_healthy=bool(payload.get('breaker_close_coil_healthy', True)),
        spring_charged=bool(payload.get('spring_charged', True)),
        sf6_pressure_ok=bool(payload.get('sf6_pressure_ok', True)),
        # Pickup / trip
        pickup_overcurrent=bool(payload.get('pickup_overcurrent', False)),
        pickup_distance=bool(payload.get('pickup_distance', False)),
        pickup_differential=bool(payload.get('pickup_differential', False)),
        pickup_earth_fault=bool(payload.get('pickup_earth_fault', False)),
        pickup_undervoltage=bool(payload.get('pickup_undervoltage', False)),
        pickup_overvoltage=bool(payload.get('pickup_overvoltage', False)),
        pickup_frequency=bool(payload.get('pickup_frequency', False)),
        trip_general=bool(payload.get('trip_general', False)),
        # Diagnostics
        relay_temperature_c=payload.get('relay_temperature_c'),
        battery_voltage=payload.get('battery_voltage'),
        self_test_ok=bool(payload.get('self_test_ok', True)),
        comms_quality=float(payload.get('comms_quality', 100.0)),
    )
    logger.info("Persisted data for %s @ %s", relay_code, ts_dt.isoformat())



def persist_event(relay_code: str, payload: dict, protocol: str):
    """Persist a discrete event coming from a relay."""
    Relay, _, RelayEvent, *_ = _import_models()
    try:
        relay = Relay.objects.get(code=relay_code)
    except Relay.DoesNotExist:
        logger.warning("Unknown relay code '%s', dropping event", relay_code)
        return

    ts = payload.get('timestamp')
    if isinstance(ts, str):
        try:
            ts_dt = datetime.fromisoformat(ts.replace('Z', '+00:00'))
        except ValueError:
            ts_dt = timezone.now()
    elif isinstance(ts, (int, float)):
        ts_dt = datetime.fromtimestamp(ts, tz=timezone.utc)
    else:
        ts_dt = timezone.now()

    event = RelayEvent.objects.create(
        relay=relay,
        event_type=payload.get('event_type', 'other'),
        severity=payload.get('severity', 'info'),
        description=payload.get('description', ''),
        function_code=str(payload.get('function_code', '')),
        raw_payload=payload,
        timestamp=ts_dt,
    )
    logger.info("Persisted event %s for %s @ %s",
                event.event_type, relay_code, ts_dt.isoformat())



def persist_fault(relay_code: str, payload: dict, protocol: str):
    """Persist a fault-record metadata entry."""
    Relay, _, _, RelayFaultRecord, *_ = _import_models()
    try:
        relay = Relay.objects.get(code=relay_code)
    except Relay.DoesNotExist:
        logger.warning("Unknown relay code '%s', dropping fault record", relay_code)
        return

    def parse_dt(v):
        if not v:
            return None
        if isinstance(v, str):
            try:
                return datetime.fromisoformat(v.replace('Z', '+00:00'))
            except ValueError:
                return None
        if isinstance(v, (int, float)):
            return datetime.fromtimestamp(v, tz=timezone.utc)
        return None

    started_at = parse_dt(payload.get('started_at')) or timezone.now()
    cleared_at = parse_dt(payload.get('cleared_at'))

    RelayFaultRecord.objects.update_or_create(
        relay=relay,
        fault_number=int(payload.get('fault_number', 0)),
        defaults={
            'started_at': started_at,
            'cleared_at': cleared_at,
            'duration_ms': payload.get('duration_ms'),
            'fault_type': payload.get('fault_type'),
            'fault_location_km': payload.get('fault_location_km'),
            'fault_current_a': payload.get('fault_current_a'),
            'fault_voltage_kv': payload.get('fault_voltage_kv'),
            'phases_involved': payload.get('phases_involved'),
            'triggered_protection': payload.get('triggered_protection'),
            'raw_payload': payload,
        },
    )
    logger.info("Persisted fault record #%s for %s",
                payload.get('fault_number'), relay_code)


def persist_status(relay_code: str, payload: dict, protocol: str):
    """Update the device (gateway) last-seen status / online flag."""
    Relay, _, _, _, RelayDevice, _ = _import_models()
    device_id = payload.get('device_id')
    if not device_id:
        return
    RelayDevice.objects.filter(device_id=device_id).update(
        last_seen=timezone.now(),
        is_online=bool(payload.get('online', True)),
        ip_address=payload.get('ip_address') or None,
        firmware_version=payload.get('firmware_version') or None,
    )


def persist_command_ack(relay_code: str, payload: dict, protocol: str):
    """Persist a hardware acknowledgement for a command sent over MQTT."""
    Relay, _, _, _, _, RelayCommand = _import_models()
    command_id = payload.get('command_id')
    if not command_id:
        logger.warning("Command acknowledgement for %s missing command_id", relay_code)
        return

    try:
        command = RelayCommand.objects.select_related('relay').get(
            id=command_id,
            relay__code=relay_code,
        )
    except RelayCommand.DoesNotExist:
        logger.warning("Unknown command acknowledgement id=%s relay=%s", command_id, relay_code)
        return

    ok = payload.get('ok', payload.get('success', True))
    command.status = 'acked' if ok else 'failed'
    command.response = payload.get('message') or payload.get('response') or json.dumps(payload)
    command.response_at = timezone.now()
    command.save(update_fields=['status', 'response', 'response_at'])
    logger.info("Command %s for %s acknowledged as %s", command_id, relay_code, command.status)

# ---------------------------------------------------------------------------
# MQTT client glue
# ---------------------------------------------------------------------------
def _on_connect(client, userdata, flags, rc, properties=None):
    if rc != 0:
        logger.error("MQTT connection failed with rc=%s", rc)
        return
    root = settings.MQTT_TOPIC_ROOT
    client.subscribe(f"{root}/#", qos=1)
    logger.info("Subscribed to %s/#", root)


def _on_message(client, userdata, msg):
    try:
        topic_info = parse_topic(msg.topic)
    except Exception as exc:
        logger.error("Bad topic %r: %s", msg.topic, exc)
        return

    if topic_info['root'] != settings.MQTT_TOPIC_ROOT:
        return
    if not topic_info['relay_code']:
        return
    if not topic_info['data_type']:
        return

    try:
        payload = json.loads(msg.payload.decode('utf-8'))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        logger.error("Bad JSON on %s: %s", msg.topic, exc)
        return

    handler = {
        'data': persist_data,
        'event': persist_event,
        'fault': persist_fault,
        'status': persist_status,
        'command_ack': persist_command_ack,
        'ack': persist_command_ack,
    }.get(topic_info['data_type'])

    if handler is None:
        logger.debug("Ignoring unknown data_type=%s", topic_info['data_type'])
        return

    try:
        handler(topic_info['relay_code'], payload, topic_info['protocol'] or 'unknown')
    except Exception as exc:  # pragma: no cover
        logger.exception("Handler error for %s: %s", msg.topic, exc)


def make_client() -> mqtt.Client:
    cfg = settings.MQTT_BROKER
    client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id=cfg['CLIENT_ID'])
    if cfg.get('USERNAME'):
        client.username_pw_set(cfg['USERNAME'], cfg.get('PASSWORD', ''))
    client.on_connect = _on_connect
    client.on_message = _on_message
    return client


# ---------------------------------------------------------------------------
# Public entry-points
# ---------------------------------------------------------------------------
_keep_running = True


def _stop(signum, frame):
    global _keep_running
    logger.info("Signal %s received, stopping MQTT consumer", signum)
    _keep_running = False


def run():
    """Run the MQTT consumer in the foreground."""
    import django
    if not settings.configured:
        django.setup()

    client = make_client()
    cfg = settings.MQTT_BROKER
    signal.signal(signal.SIGTERM, _stop)
    signal.signal(signal.SIGINT, _stop)
    while _keep_running:
        try:
            client.connect(cfg['HOST'], cfg['PORT'], cfg['KEEPALIVE'])
            client.loop_start()
            while _keep_running:
                time.sleep(1)
            client.loop_stop()
            client.disconnect()
        except Exception as exc:  # pragma: no cover
            logger.error("MQTT connection error: %s; retrying in 5s", exc)
            time.sleep(5)


if __name__ == '__main__':  # pragma: no cover
    import django
    django.setup()
    logging.basicConfig(level=logging.INFO)
    run()
    sys.exit(0)




