"""
relaySystem/signals.py

Signal handlers for the Relay Monitor System.

When a new RelayData is created, we:
  * broadcast a WebSocket message to all subscribers,
  * (optionally) raise a Notification for the relay's area office
    when the value exceeds a configurable threshold.
"""
import logging
from django.db.models.signals import post_save
from django.dispatch import receiver
from django.utils import timezone
from channels.layers import get_channel_layer
from asgiref.sync import async_to_sync

from .models import RelayData, RelayEvent

logger = logging.getLogger('relaySystem')


def _broadcast_relay_update(relay_code, payload, message_type='data'):
    try:
        channel_layer = get_channel_layer()
        if not channel_layer:
            return
        async_to_sync(channel_layer.group_send)(
            f'data_{relay_code}',
            {
                'type': 'send_data',
                'data': {'type': message_type, **payload},
            },
        )
        logger.debug('Broadcast websocket update for relay %s (%s)', relay_code, message_type)
    except Exception as exc:  # pragma: no cover
        logger.debug('Could not broadcast websocket update: %s', exc)


@receiver(post_save, sender=RelayData)
def relay_data_saved(sender, instance, created, **kwargs):
    """Push live relay data to websocket clients and raise alerts when needed."""
    _broadcast_relay_update(instance.relay.code, {
        'relay_code': instance.relay.code,
        'protocol': instance.protocol,
        'timestamp': instance.timestamp.isoformat() if instance.timestamp else None,
        'voltage_ab': instance.voltage_ab,
        'voltage_bc': instance.voltage_bc,
        'voltage_ca': instance.voltage_ca,
        'voltage_an': instance.voltage_an,
        'voltage_bn': instance.voltage_bn,
        'voltage_cn': instance.voltage_cn,
        'current_a': instance.current_a,
        'current_b': instance.current_b,
        'current_c': instance.current_c,
        'active_power': instance.active_power,
        'reactive_power': instance.reactive_power,
        'apparent_power': instance.apparent_power,
        'frequency_hz': instance.frequency_hz,
        'breaker_status': instance.breaker_status,
        'comms_quality': instance.comms_quality,
        'relay_temperature_c': instance.relay_temperature_c,
    })
    if not created:
        return

    if instance.trip_general or instance.pickup_earth_fault or instance.pickup_distance:
        try:
            from authentications.models import Notification
            severity_messages = []
            if instance.trip_general:
                severity_messages.append("TRIP")
            if instance.pickup_earth_fault:
                severity_messages.append("Earth-fault pickup")
            if instance.pickup_distance:
                severity_messages.append("Distance (impedance) pickup")
            if instance.pickup_differential:
                severity_messages.append("Differential pickup")
            description = ", ".join(severity_messages)
            Notification.objects.create(
                message=(f"[{instance.relay.code}] {description} @ "
                         f"{instance.timestamp.strftime('%Y-%m-%d %H:%M:%S')}"),
                station_codes=instance.relay.code,
                area_office=instance.relay.area_office,
            )
        except Exception as exc:  # pragma: no cover
            logger.debug("Could not create Notification: %s", exc)


@receiver(post_save, sender=RelayEvent)
def relay_event_saved(sender, instance, created, **kwargs):
    """When a critical event is received, create a Notification."""
    _broadcast_relay_update(instance.relay.code, {
        'relay_code': instance.relay.code,
        'event_type': instance.event_type,
        'severity': instance.severity,
        'description': instance.description,
        'timestamp': instance.timestamp.isoformat() if instance.timestamp else None,
    }, message_type='event')
    if not created or instance.severity != 'critical':
        return
    try:
        from authentications.models import Notification
        Notification.objects.create(
            message=(f"[{instance.relay.code}] {instance.get_event_type_display()} "
                     f"@ {instance.timestamp.strftime('%Y-%m-%d %H:%M:%S')}"),
            station_codes=instance.relay.code,
            area_office=instance.relay.area_office,
        )
    except Exception as exc:  # pragma: no cover
        logger.debug("Could not create Notification: %s", exc)
