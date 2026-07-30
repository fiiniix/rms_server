"""
relaySystem/serializers.py
"""
from rest_framework import serializers
from authentications.models import State, LGA
from .models import (
    Relay, RelayData, RelayEvent, RelayFaultRecord, RelayDevice, RelayCommand,
    Company, Region, AreaOffice, ServiceCentre, Feeder33KV,
)


class StateSerializer(serializers.ModelSerializer):
    class Meta:
        model = State
        fields = ['id', 'stateName', 'slug', 'company']


class LGASerializer(serializers.ModelSerializer):
    class Meta:
        model = LGA
        fields = ['id', 'localGovName', 'slug', 'state', 'company']


class CompanySerializer(serializers.ModelSerializer):
    class Meta:
        model = Company
        fields = ['id', 'name', 'slug', 'email', 'phone']


class RelayDeviceSerializer(serializers.ModelSerializer):
    class Meta:
        model = RelayDevice
        fields = '__all__'


class RelaySerializer(serializers.ModelSerializer):
    company_name = serializers.CharField(source='company.name', read_only=True)
    region_name = serializers.CharField(source='region.name', read_only=True)
    area_office_name = serializers.CharField(source='area_office.name', read_only=True)
    service_centre_name = serializers.CharField(source='service_centre.name', read_only=True)
    source_feeder_name = serializers.CharField(source='source_feeder.name', read_only=True, default=None)
    state_name = serializers.CharField(source='state.stateName', read_only=True)
    device_name = serializers.CharField(source='device.name', read_only=True, default=None)

    class Meta:
        model = Relay
        fields = '__all__'


class RelayDataSerializer(serializers.ModelSerializer):
    relay_code = serializers.CharField(source='relay.code', read_only=True)
    relay_name = serializers.CharField(source='relay.relay_name', read_only=True)

    class Meta:
        model = RelayData
        fields = '__all__'


class RelayDataChartSerializer(serializers.ModelSerializer):
    """Lightweight representation used by the dashboard charts."""
    labels = serializers.SerializerMethodField()
    voltage_ab = serializers.FloatField()
    voltage_bc = serializers.FloatField()
    voltage_ca = serializers.FloatField()
    current_a = serializers.FloatField()
    current_b = serializers.FloatField()
    current_c = serializers.FloatField()
    active_power = serializers.FloatField()
    reactive_power = serializers.FloatField()
    apparent_power = serializers.FloatField()
    frequency_hz = serializers.FloatField()
    temp = serializers.SerializerMethodField()
    time = serializers.SerializerMethodField()

    class Meta:
        model = RelayData
        fields = [
            'labels', 'voltage_ab', 'voltage_bc', 'voltage_ca',
            'current_a', 'current_b', 'current_c',
            'active_power', 'reactive_power', 'apparent_power',
            'frequency_hz', 'temp', 'time',
        ]

    def get_labels(self, obj):
        return obj.hourly.strftime('%H:%M:%S') if obj.hourly else ''

    def get_temp(self, obj):
        return obj.relay_temperature_c

    def get_time(self, obj):
        return obj.timestamp.isoformat() if obj.timestamp else ''


class RelayEventSerializer(serializers.ModelSerializer):
    relay_code = serializers.CharField(source='relay.code', read_only=True)
    event_type_display = serializers.CharField(source='get_event_type_display',
                                                read_only=True)
    severity_display = serializers.CharField(source='get_severity_display',
                                              read_only=True)

    class Meta:
        model = RelayEvent
        fields = '__all__'


class RelayFaultRecordSerializer(serializers.ModelSerializer):
    relay_code = serializers.CharField(source='relay.code', read_only=True)

    class Meta:
        model = RelayFaultRecord
        fields = '__all__'


class RelayCommandSerializer(serializers.ModelSerializer):
    relay_code = serializers.CharField(source='relay.code', read_only=True)

    class Meta:
        model = RelayCommand
        fields = '__all__'


