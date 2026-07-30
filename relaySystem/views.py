"""
relaySystem/views.py
"""
import datetime
import json
import logging

from django.shortcuts import render, redirect, get_object_or_404
from django.contrib.auth.decorators import login_required
from django.contrib import messages
from django.contrib.auth.mixins import LoginRequiredMixin
from django.http import JsonResponse, HttpResponse
from django.db.models import Q
from django.utils import timezone
from django.views import View

from rest_framework import permissions, viewsets
from rest_framework.authentication import BasicAuthentication, TokenAuthentication
from rest_framework.decorators import authentication_classes, permission_classes, api_view
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

import folium

from .models import (
    Relay, RelayData, RelayEvent, RelayFaultRecord, RelayUserPermission, RelayDevice,
    Company, Region, AreaOffice, ServiceCentre, Feeder33KV, State, LGA,
)
from .forms import (
    SearchRelay, Search, RelayForm, RelayForm2, RelayUpdate,
    MultiRelayDeviceForm, MultiRelayForm,
)
from .serializers import (
    RelaySerializer, RelayDataSerializer, RelayEventSerializer,
    RelayFaultRecordSerializer, RelayDataChartSerializer,
    StateSerializer, LGASerializer,
)
from authentications.models import Notification, User, CompanyUser

logger = logging.getLogger('relaySystem')


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------
def get_user_company_profile(user):
    return getattr(user, 'company_profile', None)


def get_role_name(value):
    if not value:
        return ''
    return getattr(value, 'name', value)


def _staff_level_number(value):
    text = str(value or '').lower()
    for number in range(1, 6):
        if text in (str(number), f'level {number}', f'level_{number}') or f'level {number}' in text:
            return number
    return None


def _profile_staff_level(profile):
    return _staff_level_number(getattr(profile, 'staff_level', None))


def _profile_allocation_user(user, profile):
    return getattr(profile, 'main_user', None) or user

def can_manage_substations(user):
    """Only system owners and company admin staff can add/edit substations."""
    if not user.is_authenticated:
        return False
    if user.is_superuser or getattr(user, 'is_fiiniix_employee', False):
        return True
    company_profile = get_user_company_profile(user)
    return bool(company_profile and company_profile.is_admin)


def can_manage_relay(user, relay):
    if not can_manage_substations(user):
        return False
    if user.is_superuser or getattr(user, 'is_fiiniix_employee', False):
        return True
    company_profile = get_user_company_profile(user)
    return bool(company_profile and relay.company_id == company_profile.company_id)

def can_operate_relay(user, relay):
    if user.is_superuser or getattr(user, 'is_fiiniix_employee', False):
        return True
    company_profile = get_user_company_profile(user)
    if company_profile and company_profile.is_admin and relay.company_id == company_profile.company_id:
        return True
    allocation_user = _profile_allocation_user(user, company_profile) if company_profile else user
    return RelayUserPermission.objects.filter(
        relay=relay,
        user=allocation_user,
        permission='operate',
    ).exists()
def managed_company_for_user(user):
    if user.is_superuser or getattr(user, 'is_fiiniix_employee', False):
        return None
    company_profile = get_user_company_profile(user)
    if company_profile and company_profile.is_admin:
        return company_profile.company
    return None


def bind_relay_form_to_manager(form, user):
    company = managed_company_for_user(user)
    if not company:
        return None

    if 'company' in form.fields:
        form.fields['company'].queryset = Company.objects.filter(pk=company.pk)
        form.fields['company'].initial = company
        form.fields['company'].disabled = True
    if 'region' in form.fields:
        form.fields['region'].queryset = Region.objects.filter(company=company)
    if 'area_office' in form.fields:
        form.fields['area_office'].queryset = AreaOffice.objects.filter(region__company=company)
    if 'service_centre' in form.fields:
        form.fields['service_centre'].queryset = ServiceCentre.objects.filter(areaOffice__region__company=company)
    if 'state' in form.fields:
        form.fields['state'].queryset = State.objects.filter(company=company)
    if 'source_feeder' in form.fields:
        form.fields['source_feeder'].queryset = Feeder33KV.objects.filter(company=company, is_active=True)
    permitted_users = User.objects.filter(company=company, company_profile__isnull=False).select_related('company_profile')
    if 'profile' in form.fields:
        form.fields['profile'].queryset = permitted_users
    if 'operation_users' in form.fields:
        form.fields['operation_users'].queryset = permitted_users
    return company

