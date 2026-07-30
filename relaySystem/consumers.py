# relaySystem/consumers.py
"""
WebSocket consumers for the Relay Monitor System (RMS).

These consumers push real-time data, events and notifications to the
frontend dashboards. They work alongside the MQTT consumer which is
responsible for ingesting the data from the field devices.
"""
import json
import logging
import datetime
from channels.db import database_sync_to_async
from channels.generic.websocket import AsyncWebsocketConsumer
from channels.layers import get_channel_layer
from django.utils import timezone
from asgiref.sync import async_to_sync
from authentications.models import Notification
from authentications.serializers import NotificationSerializer
from .models import Relay, RelayData, AreaOffice

logger = logging.getLogger(__name__)


def send_data_to_clients(relay_code, data):
    """Broadcast a data payload to all clients subscribed to a relay."""
    channel_layer = get_channel_layer()
    async_to_sync(channel_layer.group_send)(
        f"data_{relay_code}",
        {
            "type": "send_data",
            "data": data,
        }
    )


def send_event_to_clients(relay_code, event):
    """Broadcast a relay event to all clients subscribed to a relay."""
    channel_layer = get_channel_layer()
    async_to_sync(channel_layer.group_send)(
        f"data_{relay_code}",
        {
            "type": "send_data",  # Same handler; frontend distinguishes by type
            "data": {"type": "event", "event": event},
        }
    )


class DataConsumer(AsyncWebsocketConsumer):
    """Generic relay-data stream consumer (used by devices / dashboards)."""

    async def connect(self):
        self.group_name = "tx_data"
        await self.channel_layer.group_add(self.group_name, self.channel_name)
        await self.accept()

    async def disconnect(self, close_code):
        await self.channel_layer.group_discard(self.group_name, self.channel_name)

    async def receive(self, text_data):
        """
        Accept data published by external (HTTP/MQTT) sources via
        WebSocket bridge. Persist it as RelayData if it looks valid.
        """
        try:
            my_data = json.loads(text_data)
        except json.JSONDecodeError:
            return

        await self.save_instance(my_data)

    @database_sync_to_async
    def save_instance(self, my_data):
        """Persist a data snapshot received over the WebSocket bridge."""
        try:
            relay = Relay.objects.get(code=my_data.get('relay_code'))
        except Relay.DoesNotExist:
            return

        RelayData.objects.create(
            relay=relay,
            days=my_data.get('days'),
            timestamp=my_data.get('timestamp') or my_data.get('ts'),
            hourly=my_data.get('hourly'),
            voltage_ab=my_data.get('voltage_ab'),
            voltage_bc=my_data.get('voltage_bc'),
            voltage_ca=my_data.get('voltage_ca'),
            current_a=my_data.get('current_a'),
            current_b=my_data.get('current_b'),
            current_c=my_data.get('current_c'),
            active_power=my_data.get('active_power'),
            reactive_power=my_data.get('reactive_power'),
            frequency_hz=my_data.get('frequency_hz'),
            breaker_status=my_data.get('breaker_status', False),
            protocol=my_data.get('protocol', 'modbus_rtu'),
            ingress_transport=my_data.get('ingress_transport') or my_data.get('transport') or 'mqtt',
            buffered=bool(my_data.get('buffered', False)),
            source_device_id=my_data.get('source_device_id') or my_data.get('device_id'),
            radio_route=my_data.get('radio_route') or my_data.get('route'),
            firmware_sequence=my_data.get('firmware_sequence') or my_data.get('sequence'),
        )


class SendDataConsumer(AsyncWebsocketConsumer):
    """Per-relay WebSocket consumer used by the dashboard."""

    async def connect(self):
        self.station_code = self.scope['url_route']['kwargs']['station_code']
        self.room_group_name = f"data_{self.station_code}"
        await self.channel_layer.group_add(
            self.room_group_name, self.channel_name
        )
        await self.accept()
        logger.info('WebSocket connected for relay %s', self.station_code)
        await self.send_latest_snapshot()

    @database_sync_to_async
    def _latest_snapshot(self):
        relay = Relay.objects.filter(code=self.station_code).first()
        if not relay:
            return None
        today = timezone.localdate()
        start = timezone.make_aware(datetime.datetime.combine(today, datetime.time.min))
        end = timezone.make_aware(datetime.datetime.combine(today, datetime.time.max))
        latest = relay.data_points.filter(timestamp__gte=start, timestamp__lte=end).order_by('-timestamp').first()
        if not latest:
            latest = relay.data_points.order_by('-timestamp').first()
        if not latest:
            return None
        return {
            'type': 'data',
            'relay_code': relay.code,
            'protocol': latest.protocol,
            'timestamp': latest.timestamp.isoformat() if latest.timestamp else None,
            'voltage_an': latest.voltage_an,
            'current_a': latest.current_a,
            'active_power': latest.active_power,
            'frequency_hz': latest.frequency_hz,
            'breaker_status': latest.breaker_status,
            'comms_quality': latest.comms_quality,
        }

    async def send_latest_snapshot(self):
        payload = await self._latest_snapshot()
        if payload:
            await self.send(text_data=json.dumps(payload))
            logger.info('Sent initial websocket snapshot for relay %s', self.station_code)

    async def disconnect(self, close_code):
        await self.channel_layer.group_discard(
            self.room_group_name, self.channel_name
        )

    async def send_data(self, event):
        data = event['data']
        await self.send(text_data=json.dumps(data))

    @database_sync_to_async
    def get_relay_code(self, code):
        return Relay.objects.filter(code=code).first()


class NotificationConsumer(AsyncWebsocketConsumer):
    """Push user-targeted notifications in real time."""

    async def connect(self):
        self.user = self.scope["user"]
        if not self.user.is_authenticated:
            await self.close()
            return
        self.group_name = f"notifications_{self.user.id}"
        await self.channel_layer.group_add(self.group_name, self.channel_name)
        await self.accept()

    async def disconnect(self, close_code):
        await self.channel_layer.group_discard(self.group_name, self.channel_name)

    async def receive(self, text_data):
        try:
            data = json.loads(text_data)
        except json.JSONDecodeError:
            return
        if data.get('type') == 'get_notifications':
            await self.send_notifications()

    async def send_notifications(self):
        if self.user.is_superuser:
            notifications = await self.get_all_notifications()
        else:
            notifications = await self.get_user_notifications(self.user)

        await self.send(text_data=json.dumps({'notification': notifications}))

    @database_sync_to_async
    def get_all_notifications(self):
        queryset = Notification.objects.filter(is_read=False).order_by('-timestamp')[:10]
        return NotificationSerializer(queryset, many=True).data

    @database_sync_to_async
    def get_user_notifications(self, user):
        user_area_office = getattr(user, 'area_office', None)
        if not user_area_office:
            return []
        queryset = Notification.objects.filter(
            is_read=False,
            area_office=user_area_office,
        ).order_by('-timestamp')[:10]
        return [
            {
                "id": n.id,
                "message": n.message,
                "station_codes": n.station_codes,
                "area_office": str(n.area_office),
                "time": n.timestamp.strftime('%Y-%m-%d %H:%M:%S'),
            }
            for n in queryset
        ]

