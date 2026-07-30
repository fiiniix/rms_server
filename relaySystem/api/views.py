"""
relaySystem/api/views.py
"""
import json

import paho.mqtt.client as mqtt
from django.contrib.auth import authenticate
from django.conf import settings
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework import generics, status, permissions
from rest_framework.permissions import IsAuthenticated, AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView
from rest_framework.authtoken.models import Token

from relaySystem.models import (
    Relay, RelayData, RelayEvent, RelayFaultRecord, RelayDevice,
    RelayCommand, RelayUserPermission, DesktopActivity, ExternalApiKey, MqttIntegrationProfile,
)
from .authentication import HasExternalApiScope
from .serializers import (
    RelaySerializer, RelayDataSerializer, RelayEventSerializer,
    RelayFaultRecordSerializer, RelayDeviceSerializer,
    IngestDataSerializer, IngestEventSerializer,
    ExternalApiKeySerializer, MqttIntegrationProfileSerializer,
    RelayCommandSerializer, RelayCommandCreateSerializer, DesktopLoginSerializer, DesktopActivitySerializer,
)


# ---------------------------------------------------------------------------
# API-key helpers
# ---------------------------------------------------------------------------
def _request_api_key(request):
    return request.auth if isinstance(request.auth, ExternalApiKey) else None


def _request_company(request):
    api_key = _request_api_key(request)
    if api_key:
        return api_key.company
    company_profile = getattr(request.user, 'company_profile', None)
    return getattr(request.user, 'company', None) or getattr(company_profile, 'company', None)


def _relays_for_request(request):
    qs = Relay.objects.all().select_related(
        'company', 'region', 'area_office', 'service_centre', 'state', 'device')
    api_key = _request_api_key(request)
    if api_key:
        qs = qs.filter(company=api_key.company)
        allowed = api_key.relay_code_set()
        if allowed:
            qs = qs.filter(code__in=allowed)
        return qs
    if request.user.is_superuser:
        return qs
    company = _request_company(request)
    return qs.filter(company=company) if company else qs.none()


def _get_relay_for_request(request, code):
    return get_object_or_404(_relays_for_request(request), code=code)


def _check_api_key_scope(request, scope):
    api_key = _request_api_key(request)
    return not api_key or api_key.has_scope(scope)


def _user_can_operate_relay(request, relay):
    if _request_api_key(request):
        return True
    user = request.user
    if user.is_superuser or getattr(user, 'is_fiiniix_employee', False):
        return True
    company_profile = getattr(user, 'company_profile', None)
    if company_profile and company_profile.is_admin and relay.company_id == company_profile.company_id:
        return True
    permission_user = getattr(company_profile, 'main_user', None) or user
    return RelayUserPermission.objects.filter(
        relay=relay,
        user=permission_user,
        permission='operate',
    ).exists()
def _mqtt_client(client_id):
    try:
        return mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id=client_id)
    except AttributeError:  # pragma: no cover - older paho-mqtt
        return mqtt.Client(client_id=client_id)


def _publish_command(relay, command):
    cfg = settings.MQTT_BROKER
    topic = f"{settings.MQTT_TOPIC_ROOT}/{relay.company.slug}/{relay.code}/{relay.protocol_primary}/command"
    payload = {
        'relay_code': relay.code,
        'protocol': relay.protocol_primary,
        'command_type': command.command_type,
        'command_id': command.id,
        'timestamp': command.issued_at.isoformat(),
        'raw_payload': command.raw_payload or {},
    }
    client = _mqtt_client(f"rms-api-command-{command.id}")
    if cfg.get('USERNAME'):
        client.username_pw_set(cfg['USERNAME'], cfg.get('PASSWORD', ''))
    client.connect(cfg['HOST'], cfg['PORT'], cfg['KEEPALIVE'])
    client.loop_start()
    result = client.publish(topic, json.dumps(payload), qos=1)
    result.wait_for_publish(timeout=5)
    client.loop_stop()
    client.disconnect()
    return topic