def _today_timestamp_range():
    today = timezone.localdate()
    start = timezone.make_aware(datetime.datetime.combine(today, datetime.time.min))
    end = timezone.make_aware(datetime.datetime.combine(today, datetime.time.max))
    return start, end


def _latest_relay_snapshot_today(relay):
    start, end = _today_timestamp_range()
    latest = relay.data_points.filter(timestamp__gte=start, timestamp__lte=end).order_by('-timestamp').first()
    if latest:
        return latest
    return relay.data_points.order_by('-timestamp').first()

def _user_relay_queryset(user):
    """Return the queryset of relays the user is allowed to see."""
    if user.is_superuser or getattr(user, 'is_fiiniix_employee', False):
        return Relay.objects.all()

    company_profile = get_user_company_profile(user)
    profile = company_profile or user
    company = getattr(profile, 'company', None)
    if not company:
        return Relay.objects.none()

    base = Relay.objects.filter(company=company)
    if company_profile and company_profile.is_admin:
        return base

    allocation_user = _profile_allocation_user(user, company_profile) if company_profile else user
    allocated = base.filter(
        Q(profile=allocation_user) |
        Q(user_permissions__user=allocation_user)
    )

    level = _profile_staff_level(profile)
    if level == 1:
        visible = base
    elif level == 2:
        visible = base.filter(region__name=getattr(profile, 'regional_office', None))
    elif level == 3:
        visible = base.filter(area_office__name=getattr(profile, 'area_office', None))
    elif level == 4:
        service_centre = getattr(profile, 'service_centre', None)
        if service_centre:
            visible = base.filter(service_centre__name=service_centre)
        else:
            visible = base.filter(area_office__name=getattr(profile, 'area_office', None))
    elif level == 5:
        visible = base.filter(region__name=getattr(profile, 'regional_office', None))
    else:
        staff_position = get_role_name(getattr(profile, 'staff_position', None))
        visible = Relay.objects.none()
        if staff_position == "HQ":
            visible = base
        elif staff_position in ("REGIONAL", "MTECH"):
            visible = base.filter(region__name=getattr(profile, 'regional_office', None))
        elif staff_position in ("SMD", "OMS", "DSO"):
            visible = base.filter(area_office__name=getattr(profile, 'area_office', None))
        elif staff_position in ("SERVICE ENGINEER", "OFFICER"):
            visible = base.filter(service_centre__name=getattr(profile, 'service_centre', None))

    return (visible | allocated).distinct()

# ---------------------------------------------------------------------------
# Dashboard views
# ---------------------------------------------------------------------------
@login_required
def index(request):
    """Relay dashboard - list of relays the user has access to."""
    user = request.user
    if not user.is_authenticated:
        return redirect('authentications:userlogin')
    user_id = request.user.id
    company_profile = get_user_company_profile(user)
    searchForm = SearchRelay()
    relay_queryset = _user_relay_queryset(user)
    notifications_to_send = Notification.objects.none()
    if user.is_superuser:
        notifications_to_send = Notification.objects.all()
    elif relay_queryset.exists():
        codes = relay_queryset.values_list('code', flat=True)
        notifications_to_send = Notification.objects.filter(station_codes__in=codes)
    elif not get_role_name(getattr(company_profile or user, 'staff_position', None)):
        messages.warning(request, 'User not registered')

    return render(request, 'relaySystem/frontpage.html', {
        'relays': relay_queryset,
        'searchForm': searchForm,
    })


@login_required
def search_relay(request):
    """Search relays by various criteria."""
    user = request.user
    searchForm = SearchRelay()
    query = request.GET.get('q')
    base = _user_relay_queryset(user)
    if query:
        results = (base.filter(code__icontains=query) |
                   base.filter(area_office__name__icontains=query) |
                   base.filter(region__name__icontains=query) |
                   base.filter(relay_name__icontains=query) |
                   base.filter(state__stateName__icontains=query) |
                   base.filter(substation_name__icontains=query))
    else:
        results = base.none()
    return render(request, 'relaySystem/pages/relay_search_result.html', {
        'query': query,
        'results': results,
        'searchForm': searchForm,
    })


@login_required
def relay_location(request, slug):
    relay = get_object_or_404(_user_relay_queryset(request.user), code=slug)
    lat = relay.latitude or 9.0
    lng = relay.longitude or 8.0
    m = folium.Map(location=[lat, lng], zoom_start=12)
    folium.Marker([lat, lng], tooltip='Click for more',
                  popup=relay.substation_name or relay.location).add_to(m)
    m = m._repr_html_()
    return render(request, 'relaySystem/pages/relay_location.html', {'m': m})


