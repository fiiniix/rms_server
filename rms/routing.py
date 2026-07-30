# rms/routing.py
# WebSocket routing for the Relay Monitor System (RMS).
# These endpoints stream real-time relay data, status events, and notifications
# from the PCS-9611 relays to the frontend dashboard.
from django.urls import re_path, path
from relaySystem.consumers import DataConsumer, SendDataConsumer, NotificationConsumer

websocket_urlpatterns = [
    # User-targeted notifications
    re_path(r'ws/notifications/$', NotificationConsumer.as_asgi()),
    # Generic relay data stream (no specific relay)
    re_path(r'ws/tx-data/', DataConsumer.as_asgi()),
    # Per-relay data stream
    path(r'ws/data/<str:station_code>/', SendDataConsumer.as_asgi()),
    # Per-relay event stream (trips, faults, alarms)
    path(r'ws/relay/<str:station_code>/events/', SendDataConsumer.as_asgi()),
]
