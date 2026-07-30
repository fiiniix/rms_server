"""
relaySystem/forms.py
"""
from django import forms
from .models import (
    Relay, Company, Region, AreaOffice, ServiceCentre, Feeder33KV, State, LGA,
    RelayDevice, RelayUserPermission,
)
from authentications.models import CompanyUser

def _staff_level_number(value):
    text = str(value or '').lower()
    for number in range(1, 6):
        if text in (str(number), f'level {number}', f'level_{number}') or f'level {number}' in text:
            return number
    return None


def _user_staff_level_number(user):
    profile = getattr(user, 'company_profile', None)
    return _staff_level_number(getattr(profile or user, 'staff_level', None))


def _user_region_name(user):
    profile = getattr(user, 'company_profile', None)
    return getattr(profile or user, 'regional_office', None)

class SearchRelay(forms.Form):
    q = forms.CharField(
        max_length=255,
        required=False,
        widget=forms.TextInput(attrs={
            'placeholder': 'Search by code, substation, area, region, state...',
            'class': 'form-control',
        })
    )


class Search(forms.Form):
    q = forms.CharField(max_length=255, required=False)


class RelayForm(forms.ModelForm):
    server_transport = forms.ChoiceField(
        choices=Relay.SERVER_TRANSPORT_CHOICES,
        initial='mqtt_radio_dnp3',
        required=False,
        label='Server transport',
        help_text='MQTT is primary; Radio DNP3 can securely route/buffer data through nearby stations when internet is down.',
        widget=forms.Select(attrs={'class': 'form-control'}),
    )

    operation_users = forms.ModelMultipleChoiceField(
        queryset=CompanyUser.objects.none(),
        required=False,
        label='Users allowed to operate',
        widget=forms.SelectMultiple(attrs={'class': 'form-control searchable-operation-select', 'data-live-search': 'true', 'data-actions-box': 'true'}),
    )

    class Meta:
        model = Relay
        fields = [
            'company', 'region', 'area_office', 'service_centre', 'source_feeder',
            'relay_name', 'code', 'relay_model', 'function', 'outgoing_feeder_name',
            'rated_voltage_kv', 'rated_current_a', 'rated_frequency_hz',
            'ct_ratio_primary', 'ct_ratio_secondary',
            'vt_ratio_primary', 'vt_ratio_secondary',
            'server_transport', 'store_and_forward_enabled', 'radio_dnp3_node_id', 'radio_dnp3_peer_nodes', 'protocol_primary', 'protocol_secondary',
            'serial_port', 'baud_rate', 'parity', 'stop_bits', 'slave_id',
            'tcp_host', 'tcp_port',
            'location', 'substation_name', 'bay_number',
            'longitude', 'latitude', 'country', 'state', 'local_gov_area',
            'zipcode', 'installed_at', 'commissioned_at', 'is_active', 'notes',
        ]
        widgets = {
            'relay_name': forms.TextInput(attrs={'class': 'form-control'}),
            'outgoing_feeder_name': forms.TextInput(attrs={'class': 'form-control'}),
            'code': forms.TextInput(attrs={'class': 'form-control'}),
            'location': forms.TextInput(attrs={'class': 'form-control'}),
            'substation_name': forms.TextInput(attrs={'class': 'form-control'}),
            'bay_number': forms.TextInput(attrs={'class': 'form-control'}),
            'notes': forms.Textarea(attrs={'rows': 3, 'class': 'form-control'}),
        }

    def __init__(self, *args, **kwargs):
        company = kwargs.pop('company', None)
        super().__init__(*args, **kwargs)
        if company and 'company' in self.fields:
            self.fields['company'].initial = company
            self.fields['company'].disabled = True
        for f in self.fields.values():
            if not f.widget.attrs.get('class'):
                f.widget.attrs['class'] = 'form-control'
        if 'store_and_forward_enabled' in self.fields:
            self.fields['store_and_forward_enabled'].label = 'Store and forward when offline'
            self.fields['store_and_forward_enabled'].help_text = 'Firmware keeps samples locally and replays them through MQTT after network returns.'
        if 'radio_dnp3_node_id' in self.fields:
            self.fields['radio_dnp3_node_id'].label = 'Radio DNP3 node id'
        if 'radio_dnp3_peer_nodes' in self.fields:
            self.fields['radio_dnp3_peer_nodes'].label = 'Trusted radio relay nodes'
            self.fields['radio_dnp3_peer_nodes'].widget.attrs['rows'] = 2
            self.fields['radio_dnp3_peer_nodes'].help_text = 'Comma-separated station node ids allowed to forward secure buffered packets.'
        if 'protocol_primary' in self.fields:
            self.fields['protocol_primary'].label = 'Relay polling protocol'
            self.fields['protocol_primary'].help_text = 'Protocol used between the field gateway and the protection relay.'
        if 'protocol_secondary' in self.fields:
            self.fields['protocol_secondary'].label = 'Secondary relay protocol'
            self.fields['protocol_secondary'].help_text = 'Optional backup relay polling protocol.'
        if company:
            self.set_company_users_queryset(company)
        if self.instance and self.instance.pk:
            self.fields['operation_users'].initial = self.instance.user_permissions.filter(permission='operate').values_list('user_id', flat=True)

    def set_company_users_queryset(self, company):
        if 'operation_users' in self.fields and company:
            self.fields['operation_users'].queryset = CompanyUser.objects.filter(company=company)

    def sync_user_permissions(self, granted_by=None):
        if not self.instance or not self.instance.pk:
            return
        operation_users = list(self.cleaned_data.get('operation_users') or [])
        operation_user_ids = {user.pk for user in operation_users}
        self.instance.user_permissions.exclude(user_id__in=operation_user_ids).delete()
        for user in operation_users:
            RelayUserPermission.objects.update_or_create(
                relay=self.instance,
                user=user,
                defaults={
                    'permission': 'operate',
                    'granted_by': granted_by if getattr(granted_by, 'pk', None) else None,
                },
            )