@login_required
def relay_register(request):
    if not can_manage_substations(request.user):
        messages.error(request, 'Only company admin staff can register substations.')
        return redirect('relaysystem:home')

    company = getattr(request, 'company', None) or managed_company_for_user(request.user)
    relay_form = RelayForm(request.POST or None, company=company)
    managed_company = bind_relay_form_to_manager(relay_form, request.user) or company
    if request.method == 'POST' and relay_form.is_valid():
        relay = relay_form.save(commit=False)
        if managed_company:
            relay.company = managed_company
        if instance.device_id:
            relay = _inherit_multi_collector_shared_fields(relay, instance.device)
        relay.save()
        relay_form.save_m2m()
        relay_form.sync_user_permissions(request.user)
        messages.success(request, 'Relay registered successfully')
        return redirect('relaysystem:home')
    return render(request, 'relaySystem/pages/relayRegister.html',
                  {'relay_form': relay_form})


@login_required
def relay_register2(request):
    if not can_manage_substations(request.user):
        messages.error(request, 'Only company admin staff can register substations.')
        return redirect('relaysystem:home')

    company = getattr(request, 'company', None) or managed_company_for_user(request.user)
    device_form = MultiRelayDeviceForm(request.POST or None, prefix='device', company=company)
    relay_form = MultiRelayForm(request.POST or None, prefix='relay', company=company, show_shared_fields=True)

    if request.method == 'POST' and device_form.is_valid() and relay_form.is_valid():
        device = device_form.save(commit=False)
        if not getattr(device, 'company_id', None):
            device.company = company
        device.save()

        relay = relay_form.save(commit=False)
        if not getattr(relay, 'company_id', None):
            relay.company = company
        relay.device = device
        relay = _inherit_multi_collector_shared_fields(relay, device)
        relay.server_transport = 'mqtt_radio_dnp3'
        relay.store_and_forward_enabled = True
        relay.save()
        relay_form.save_m2m()
        relay_form.sync_user_permissions(request.user)
        messages.success(request, 'Multi-relay collector and first relay registered successfully')
        return redirect('relaysystem:relay_detail', slug=relay.code)

    return render(request, 'relaySystem/pages/relayRegister2.html', {
        'relay_form': relay_form,
        'device_form': device_form,
    })


@login_required

def _inherit_multi_collector_shared_fields(relay, device):
    """Fill relay fields from the collector's existing relay when omitted."""
    sibling = device.relays.exclude(pk=getattr(relay, "pk", None)).first()
    if not sibling:
        return relay

    shared_names = [
        'company', 'region', 'area_office', 'service_centre', 'source_feeder',
        'protocol_primary', 'protocol_secondary', 'server_transport',
        'store_and_forward_enabled', 'radio_dnp3_node_id', 'radio_dnp3_peer_nodes',
        'serial_port', 'baud_rate', 'parity', 'stop_bits', 'slave_id', 'tcp_host', 'tcp_port',
        'location', 'substation_name', 'bay_number', 'longitude', 'latitude', 'country',
        'state', 'local_gov_area', 'zipcode',
    ]
    fk_names = {'company', 'region', 'area_office', 'service_centre', 'source_feeder', 'state'}
    for name in shared_names:
        current = getattr(relay, name, None) if hasattr(relay, name) else None
        if current in (None, '', [], (), {}):
            source = getattr(sibling, name, None)
            if name in fk_names:
                setattr(relay, f'{name}_id', getattr(sibling, f'{name}_id', None))
            else:
                setattr(relay, name, source)
    return relay

def _inherit_multi_collector_shared_fields(relay, device):
    """Fill relay fields from the collector's existing relay when omitted."""
    sibling = device.relays.exclude(pk=getattr(relay, "pk", None)).first()
    if not sibling:
        return relay

    shared_names = [
        'company', 'region', 'area_office', 'service_centre', 'source_feeder',
        'protocol_primary', 'protocol_secondary', 'server_transport',
        'store_and_forward_enabled', 'radio_dnp3_node_id', 'radio_dnp3_peer_nodes',
        'serial_port', 'baud_rate', 'parity', 'stop_bits', 'slave_id', 'tcp_host', 'tcp_port',
        'location', 'substation_name', 'bay_number', 'longitude', 'latitude', 'country',
        'state', 'local_gov_area', 'zipcode',
    ]
    for name in shared_names:
        if hasattr(relay, name) and getattr(relay, name, None) in (None, '', [], (), {}):
            setattr(relay, name, getattr(sibling, name, None))
    return relay

