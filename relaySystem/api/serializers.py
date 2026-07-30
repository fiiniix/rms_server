"""
relaySystem/api/serializers.py
"""
from rest_framework import serializers
from relaySystem.models import (
    Relay, RelayData, RelayEvent, RelayFaultRecord, RelayDevice,
    RelayCommand, DesktopActivity, ExternalApiKey, MqttIntegrationProfile,
    Company, Region, AreaOffice, ServiceCentre, Feeder33KV,
)


class CompanySerializer(serializers.ModelSerializer):
    class Meta:
        model = Company
        fields = ['id', 'name', 'slug', 'email', 'phone']


class RegionSerializer(serializers.ModelSerializer):
    class Meta:
        model = Region
        fields = ['id', 'name', 'slug', 'company']


class AreaOfficeSerializer(serializers.ModelSerializer):
    class Meta:
        model = AreaOffice
        fields = ['id', 'name', 'slug', 'region']


class ServiceCentreSerializer(serializers.ModelSerializer):
    class Meta:
        model = ServiceCentre
        fields = ['id', 'name', 'slug', 'areaOffice']


class RelayDeviceSerializer(serializers.ModelSerializer):
    class Meta:
        model = RelayDevice
        fields = '__all__'


class RelaySerializer(serializers.ModelSerializer):
    company_name = serializers.CharField(source='company.name', read_only=True)
    area_office_name = serializers.CharField(source='area_office.name', read_only=True)
    region_name = serializers.CharField(source='region.name', read_only=True)
    state_name = serializers.CharField(source='state.stateName', read_only=True)
    source_feeder_name = serializers.CharField(source='source_feeder.name', read_only=True, default=None)

    class Meta:
        model = Relay
        fields = '__all__'


class RelayDataSerializer(serializers.ModelSerializer):
    relay_code = serializers.CharField(source='relay.code', read_only=True)

    class Meta:
        model = RelayData
        fields = '__all__'


class RelayEventSerializer(serializers.ModelSerializer):
    relay_code = serializers.CharField(source='relay.code', read_only=True)

    class Meta:
        model = RelayEvent
        fields = '__all__'


class RelayFaultRecordSerializer(serializers.ModelSerializer):
    relay_code = serializers.CharField(source='relay.code', read_only=True)

    class Meta:
        model = RelayFaultRecord
        fields = '__all__'


class IngestDataSerializer(serializers.Serializer):
    """
    Schema for the HTTP-based data ingestion endpoint.
    The device POSTs a single data snapshot to /api/v1/ingest/data/.
    """
    relay_code = serializers.CharField(max_length=64)
    protocol = serializers.ChoiceField(choices=Relay.PROTOCOL_CHOICES,
                                       default='modbus_rtu')
    ingress_transport = serializers.ChoiceField(choices=RelayData.INGRESS_TRANSPORT_CHOICES,
                                                required=False, default='http')
    buffered = serializers.BooleanField(required=False, default=False)
    source_device_id = serializers.CharField(required=False, allow_blank=True, allow_null=True, max_length=64)
    radio_route = serializers.CharField(required=False, allow_blank=True, allow_null=True, max_length=255)
    firmware_sequence = serializers.CharField(required=False, allow_blank=True, allow_null=True, max_length=64)
    timestamp = serializers.DateTimeField(required=False)
    voltage_ab = serializers.FloatField(required=False, allow_null=True)
    voltage_bc = serializers.FloatField(required=False, allow_null=True)
    voltage_ca = serializers.FloatField(required=False, allow_null=True)
    current_a = serializers.FloatField(required=False, allow_null=True)
    current_b = serializers.FloatField(required=False, allow_null=True)
    current_c = serializers.FloatField(required=False, allow_null=True)
    active_power = serializers.FloatField(required=False, allow_null=True)
    reactive_power = serializers.FloatField(required=False, allow_null=True)
    apparent_power = serializers.FloatField(required=False, allow_null=True)
    power_factor = serializers.FloatField(required=False, allow_null=True)
    frequency_hz = serializers.FloatField(required=False, allow_null=True)
    breaker_status = serializers.BooleanField(required=False, default=False)
    pickup_overcurrent = serializers.BooleanField(required=False, default=False)
    pickup_distance = serializers.BooleanField(required=False, default=False)
    pickup_earth_fault = serializers.BooleanField(required=False, default=False)
    trip_general = serializers.BooleanField(required=False, default=False)
    comms_quality = serializers.FloatField(required=False, default=100.0)


