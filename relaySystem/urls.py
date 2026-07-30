"""
relaySystem/urls.py
"""
from django.urls import path
from . import views

app_name = 'relaysystem'

urlpatterns = [
    # Dashboard
    path('', views.index, name='home'),
    path('search', views.search_relay, name='relay-search'),
    path('search', views.search_relay, name='station-search'),  # legacy alias
    path('detail/<slug:slug>/', views.relay_detail, name='relay_detail'),
    path('relay-edit/<slug:slug>/', views.relay_edit, name='relay-edit'),
    path('relay-edit/<slug:slug>/', views.relay_edit, name='station-edit'),  # legacy alias
    path('collector-edit/<int:device_id>/', views.relay_device_edit, name='collector-edit'),
    path('relay-location/<slug:slug>/', views.relay_location, name='relay-location'),

    # Data endpoints (used by the dashboard)
    path('auto/<slug:slug>', views.auto_upload, name='auto'),
    path('spsdetail/<slug:slug>/', views.get_relay_latest, name='relay_data'),
    path('spsdetail/<slug:slug>/', views.get_relay_latest, name='sps_data'),  # legacy alias
    path('spspage/<slug:slug>/', views.relay_data_detail, name='relay_data_page'),
    path('spspage/<slug:slug>/', views.relay_data_detail, name='sps_page'),  # legacy alias
    path('spsd/', views.RelayDataChartView.as_view(), name='relay_chart'),
    path('spsd/', views.RelayDataChartView.as_view(), name='spsdata'),  # legacy alias
    path('sp/<slug:slug>/', views.get_relay_data, name='relay_data2'),
    path('sp-api/<slug:slug>/', views.get_relay_data3, name='relay_data3'),
    path('api-data-today/<slug:slug>/', views.get_relay_data_today,
         name='relay-data-today'),
    path('api-data-today/<slug:slug>/', views.get_relay_data_today,
         name='api-data-today'),  # legacy alias

    # Registration
    path('relay-register/', views.relay_register, name='relay_register'),
    path('relay-register-two/', views.relay_register2, name='relay_register_two'),
    path('multi-collector/<int:device_id>/add-relay/', views.multi_collector_add_relay, name='multi-collector-add-relay'),
    path('relay-register/', views.relay_register, name='sta_register'),  # legacy alias
    path('relay-register-two/', views.relay_register2, name='sta_register_two'),  # legacy alias

    # Cascading choice endpoints
    path('get_choices/', views.get_choices, name='get_choices'),
    path('get_choices2/', views.get_choices2, name='get_choices2'),
    path('get_choices3/', views.get_choices3, name='get_choices3'),
    path('get_choices4/', views.get_choices4, name='get_choices4'),
    path('get_choices5/', views.get_choices5, name='get_choices5'),
    path('get_choices6/', views.get_choices6, name='get_choices6'),

    # Misc
    path('relay-status/<slug:slug>/', views.relay_status, name='relay_status'),
    path('relay-events/<slug:slug>/', views.relay_events, name='relay_events'),
    path('relay-faults/<slug:slug>/', views.relay_faults, name='relay_faults'),
    path('feeder-hourly-readings/', views.feeder_hourly_readings, name='feeder-hourly-readings'),
]