def relay_detail(request, slug):
    relay = get_object_or_404(_user_relay_queryset(request.user), code=slug)
    return render(request, 'relaySystem/pages/relayDetail.html', {
        'relay': relay,
        'can_manage_substations': can_manage_relay(request.user, relay),
        'can_operate_relay': can_operate_relay(request.user, relay),
    })


@login_required
def relay_device_edit(request, device_id):
    device = get_object_or_404(RelayDevice, pk=device_id)
    if not can_manage_substations(request.user):
        messages.error(request, 'Only company admin staff can edit collector devices.')
        return redirect('relaysystem:home')

    form = MultiRelayDeviceForm(request.POST or None, instance=device, prefix='device', company=device.company)
    if request.method == 'POST' and form.is_valid():
        device_obj = form.save(commit=False)
        device_obj.company = device.company
        device_obj.save()
        form.save_m2m()
        messages.success(request, 'Collector device updated successfully.')
        return redirect('relaysystem:relay_detail', slug=device.relays.first().code if device.relays.exists() else device.device_id)

    return render(request, 'relaySystem/pages/relay_device_edit.html', {
        'device_form': form,
        'device': device,
    })


@login_required
def multi_collector_add_relay(request, device_id):
    if not can_manage_substations(request.user):
        messages.error(request, 'Only company admin staff can add relays to a collector.')
        return redirect('relaysystem:home')

    device = get_object_or_404(RelayDevice, pk=device_id)
    show_shared_fields = not device.relays.exists()
    form = MultiRelayForm(request.POST or None, prefix='relay', company=device.company, show_shared_fields=show_shared_fields)
    if request.method == 'POST' and form.is_valid():
        relay = form.save(commit=False)
        if not getattr(relay, 'company_id', None):
            relay.company = device.company
        relay.device = device
        sibling = device.relays.first()
        if sibling:
            for field_name in ('company', 'region', 'area_office', 'service_centre', 'source_feeder', 'state'):
                if getattr(relay, f'{field_name}_id', None) in (None, '', 0):
                    setattr(relay, f'{field_name}_id', getattr(sibling, f'{field_name}_id', None))
            for field_name in ('protocol_primary', 'protocol_secondary', 'server_transport', 'store_and_forward_enabled', 'radio_dnp3_node_id', 'radio_dnp3_peer_nodes', 'serial_port', 'baud_rate', 'parity', 'stop_bits', 'slave_id', 'tcp_host', 'tcp_port', 'location', 'substation_name', 'bay_number', 'longitude', 'latitude', 'country', 'local_gov_area', 'zipcode'):
                if getattr(relay, field_name, None) in (None, '', [], (), {}):
                    setattr(relay, field_name, getattr(sibling, field_name, None))
        relay.server_transport = 'mqtt_radio_dnp3'
        relay.store_and_forward_enabled = True
        relay.save()
        form.save_m2m()
        form.sync_user_permissions(request.user)
        messages.success(request, 'Relay added to the multi-relay collector successfully.')
        return redirect('relaysystem:relay_detail', slug=relay.code)

    return render(request, 'relaySystem/pages/multiCollectorAddRelay.html', {
        'device': device,
        'form': form,
    })

@login_required
def relay_edit(request, slug):
    instance = get_object_or_404(Relay, code=slug)
    if not can_manage_relay(request.user, instance):
        messages.error(request, 'Only company admin staff can edit substations for their company.')
        return redirect('relaysystem:home')

    show_shared_fields = not instance.device_id or not instance.device.relays.exclude(pk=instance.pk).exists()
    form_class = MultiRelayForm if instance.device_id else RelayUpdate
    form = form_class(request.POST or None, instance=instance, company=instance.company, show_shared_fields=show_shared_fields) if instance.device_id else form_class(request.POST or None, instance=instance, company=instance.company)
    managed_company = bind_relay_form_to_manager(form, request.user)
    if request.method == 'POST' and form.is_valid():
        relay = form.save(commit=False)
        if managed_company:
            relay.company = managed_company
        if instance.device_id:
            relay = _inherit_multi_collector_shared_fields(relay, instance.device)
        relay.save()
        form.save_m2m()
        form.sync_user_permissions(request.user)
        messages.success(request, 'Relay updated successfully')
        return redirect('relaysystem:relay-edit', slug)
    return render(request, 'relaySystem/pages/relay_edit.html',
                  {'form': form, 'relay': instance})