# ---------------------------------------------------------------------------
# ADAQAC desktop operator authentication and activity sync
# ---------------------------------------------------------------------------
class DesktopLoginView(APIView):
    permission_classes = [AllowAny]
    authentication_classes = []

    def post(self, request):
        serializer = DesktopLoginSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        user = authenticate(
            request,
            username=serializer.validated_data['username'],
            password=serializer.validated_data['password'],
            allow_cross_company_login=True,
        )
        if user is None or not user.is_active:
            return Response({'detail': 'Invalid login or inactive operator account'}, status=status.HTTP_401_UNAUTHORIZED)

        token, _ = Token.objects.get_or_create(user=user)
        DesktopActivity.objects.create(
            operator=user,
            action='login',
            workstation=serializer.validated_data.get('workstation', ''),
            message='ADAQAC desktop login',
            payload={'username': serializer.validated_data['username']},
        )
        company = getattr(user, 'company', None)
        return Response({
            'token': token.key,
            'operator': {
                'id': user.id,
                'name': user.get_full_name(),
                'email': user.email,
                'phone_number': user.phone_number,
                'staff_id_number': user.staff_id_number,
                'company': company.name if company else '',
                'company_slug': company.slug if company else '',
                'can_operate': True,
            },
        })


class DesktopActivitySyncView(APIView):
    permission_classes = [IsAuthenticated]
    required_api_scope = 'control'

    def post(self, request):
        if not getattr(request.user, 'pk', None):
            return Response({'detail': 'Desktop activity sync requires an operator token'}, status=status.HTTP_403_FORBIDDEN)
        serializer = DesktopActivitySerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        relay = None
        relay_code = data.pop('relay_code_input', '')
        if relay_code:
            relay = Relay.objects.filter(code=relay_code).first()
        activity = DesktopActivity.objects.create(
            operator=request.user,
            relay=relay,
            action=data['action'],
            device_id=data.get('device_id', ''),
            workstation=data.get('workstation', ''),
            serial_port=data.get('serial_port', ''),
            message=data.get('message', ''),
            payload=data.get('payload') or {},
            client_timestamp=data.get('client_timestamp'),
        )
        return Response(DesktopActivitySerializer(activity).data, status=status.HTTP_201_CREATED)
# ---------------------------------------------------------------------------
# Authentication: ingest endpoints accept shared token or API key.
# ---------------------------------------------------------------------------
class IngestTokenPermission(permissions.BasePermission):
    """Allow access with X-RMS-Token, authenticated user, or ingest API key."""

    def has_permission(self, request, view):
        required = settings.MQTT_INGEST_TOKEN
        provided = request.headers.get('X-RMS-Token', '')
        if required and provided == required:
            return True
        api_key = _request_api_key(request)
        if api_key:
            return api_key.has_scope('ingest')
        return bool(request.user and request.user.is_authenticated)


class IngestDataView(APIView):
    """POST a single RelayData snapshot (HTTP fallback for non-MQTT devices)."""
    permission_classes = [IngestTokenPermission]
    required_api_scope = 'ingest'

    def post(self, request):
        serializer = IngestDataSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        relay = _get_ingest_relay_for_request(request, data.pop('relay_code'))

        ts = data.pop('timestamp', None) or timezone.now()
        RelayData.objects.create(
            relay=relay,
            days=ts.date(),
            hourly=ts.time(),
            timestamp=ts,
            voltage_ab=data.get('voltage_ab'),
            voltage_bc=data.get('voltage_bc'),
            voltage_ca=data.get('voltage_ca'),
            current_a=data.get('current_a'),
            current_b=data.get('current_b'),
            current_c=data.get('current_c'),
            active_power=data.get('active_power'),
            reactive_power=data.get('reactive_power'),
            apparent_power=data.get('apparent_power'),
            power_factor=data.get('power_factor'),
            frequency_hz=data.get('frequency_hz'),
            breaker_status=bool(data.get('breaker_status', False)),
            pickup_overcurrent=bool(data.get('pickup_overcurrent', False)),
            pickup_distance=bool(data.get('pickup_distance', False)),
            pickup_earth_fault=bool(data.get('pickup_earth_fault', False)),
            trip_general=bool(data.get('trip_general', False)),
            comms_quality=float(data.get('comms_quality', 100.0)),            protocol=data.get('protocol', 'modbus_rtu'),
            ingress_transport=data.get('ingress_transport', 'http'),
            buffered=bool(data.get('buffered', False)),
            source_device_id=data.get('source_device_id'),
            radio_route=data.get('radio_route'),
            firmware_sequence=data.get('firmware_sequence'),
        )
        return Response({'status': 'ok'}, status=status.HTTP_201_CREATED)