class RelayForm2(RelayForm):
    """Variant without company/region fields for restricted users."""
    operation_users = forms.ModelMultipleChoiceField(
        queryset=CompanyUser.objects.none(),
        required=False,
        label='Users allowed to operate',
        widget=forms.SelectMultiple(attrs={'class': 'form-control searchable-operation-select', 'data-live-search': 'true', 'data-actions-box': 'true'}),
    )
    class Meta(RelayForm.Meta):
        fields = [
            'area_office', 'service_centre', 'source_feeder',
            'relay_name', 'code', 'relay_model', 'function', 'outgoing_feeder_name',
            'server_transport', 'store_and_forward_enabled', 'radio_dnp3_node_id', 'radio_dnp3_peer_nodes', 'protocol_primary', 'serial_port', 'baud_rate', 'slave_id',
            'location', 'substation_name', 'country', 'state', 'is_active',
            'operation_users',
        ]
    def __init__(self, *args, **kwargs):
        company = kwargs.pop('company', None)
        super().__init__(*args, **kwargs)
        if company and 'company' in self.fields:
            self.fields['company'].initial = company
            self.fields['company'].disabled = True
        if company:
            self.set_company_users_queryset(company)
        if self.instance and self.instance.pk:
            self.fields['operation_users'].initial = self.instance.user_permissions.filter(permission='operate').values_list('user_id', flat=True)


class RelayUpdate(RelayForm):
    class Meta(RelayForm.Meta):
        fields = RelayForm.Meta.fields