@login_required
def relay_data_detail(request, slug):
    relay = get_object_or_404(_user_relay_queryset(request.user), code=slug)
    start, end = _today_timestamp_range()
    data = relay.data_points.filter(timestamp__gte=start, timestamp__lte=end).order_by('-timestamp')[:200]
    current = _latest_relay_snapshot_today(relay)
    return render(request, 'relaySystem/pages/relay_data.html',
                  {'data': data, 'current': current, 'relay': relay, 'st': relay.code})


@login_required
def feeder_hourly_readings(request):
    user = request.user
    query = (request.GET.get('q') or '').strip()
    start, end = _today_timestamp_range()
    if user.is_superuser or getattr(user, 'is_fiiniix_employee', False):
        relays = Relay.objects.all().select_related('company', 'region', 'area_office', 'source_feeder', 'device')
        data_qs = RelayData.objects.select_related('relay', 'relay__source_feeder').filter(timestamp__gte=start, timestamp__lte=end)
    else:
        relays = _user_relay_queryset(user).select_related('company', 'region', 'area_office', 'source_feeder', 'device')
        data_qs = RelayData.objects.select_related('relay', 'relay__source_feeder').filter(relay__in=relays, timestamp__gte=start, timestamp__lte=end)

    if query:
        relays = relays.filter(
            Q(device__name__icontains=query) |
            Q(device__device_id__icontains=query) |
            Q(outgoing_feeder_name__icontains=query) |
            Q(relay_name__icontains=query) |
            Q(code__icontains=query) |
            Q(source_feeder__name__icontains=query)
        )

    hours = [f'{hour:02d}' for hour in range(0, 24)]
    rows = []
    for relay in relays:
        relay_data = data_qs.filter(relay=relay)
        hourly_map = {}
        for item in relay_data.order_by('-timestamp'):
            source_dt = getattr(item, 'timestamp', None) or getattr(item, 'hourly', None)
            if not source_dt:
                continue
            if timezone.is_aware(source_dt):
                local_dt = timezone.localtime(source_dt)
            else:
                local_dt = timezone.make_aware(source_dt)
            if local_dt < start or local_dt > end:
                continue
            hour_key = f'{local_dt.hour:02d}'
            hourly_map.setdefault(hour_key, item)
        label = relay.outgoing_feeder_name or relay.relay_name
        rows.append({
            'relay': relay,
            'label': label,
            'source_name': relay.source_feeder.name if relay.source_feeder else '-',
            'hours': [(hour, hourly_map.get(hour)) for hour in hours],
        })

    rows.sort(key=lambda row: row['label'].lower())
    return render(request, 'relaySystem/pages/feeder_hourly_readings.html', {
        'rows': rows,
        'query': query,
    })


@login_required
def auto_upload(request, slug):
    """Return the latest data point as JSON for a specific relay."""
    try:
        relay = get_object_or_404(_user_relay_queryset(request.user), code=slug)
        last = relay.data_points.order_by('-timestamp').first()
        if not last:
            return JsonResponse({'detail': 'No data'}, status=404)
        return JsonResponse(RelayDataSerializer(last).data, safe=False)
    except Exception as exc:
        logger.exception("auto_upload failed: %s", exc)
        return JsonResponse({'detail': str(exc)}, status=500)


@login_required
def relay_status(request, slug):
    """Return a one-line status payload used by the dashboard widget."""
    relay = get_object_or_404(_user_relay_queryset(request.user), code=slug)
    last = relay.data_points.order_by('-timestamp').first()
    if not last:
        return JsonResponse({'detail': 'No data'}, status=404)
    payload = {
        'relay_code': relay.code,
        'breaker_closed': bool(last.breaker_status),
        'trip_general': bool(last.trip_general),
        'current_a': last.current_a,
        'active_power': last.active_power,
        'frequency_hz': last.frequency_hz,
        'timestamp': last.timestamp.isoformat(),
        'protocol': last.protocol,
    }
    return JsonResponse(payload)


@login_required
def relay_events(request, slug):
    relay = get_object_or_404(_user_relay_queryset(request.user), code=slug)
    events = relay.events.all()[:100]
    return render(request, 'relaySystem/pages/relay_events.html',
                  {'events': events, 'relay': relay})


@login_required
def relay_faults(request, slug):
    relay = get_object_or_404(_user_relay_queryset(request.user), code=slug)
    faults = relay.fault_records.all()[:50]
    return render(request, 'relaySystem/pages/relay_faults.html',
                  {'faults': faults, 'relay': relay})