class IngestEventView(APIView):
    """POST a single RelayEvent (HTTP fallback)."""
    permission_classes = [IngestTokenPermission]
    required_api_scope = 'ingest'

    def post(self, request):
        serializer = IngestEventSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        relay = _get_ingest_relay_for_request(request, data.pop('relay_code'))

        ts = data.pop('timestamp', None) or timezone.now()
        evt = RelayEvent.objects.create(
            relay=relay,
            event_type=data.get('event_type', 'other'),
            severity=data.get('severity', 'info'),
            description=data.get('description', ''),
            function_code=data.get('function_code', ''),
            raw_payload=request.data,
            timestamp=ts,
        )
        return Response(RelayEventSerializer(evt).data, status=status.HTTP_201_CREATED)


# ---------------------------------------------------------------------------
# Read-only API for frontend / customer-owned apps
# ---------------------------------------------------------------------------
class RelayListAPIView(generics.ListAPIView):
    serializer_class = RelaySerializer
    permission_classes = [IsAuthenticated, HasExternalApiScope]
    required_api_scope = 'read'

    def get_queryset(self):
        return _relays_for_request(self.request)


class RelayDetailAPIView(generics.RetrieveAPIView):
    serializer_class = RelaySerializer
    permission_classes = [IsAuthenticated, HasExternalApiScope]
    required_api_scope = 'read'
    lookup_field = 'code'

    def get_queryset(self):
        return _relays_for_request(self.request)


class RelayLatestDataAPIView(APIView):
    permission_classes = [IsAuthenticated, HasExternalApiScope]
    required_api_scope = 'read'

    def get(self, request, code):
        relay = _get_relay_for_request(request, code)
        latest = relay.data_points.order_by('-timestamp').first()
        if latest is None:
            return Response({'detail': 'No data'}, status=status.HTTP_404_NOT_FOUND)
        return Response(RelayDataSerializer(latest).data)


class RelayDataListAPIView(generics.ListAPIView):
    serializer_class = RelayDataSerializer
    permission_classes = [IsAuthenticated, HasExternalApiScope]
    required_api_scope = 'read'

    def get_queryset(self):
        relay = _get_relay_for_request(self.request, self.kwargs['code'])
        qs = relay.data_points.all()
        start = self.request.query_params.get('start')
        end = self.request.query_params.get('end')
        if start:
            qs = qs.filter(timestamp__gte=start)
        if end:
            qs = qs.filter(timestamp__lte=end)
        return qs.order_by('-timestamp')[:1000]


class RelayEventListAPIView(generics.ListAPIView):
    serializer_class = RelayEventSerializer
    permission_classes = [IsAuthenticated, HasExternalApiScope]
    required_api_scope = 'read'

    def get_queryset(self):
        relay = _get_relay_for_request(self.request, self.kwargs['code'])
        return relay.events.all()[:200]


class RelayFaultListAPIView(generics.ListAPIView):
    serializer_class = RelayFaultRecordSerializer
    permission_classes = [IsAuthenticated, HasExternalApiScope]
    required_api_scope = 'read'

    def get_queryset(self):
        relay = _get_relay_for_request(self.request, self.kwargs['code'])
        return relay.fault_records.all()[:200]


class RelayDeviceListAPIView(generics.ListAPIView):
    serializer_class = RelayDeviceSerializer
    permission_classes = [IsAuthenticated, HasExternalApiScope]
    required_api_scope = 'read'

    def get_queryset(self):
        api_key = _request_api_key(self.request)
        if api_key:
            return RelayDevice.objects.filter(company=api_key.company)
        if self.request.user.is_superuser:
            return RelayDevice.objects.all()
        company = _request_company(self.request)
        return RelayDevice.objects.filter(company=company) if company else RelayDevice.objects.none()