class MultiRelayDeviceForm(forms.ModelForm):
    class Meta:
        model = RelayDevice
        fields = ['name', 'device_id', 'device_type', 'company', 'firmware_version', 'ip_address', 'notes']
        widgets = {
            'name': forms.TextInput(attrs={'class': 'form-control'}),
            'device_id': forms.TextInput(attrs={'class': 'form-control'}),
            'device_type': forms.Select(attrs={'class': 'form-control'}),
            'company': forms.Select(attrs={'class': 'form-control'}),
            'firmware_version': forms.TextInput(attrs={'class': 'form-control'}),
            'ip_address': forms.TextInput(attrs={'class': 'form-control'}),
            'notes': forms.Textarea(attrs={'class': 'form-control', 'rows': 3}),
        }

    def __init__(self, *args, **kwargs):
        company = kwargs.pop('company', None)
        super().__init__(*args, **kwargs)
        if 'name' in self.fields:
            self.fields['name'].label = 'Gateway name'
            self.fields['name'].help_text = 'Use the station gateway name. This gateway will later serve multiple relays.'
        if 'device_id' in self.fields:
            self.fields['device_id'].label = 'Gateway ID'
            self.fields['device_id'].help_text = 'Unique device identifier for this station gateway.'
        if company and 'company' in self.fields:
            self.fields['company'].initial = company
            self.fields['company'].disabled = True


class MultiRelayForm(RelayForm):
    SHARED_FIELDS = {
        'company', 'region', 'area_office', 'service_centre', 'source_feeder',
        'protocol_primary', 'protocol_secondary',
        'server_transport', 'store_and_forward_enabled', 'radio_dnp3_node_id',
        'radio_dnp3_peer_nodes', 'serial_port', 'baud_rate', 'parity', 'stop_bits', 'slave_id', 'tcp_host', 'tcp_port',
        'location', 'substation_name', 'bay_number', 'longitude', 'latitude', 'country', 'state', 'local_gov_area', 'zipcode',
        'operation_users',
    }

    class Meta(RelayForm.Meta):
        fields = [
            'company', 'region', 'area_office', 'service_centre', 'source_feeder',
            'relay_name', 'code', 'relay_model', 'function', 'outgoing_feeder_name',
            'rated_voltage_kv', 'rated_current_a', 'rated_frequency_hz',
            'ct_ratio_primary', 'ct_ratio_secondary', 'vt_ratio_primary', 'vt_ratio_secondary',
            'protocol_primary', 'protocol_secondary',
            'location', 'substation_name', 'bay_number', 'longitude', 'latitude', 'country', 'state', 'local_gov_area', 'zipcode',
            'installed_at', 'commissioned_at', 'is_active', 'notes', 'operation_users',
        ]

    def __init__(self, *args, **kwargs):
        company = kwargs.pop('company', None)
        show_shared_fields = kwargs.pop('show_shared_fields', True)
        super().__init__(*args, **kwargs)
        self.shared_fields_visible = show_shared_fields
        if company and 'company' in self.fields:
            self.fields['company'].initial = company
            self.fields['company'].disabled = True
        if company:
            self.set_company_users_queryset(company)
        if 'server_transport' in self.fields:
            self.fields['server_transport'].initial = 'mqtt_radio_dnp3'
            self.fields['server_transport'].disabled = True
        if 'store_and_forward_enabled' in self.fields:
            self.fields['store_and_forward_enabled'].initial = True
            self.fields['store_and_forward_enabled'].disabled = True
        if 'radio_dnp3_node_id' in self.fields:
            self.fields['radio_dnp3_node_id'].required = True
        if 'radio_dnp3_peer_nodes' in self.fields:
            self.fields['radio_dnp3_peer_nodes'].required = False
        if not show_shared_fields:
            for name in list(self.SHARED_FIELDS):
                self.fields.pop(name, None)

    def shared_field_values_missing(self):
        """Return True when the instance still needs shared collector values."""
        instance = getattr(self, 'instance', None)
        if not instance or not getattr(instance, 'pk', None):
            return True
        for name in self.SHARED_FIELDS:
            if not hasattr(instance, name):
                continue
            value = getattr(instance, name)
            if value in (None, '', [], (), {}):
                return True
        return False

    def clean(self):
        cleaned = super().clean()
        if 'server_transport' in cleaned:
            cleaned['server_transport'] = 'mqtt_radio_dnp3'
        if 'store_and_forward_enabled' in cleaned:
            cleaned['store_and_forward_enabled'] = True
        return cleaned


class RelayDeviceForm(forms.ModelForm):

    class Meta:
        model = RelayDevice
        fields = '__all__'

