# ---------------------------------------------------------------------------
# Chart data endpoints (the dashboard uses these to draw live charts)
# ---------------------------------------------------------------------------
class RelayDataChartView(View):
    """Return the last N RelayData rows for a relay in a chart-friendly shape."""

    def get_model(self):
        return get_object_or_404(_user_relay_queryset(self.request.user), code=self.kwargs['slug'])

    def get(self, request, *args, **kwargs):
        relay = self.get_model()
        try:
            today = datetime.date.today()
            qs = relay.data_points.filter(days=today).order_by('-id')[:10]
            data = RelayDataChartSerializer(qs, many=True).data
            return JsonResponse(data, safe=False)
        except Exception as exc:
            return JsonResponse({'detail': str(exc)}, status=500)


@login_required
def get_relay_latest(request, slug):
    """Latest snapshot, used by the dashboard's "live" widget."""
    relay = get_object_or_404(_user_relay_queryset(request.user), code=slug)
    last = relay.data_points.order_by('-timestamp').first()
    if not last:
        return JsonResponse({'detail': 'No data'}, status=404)
    return JsonResponse(RelayDataSerializer(last).data)


@login_required
def get_relay_data(request, slug):
    """Return the latest snapshot - alias kept for compatibility with
    the existing front-end template set."""
    return get_relay_latest(request, slug)


@authentication_classes([TokenAuthentication])
@permission_classes([IsAuthenticated])
def get_relay_data3(request, slug):
    relay = get_object_or_404(_user_relay_queryset(request.user), code=slug)
    last = relay.data_points.order_by('-timestamp').first()
    if not last:
        return JsonResponse({'detail': 'No data'}, status=404)
    return JsonResponse(RelayDataSerializer(last).data)


@api_view(['GET'])
@authentication_classes([TokenAuthentication])
@permission_classes([IsAuthenticated])
def get_relay_data_today(request, slug):
    relay = get_object_or_404(_user_relay_queryset(request.user), code=slug)
    today = datetime.date.today()
    qs = relay.data_points.filter(days=today)
    return Response(RelayDataSerializer(qs, many=True).data)


# ---------------------------------------------------------------------------
# Cascading choice endpoints (for the relay registration form)
# ---------------------------------------------------------------------------
def get_choices(request):
    state_id = request.GET.get('state_id')
    lga = LGA.objects.values_list('id', 'localGovName').filter(state_id=state_id)
    return JsonResponse(list(lga), safe=False)


def get_choices2(request):
    state_id = request.GET.get('state_id')
    lga_choices = LGA.objects.values_list('localGovName', 'slug').filter(state_id=state_id)
    return JsonResponse(list(lga_choices), safe=False)


def get_choices3(request):
    company_id = request.GET.get('company_id')
    region_choices = Region.objects.values_list('id', 'name').filter(company_id=company_id)
    return JsonResponse(list(region_choices), safe=False)


def get_choices4(request):
    regional_office_id = request.GET.get('regional_office_id')
    area_office_choices = AreaOffice.objects.values_list('id', 'name').filter(region_id=regional_office_id)
    return JsonResponse(list(area_office_choices), safe=False)


def get_choices5(request):
    area_office_id = request.GET.get('area_office_id')
    service_centre_choices = ServiceCentre.objects.values_list('id', 'name').filter(areaOffice_id=area_office_id)
    return JsonResponse(list(service_centre_choices), safe=False)



def get_choices6(request):
    company_id = request.GET.get('company_id')
    state_choices = State.objects.values_list('id', 'stateName').filter(company_id=company_id)
    return JsonResponse(list(state_choices), safe=False)

# ---------------------------------------------------------------------------
# REST API views (for the dashboard / mobile)
# ---------------------------------------------------------------------------
class RelayListAPIView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        qs = _user_relay_queryset(request.user)
        return Response(RelaySerializer(qs, many=True).data)


class RelayDetailAPIView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request, slug):
        relay = get_object_or_404(_user_relay_queryset(request.user), code=slug)
        return Response(RelaySerializer(relay).data)


class RelayDataAPIView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request, slug):
        relay = get_object_or_404(_user_relay_queryset(request.user), code=slug)
        last = relay.data_points.order_by('-timestamp').first()
        if last is None:
            return Response({'error': 'No data'}, status=404)
        return Response(RelayDataSerializer(last).data)





