# ---------------------------------------------------------------------------
# Integration management and control API
# ---------------------------------------------------------------------------
class ExternalApiKeyListCreateAPIView(generics.ListCreateAPIView):
    serializer_class = ExternalApiKeySerializer
    permission_classes = [IsAuthenticated, HasExternalApiScope]
    required_api_scope = 'admin'

    def get_queryset(self):
        api_key = _request_api_key(self.request)
        if api_key:
            return ExternalApiKey.objects.filter(company=api_key.company)
        if self.request.user.is_superuser:
            return ExternalApiKey.objects.all()
        company = _request_company(self.request)
        return ExternalApiKey.objects.filter(company=company) if company else ExternalApiKey.objects.none()

    def perform_create(self, serializer):
        if not serializer.validated_data.get('company'):
            serializer.validated_data['company'] = _request_company(self.request)
        if not serializer.validated_data.get('user') and getattr(self.request.user, 'pk', None):
            serializer.validated_data['user'] = self.request.user
        serializer.save()


class MqttIntegrationProfileListCreateAPIView(generics.ListCreateAPIView):
    serializer_class = MqttIntegrationProfileSerializer
    permission_classes = [IsAuthenticated, HasExternalApiScope]
    required_api_scope = 'config'

    def get_queryset(self):
        api_key = _request_api_key(self.request)
        if api_key:
            return MqttIntegrationProfile.objects.filter(company=api_key.company, is_active=True)
        if self.request.user.is_superuser:
            return MqttIntegrationProfile.objects.all()
        company = _request_company(self.request)
        return MqttIntegrationProfile.objects.filter(company=company) if company else MqttIntegrationProfile.objects.none()

    def perform_create(self, serializer):
        if not serializer.validated_data.get('company'):
            serializer.validated_data['company'] = _request_company(self.request)
        serializer.save()


class MqttIntegrationProfileDetailAPIView(generics.RetrieveAPIView):
    serializer_class = MqttIntegrationProfileSerializer
    permission_classes = [IsAuthenticated, HasExternalApiScope]
    required_api_scope = 'config'

    def get_queryset(self):
        api_key = _request_api_key(self.request)
        if api_key:
            return MqttIntegrationProfile.objects.filter(company=api_key.company, is_active=True)
        if self.request.user.is_superuser:
            return MqttIntegrationProfile.objects.all()
        company = _request_company(self.request)
        return MqttIntegrationProfile.objects.filter(company=company) if company else MqttIntegrationProfile.objects.none()


class RelayCommandAPIView(APIView):
    permission_classes = [IsAuthenticated, HasExternalApiScope]
    required_api_scope = 'control'

    def post(self, request, code):
        if not _check_api_key_scope(request, 'control'):
            return Response({'detail': 'API key does not have control scope'}, status=403)
        relay = _get_relay_for_request(request, code)
        serializer = RelayCommandCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        user = request.user if getattr(request.user, 'pk', None) else None
        command = RelayCommand.objects.create(
            relay=relay,
            command_type=serializer.validated_data['command_type'],
            issued_by=user,
            raw_payload=serializer.validated_data.get('raw_payload') or {},
            status='pending',
        )
        try:
            topic = _publish_command(relay, command)
            command.status = 'sent'
            command.response = f'Published to {topic}'
            command.response_at = timezone.now()
            command.save(update_fields=['status', 'response', 'response_at'])
        except Exception as exc:
            command.status = 'failed'
            command.response = str(exc)
            command.response_at = timezone.now()
            command.save(update_fields=['status', 'response', 'response_at'])
            return Response(RelayCommandSerializer(command).data, status=status.HTTP_502_BAD_GATEWAY)
        return Response(RelayCommandSerializer(command).data, status=status.HTTP_202_ACCEPTED)


class HealthCheckView(APIView):
    permission_classes = [AllowAny]
    authentication_classes = []

    def get(self, request):
        return Response({
            'status': 'ok',
            'service': 'rms-api',
            'time': timezone.now().isoformat(),
        })