class IngestEventSerializer(serializers.Serializer):
    relay_code = serializers.CharField(max_length=64)
    protocol = serializers.ChoiceField(choices=Relay.PROTOCOL_CHOICES,
                                       default='modbus_rtu')
    event_type = serializers.ChoiceField(choices=RelayEvent.EVENT_TYPE_CHOICES,
                                          default='other')
    severity = serializers.ChoiceField(choices=RelayEvent.SEVERITY_CHOICES,
                                        default='info')
    description = serializers.CharField(required=False, allow_blank=True)
    function_code = serializers.CharField(required=False, allow_blank=True)
    timestamp = serializers.DateTimeField(required=False)


class ExternalApiKeySerializer(serializers.ModelSerializer):
    raw_key = serializers.CharField(read_only=True)
    company_name = serializers.CharField(source='company.name', read_only=True)

    class Meta:
        model = ExternalApiKey
        fields = [
            'id', 'name', 'company', 'company_name', 'user', 'key_prefix',
            'raw_key', 'scopes', 'allowed_relay_codes', 'is_active',
            'last_used_at', 'expires_at', 'created_at', 'updated_at',
        ]
        read_only_fields = ['key_prefix', 'raw_key', 'last_used_at', 'created_at', 'updated_at']
        extra_kwargs = {
            'user': {'required': False, 'allow_null': True},
            'company': {'required': False},
        }

    def create(self, validated_data):
        obj, raw_key = ExternalApiKey.create_key(**validated_data)
        obj.raw_key = raw_key
        return obj


class MqttIntegrationProfileSerializer(serializers.ModelSerializer):
    company_slug = serializers.CharField(source='company.slug', read_only=True)
    sample_data_topic = serializers.SerializerMethodField()
    sample_event_topic = serializers.SerializerMethodField()
    sample_command_topic = serializers.SerializerMethodField()

    class Meta:
        model = MqttIntegrationProfile
        fields = [
            'id', 'name', 'company', 'company_slug', 'relays', 'broker_url',
            'port', 'transport', 'topic_root', 'topic_template', 'username',
            'password', 'use_tls', 'client_id_prefix', 'keepalive', 'qos',
            'is_active', 'notes', 'sample_data_topic', 'sample_event_topic',
            'sample_command_topic', 'created_at', 'updated_at',
        ]
        read_only_fields = ['created_at', 'updated_at']
        extra_kwargs = {
            'password': {'write_only': True, 'required': False},
            'company': {'required': False},
        }

    def get_sample_data_topic(self, obj):
        relay_code = self._sample_relay_code(obj)
        return obj.build_topic(relay_code, data_type='data')

    def get_sample_event_topic(self, obj):
        relay_code = self._sample_relay_code(obj)
        return obj.build_topic(relay_code, data_type='event')

    def get_sample_command_topic(self, obj):
        relay_code = self._sample_relay_code(obj)
        return obj.build_topic(relay_code, data_type='command')

    def _sample_relay_code(self, obj):
        relay = obj.relays.first()
        return relay.code if relay else '<relay_code>'


class RelayCommandSerializer(serializers.ModelSerializer):
    relay_code = serializers.CharField(source='relay.code', read_only=True)

    class Meta:
        model = RelayCommand
        fields = '__all__'
        read_only_fields = ['issued_at', 'response_at']


class RelayCommandCreateSerializer(serializers.Serializer):
    command_type = serializers.ChoiceField(choices=RelayCommand.COMMAND_TYPE_CHOICES)
    raw_payload = serializers.JSONField(required=False)



class DesktopLoginSerializer(serializers.Serializer):
    username = serializers.CharField(max_length=255)
    password = serializers.CharField(write_only=True, trim_whitespace=False)
    workstation = serializers.CharField(required=False, allow_blank=True, max_length=120)


class DesktopActivitySerializer(serializers.ModelSerializer):
    operator_name = serializers.CharField(source='operator.get_full_name', read_only=True)
    operator_email = serializers.EmailField(source='operator.email', read_only=True)
    relay_code = serializers.CharField(source='relay.code', read_only=True)
    relay_code_input = serializers.CharField(write_only=True, required=False, allow_blank=True, max_length=64)

    class Meta:
        model = DesktopActivity
        fields = [
            'id', 'operator', 'operator_name', 'operator_email', 'relay', 'relay_code',
            'relay_code_input', 'action', 'device_id', 'workstation', 'serial_port',
            'message', 'payload', 'client_timestamp', 'received_at',
        ]
        read_only_fields = ['id', 'operator', 'relay', 'received_at']
