"""
relaySystem/api/urls.py
"""
from django.urls import path
from . import views

app_name = 'relay_api'

urlpatterns = [
    # Health
    path('health/', views.HealthCheckView.as_view(), name='health'),

    # ADAQAC desktop app
    path('desktop/login/', views.DesktopLoginView.as_view(), name='desktop-login'),
    path('desktop/activity/', views.DesktopActivitySyncView.as_view(), name='desktop-activity'),

    # Ingestion (device -> server)
    path('ingest/data/', views.IngestDataView.as_view(), name='ingest-data'),
    path('ingest/event/', views.IngestEventView.as_view(), name='ingest-event'),

    # Catalog
    path('relays/', views.RelayListAPIView.as_view(), name='relay-list'),
    path('relays/<slug:code>/', views.RelayDetailAPIView.as_view(),
         name='relay-detail'),
    path('relays/<slug:code>/latest/', views.RelayLatestDataAPIView.as_view(),
         name='relay-latest'),
    path('relays/<slug:code>/data/', views.RelayDataListAPIView.as_view(),
         name='relay-data'),
    path('relays/<slug:code>/events/', views.RelayEventListAPIView.as_view(),
         name='relay-events'),
    path('relays/<slug:code>/faults/', views.RelayFaultListAPIView.as_view(),
         name='relay-faults'),
    path('relays/<slug:code>/command/', views.RelayCommandAPIView.as_view(),
         name='relay-command'),

    # Field devices
    path('devices/', views.RelayDeviceListAPIView.as_view(), name='device-list'),

    # External app / hardware integration
    path('integration/api-keys/', views.ExternalApiKeyListCreateAPIView.as_view(),
         name='external-api-key-list'),
    path('integration/mqtt-profiles/', views.MqttIntegrationProfileListCreateAPIView.as_view(),
         name='mqtt-profile-list'),
    path('integration/mqtt-profiles/<int:pk>/', views.MqttIntegrationProfileDetailAPIView.as_view(),
         name='mqtt-profile-detail'),
]

