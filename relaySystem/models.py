"""
relaySystem/models.py

Database models for the Relay Monitor System (RMS).

The system monitors PCS-9611 numerical protection relays deployed
in substations. Field devices (Raspberry Pi Pico / Arduino Nano)
poll the relays via Modbus RTU and IEC-103 protocols and publish
the data over MQTT to this server.

The main entities are:

  * Company, Region, AreaOffice, ServiceCentre, State, LGA
        - inherited from the DTMS system. They describe the
          administrative hierarchy of substations.
  * Relay
        - represents a physical PCS-9611 (or compatible) relay
          installed at a substation. It stores the network / serial
          parameters used by the field device to talk to the relay.
  * RelayData
        - a periodic measurement snapshot (currents, voltages,
          power, frequency, breaker status, etc.) published by the
          field device.
  * RelayEvent
        - a discrete event coming from the relay: trip, alarm,
          protection pickup, control command, etc.
  * RelayFaultRecord
        - a disturbance / fault record retrieved from the relay
          (COMTRADE-like summary; the actual waveform is not stored
          here, only the metadata).
  * RelayDevice
        - a Raspberry Pi Pico / Arduino Nano (or any other gateway)
          that is publishing data on behalf of one or more relays.
"""
from django.db import models
from authentications.models import User, State, LGA
from django.conf import settings
from django.urls import reverse
from django_countries.fields import CountryField
from django.utils.text import slugify
from django.utils import timezone
import hashlib
import secrets


# =============================================================================
# Administrative / Location Models (unchanged from DTMS)
# =============================================================================

class Company(models.Model):
    name = models.CharField(max_length=225)
    slug = models.SlugField(max_length=255, unique=True)
    logo = models.ImageField(upload_to='company_logos/', blank=True, null=True)
    email = models.EmailField(max_length=255, blank=True, null=True)
    phone = models.CharField(max_length=30, blank=True, null=True)
    address = models.TextField(blank=True, null=True)
    website = models.URLField(max_length=255, blank=True, null=True)
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    def save(self, *args, **kwargs):
        if not self.slug:
            self.slug = slugify(self.name)
        super().save(*args, **kwargs)

    def __str__(self):
        return f'{self.name} ({self.slug})'


class CompanyTheme(models.Model):
    company = models.OneToOneField(Company, related_name='theme', on_delete=models.CASCADE)
    page_background = models.CharField(max_length=32, default='#07111f')
    page_background_alt = models.CharField(max_length=32, default='#0b1220')
    surface_background = models.CharField(max_length=32, default='#0b1220')
    card_background = models.CharField(max_length=32, default='#0f172a')
    header_background = models.CharField(max_length=32, default='#111827')
    border_color = models.CharField(max_length=32, default='rgba(148,163,184,.12)')
    accent_color = models.CharField(max_length=32, default='#0b5b6e')
    text_color = models.CharField(max_length=32, default='#e5eef8')
    muted_text_color = models.CharField(max_length=32, default='#94a3b8')
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return f'{self.company.name} theme'


class Region(models.Model):
    company = models.ForeignKey(Company, related_name='region', on_delete=models.CASCADE)
    name = models.CharField(max_length=225)
    slug = models.SlugField(max_length=255)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=['company', 'slug'], name='unique_region_slug_per_company'),
        ]

    def save(self, *args, **kwargs):
        if not self.slug:
            self.slug = slugify(self.name)
        super().save(*args, **kwargs)

    def __str__(self):
        return f'{self.name} ({self.company.name})'


class AreaOffice(models.Model):
    region = models.ForeignKey(Region, related_name='area_office', on_delete=models.CASCADE)
    name = models.CharField(max_length=225)
    slug = models.SlugField(max_length=255)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=['region', 'slug'], name='unique_area_office_slug_per_region'),
        ]

    def save(self, *args, **kwargs):
        if not self.slug:
            self.slug = slugify(self.name)
        super().save(*args, **kwargs)

    def __str__(self):
        return f'{self.name} ({self.region.name})'


class ServiceCentre(models.Model):
    areaOffice = models.ForeignKey(AreaOffice, related_name='service_centre', on_delete=models.CASCADE)
    name = models.CharField(max_length=225)
    slug = models.SlugField(max_length=255)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=['areaOffice', 'slug'], name='unique_service_centre_slug_per_area_office'),
        ]

    def save(self, *args, **kwargs):
        if not self.slug:
            self.slug = slugify(self.name)
        super().save(*args, **kwargs)

    def __str__(self):
        return self.name

class Level(models.Model):
    company = models.ForeignKey(Company, related_name='level', on_delete=models.CASCADE)
    name = models.CharField(max_length=225)
    slug = models.SlugField(max_length=255, unique=True)

    def __str__(self):
        return self.name


class Position(models.Model):
    company = models.ForeignKey(Company, related_name='position', on_delete=models.CASCADE)
    name = models.CharField(max_length=225)
    slug = models.SlugField(max_length=255, unique=True)

    def __str__(self):
        return self.name


# =============================================================================
# Relay (PCS-9611) and supporting models
# =============================================================================

class ExternalApiKey(models.Model):
    """Company-scoped API key for external dashboards, mobile apps, and control systems."""
    SCOPE_CHOICES = (
        ('read', 'Read relay data'),
        ('ingest', 'Ingest relay data'),
        ('control', 'Send relay commands'),
        ('config', 'Read installation configuration'),
        ('admin', 'Full integration access'),
    )

    name = models.CharField(max_length=120)
    company = models.ForeignKey(Company, related_name='api_keys', on_delete=models.CASCADE)
    user = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True,
                             on_delete=models.SET_NULL, related_name='external_api_keys')
    key_prefix = models.CharField(max_length=16, db_index=True, editable=False)
    key_hash = models.CharField(max_length=128, unique=True, editable=False)
    scopes = models.CharField(
        max_length=255,
        default='read',
        help_text='Comma-separated scopes: read, ingest, control, config, admin.',
    )
    allowed_relay_codes = models.TextField(
        blank=True,
        help_text='Optional comma-separated relay codes. Blank means all company relays.',
    )
    is_active = models.BooleanField(default=True)
    last_used_at = models.DateTimeField(null=True, blank=True)
    expires_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    raw_key = None

    class Meta:
        ordering = ['company', 'name']

    @staticmethod
    def hash_key(raw_key):
        return hashlib.sha256(raw_key.encode('utf-8')).hexdigest()

    @classmethod
    def generate_raw_key(cls):
        return 'rms_' + secrets.token_urlsafe(32)

    @classmethod
    def create_key(cls, *, name, company, user=None, scopes='read', allowed_relay_codes=''):
        raw_key = cls.generate_raw_key()
        obj = cls(
            name=name,
            company=company,
            user=user,
            scopes=scopes,
            allowed_relay_codes=allowed_relay_codes,
            key_prefix=raw_key[:12],
            key_hash=cls.hash_key(raw_key),
        )
        obj.raw_key = raw_key
        obj.save()
        return obj, raw_key

    def scope_set(self):
        return {scope.strip() for scope in self.scopes.split(',') if scope.strip()}

    def has_scope(self, scope):
        scopes = self.scope_set()
        return 'admin' in scopes or scope in scopes

    def relay_code_set(self):
        return {code.strip() for code in self.allowed_relay_codes.split(',') if code.strip()}

    def can_access_relay(self, relay):
        if relay.company_id != self.company_id:
            return False
        allowed = self.relay_code_set()
        return not allowed or relay.code in allowed

    def __str__(self):
        return f'{self.name} ({self.company.slug})'


class MqttIntegrationProfile(models.Model):
    """MQTT broker/profile details for RMS or customer-owned hardware integrations."""
    PROTOCOL_CHOICES = (
        ('mqtt', 'MQTT'),
        ('mqtts', 'MQTT over TLS'),
        ('ws', 'MQTT over WebSocket'),
        ('wss', 'MQTT over secure WebSocket'),
    )

    name = models.CharField(max_length=120)
    company = models.ForeignKey(Company, related_name='mqtt_profiles', on_delete=models.CASCADE)
    relays = models.ManyToManyField('Relay', related_name='mqtt_profiles', blank=True)
    broker_url = models.CharField(max_length=255, help_text='Host or URL of the MQTT broker.')
    port = models.PositiveIntegerField(default=1883)
    transport = models.CharField(max_length=8, choices=PROTOCOL_CHOICES, default='mqtt')
    topic_root = models.CharField(max_length=64, default='rms')
    topic_template = models.CharField(
        max_length=255,
        default='{root}/{company_slug}/{relay_code}/{protocol}/{data_type}',
    )
    username = models.CharField(max_length=120, blank=True)
    password = models.CharField(max_length=255, blank=True)
    use_tls = models.BooleanField(default=False)
    client_id_prefix = models.CharField(max_length=64, default='rms-device')
    keepalive = models.PositiveIntegerField(default=60)
    qos = models.PositiveSmallIntegerField(default=1)
    is_active = models.BooleanField(default=True)
    notes = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['company', 'name']

    def build_topic(self, relay_code, protocol='modbus_rtu', data_type='data'):
        return self.topic_template.format(
            root=self.topic_root,
            company_slug=self.company.slug,
            relay_code=relay_code,
            protocol=protocol,
            data_type=data_type,
        )

    def __str__(self):
        return f'{self.name} ({self.company.slug})'

        
class Feeder33KV(models.Model):
    """33kV feeder that supplies one or more substations/stations."""
    company = models.ForeignKey(Company, related_name='feeders_33kv', on_delete=models.CASCADE)
    region = models.ForeignKey(Region, related_name='feeders_33kv', on_delete=models.PROTECT, null=True, blank=True)
    area_office = models.ForeignKey(AreaOffice, related_name='feeders_33kv', on_delete=models.PROTECT, null=True, blank=True)
    name = models.CharField(max_length=225)
    code = models.CharField(max_length=64, blank=True)
    slug = models.SlugField(max_length=255)
    source_station = models.CharField(max_length=255, blank=True, help_text='Injection station or upstream source.')
    is_active = models.BooleanField(default=True)
    notes = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = '33kv_feeder'
        ordering = ['company', 'name']
        constraints = [
            models.UniqueConstraint(fields=['company', 'slug'], name='unique_33kv_feeder_slug_per_company'),
        ]

    def save(self, *args, **kwargs):
        if not self.slug:
            self.slug = slugify(self.name)
        super().save(*args, **kwargs)

    def __str__(self):
        label = self.code or self.name
        return f'{label} ({self.company.name})'

class RelayDevice(models.Model):
    """A field gateway (Raspberry Pi Pico / Arduino Nano / Linux box) that
    polls one or more PCS-9611 relays and publishes data to the server.
    """
    DEVICE_TYPE_CHOICES = (
        ('raspberry_pi_pico', 'Raspberry Pi Pico'),
        ('arduino_nano', 'Arduino Nano'),
        ('raspberry_pi', 'Raspberry Pi'),
        ('linux_gateway', 'Linux Gateway'),
        ('other', 'Other'),
    )

    name = models.CharField(max_length=100)
    device_id = models.CharField(max_length=64, unique=True,
                                 help_text='Unique identifier of the gateway (MAC / serial).')
    device_type = models.CharField(max_length=32, choices=DEVICE_TYPE_CHOICES,
                                   default='raspberry_pi_pico')
    company = models.ForeignKey(Company, related_name='devices', on_delete=models.CASCADE)
    firmware_version = models.CharField(max_length=32, blank=True, null=True)
    ip_address = models.GenericIPAddressField(null=True, blank=True)
    last_seen = models.DateTimeField(null=True, blank=True)
    is_online = models.BooleanField(default=False)
    notes = models.TextField(blank=True, null=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)


    def __str__(self):
        return f'{self.name} [{self.device_id}] ({self.device_type})'


class Relay(models.Model):
    """A PCS-9611 (or compatible) numerical protection relay deployed at a
    substation. Replaces the old "Station" model.
    """
    RELAY_MODEL_CHOICES = (
        ('PCS-9611', 'NR Electric PCS-9611'),
        ('PCS-9611L', 'NR Electric PCS-9611L'),
        ('PCS-9611S', 'NR Electric PCS-9611S'),
        ('REF615', 'ABB REF615'),
        ('P543', 'MiCOM P543'),
        ('other', 'Other / Generic'),
    )

    PROTOCOL_CHOICES = (
        ('modbus_rtu', 'Modbus RTU'),
        ('iec_103', 'IEC 60870-103'),
        ('modbus_tcp', 'Modbus TCP'),
        ('iec_104', 'IEC 60870-104'),
        ('dnp3', 'DNP3'),
    )
    SERVER_TRANSPORT_CHOICES = (
        ('mqtt', 'MQTT only'),
        ('radio_dnp3', 'Radio DNP3 only'),
        ('mqtt_radio_dnp3', 'MQTT + Radio DNP3 fallback'),
    )

    FUNCTION_CHOICES = (
        ('feeder', 'Feeder Protection'),
        ('transformer', 'Transformer Protection'),
        ('line', 'Transmission Line'),
        ('busbar', 'Busbar Protection'),
        ('generator', 'Generator Protection'),
        ('motor', 'Motor Protection'),
        ('capacitor', 'Capacitor Bank'),
        ('other', 'Other'),
    )

    company = models.ForeignKey(Company, related_name='relays', on_delete=models.PROTECT)
    region = models.ForeignKey(Region, related_name='relays', on_delete=models.PROTECT)
    area_office = models.ForeignKey(AreaOffice, related_name='relays', on_delete=models.PROTECT)
    service_centre = models.ForeignKey(ServiceCentre, related_name='relays',
                                        on_delete=models.PROTECT, null=True, blank=True)
    source_feeder = models.ForeignKey('Feeder33KV', related_name='relays',
                                      on_delete=models.PROTECT, null=True, blank=True,
                                      help_text='33kV feeder supplying this station.')
    outgoing_feeder_name = models.CharField(max_length=255, blank=True, null=True,
                                           help_text='Outgoing feeder name used on hourly feeder reports.')
    device = models.ForeignKey(RelayDevice, related_name='relays',
                               on_delete=models.SET_NULL, null=True, blank=True,
                               help_text='Field gateway that polls this relay.')

    # Identity
    relay_name = models.CharField(max_length=255)
    code = models.CharField(max_length=64, unique=True,
                            help_text='Unique relay code, used as the MQTT identifier.')
    slug = models.SlugField(max_length=255, unique=True, blank=True)
    relay_model = models.CharField(max_length=32, choices=RELAY_MODEL_CHOICES,
                                   default='PCS-9611')
    function = models.CharField(max_length=32, choices=FUNCTION_CHOICES, default='feeder')

    # Physical / electrical ratings
    rated_voltage_kv = models.FloatField(null=True, blank=True)
    rated_current_a = models.FloatField(null=True, blank=True)
    rated_frequency_hz = models.FloatField(default=50.0)
    ct_ratio_primary = models.FloatField(null=True, blank=True)
    ct_ratio_secondary = models.FloatField(default=5.0)
    vt_ratio_primary = models.FloatField(null=True, blank=True)
    vt_ratio_secondary = models.FloatField(default=110.0)

    # Communication parameters
    server_transport = models.CharField(max_length=32, choices=SERVER_TRANSPORT_CHOICES,
                                        default='mqtt_radio_dnp3',
                                        help_text='How the field gateway sends data to the server/cloud.')
    store_and_forward_enabled = models.BooleanField(default=True,
                                                    help_text='Hardware buffers samples while offline and replays them when MQTT returns.')
    radio_dnp3_node_id = models.CharField(max_length=64, blank=True, null=True,
                                          help_text='Secure radio DNP3 node/station id used by the gateway.')
    radio_dnp3_peer_nodes = models.TextField(blank=True, null=True,
                                             help_text='Comma-separated trusted station node ids that may relay buffered data.')
    protocol_primary = models.CharField(max_length=20, choices=PROTOCOL_CHOICES,
                                        default='modbus_rtu')
    protocol_secondary = models.CharField(max_length=20, choices=PROTOCOL_CHOICES,
                                          default='iec_103', blank=True, null=True)
    serial_port = models.CharField(max_length=32, blank=True, null=True,
                                   help_text='e.g. /dev/ttyUSB0, COM3')
    baud_rate = models.IntegerField(default=9600)
    parity = models.CharField(max_length=1, default='N',
                              choices=(('N', 'None'), ('E', 'Even'), ('O', 'Odd')))
    stop_bits = models.IntegerField(default=1, choices=((1, 1), (2, 2)))
    slave_id = models.IntegerField(default=1, help_text='Modbus slave / IEC-103 link address.')
    tcp_host = models.GenericIPAddressField(null=True, blank=True)
    tcp_port = models.IntegerField(null=True, blank=True)

    # Location
    location = models.CharField(max_length=255, blank=True, null=True)
    substation_name = models.CharField(max_length=255, blank=True, null=True)
    bay_number = models.CharField(max_length=32, blank=True, null=True)
    longitude = models.FloatField(null=True, blank=True)
    latitude = models.FloatField(null=True, blank=True)
    country = CountryField(blank_label='(select country)')
    state = models.ForeignKey(State, related_name='relays', on_delete=models.PROTECT)
    local_gov_area = models.CharField(max_length=225, null=True, blank=True)
    zipcode = models.CharField(max_length=20, null=True, blank=True)

    # Authorization / access
    profile = models.ManyToManyField(User, related_name='relay_user', blank=True)

    # Lifecycle
    installed_at = models.DateField(null=True, blank=True)
    commissioned_at = models.DateField(null=True, blank=True)
    is_active = models.BooleanField(default=True)
    notes = models.TextField(blank=True, null=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    def save(self, *args, **kwargs):
        if not self.slug:
            self.slug = slugify(self.code)
        super().save(*args, **kwargs)

    def get_absolute_url(self):
        return reverse('relaysystem:relay_detail', args=[self.code])

    def __str__(self):
        return f'{self.code} ({self.relay_model})'

class RelayUserPermission(models.Model):
    """Per-user station permission: view only or view plus operate/control."""
    PERMISSION_CHOICES = (
        ('view', 'View only'),
        ('operate', 'View and operate'),
    )

    relay = models.ForeignKey(Relay, related_name='user_permissions', on_delete=models.CASCADE)
    user = models.ForeignKey(settings.AUTH_USER_MODEL, related_name='relay_permissions', on_delete=models.CASCADE)
    permission = models.CharField(max_length=16, choices=PERMISSION_CHOICES, default='view')
    granted_by = models.ForeignKey(settings.AUTH_USER_MODEL, related_name='granted_relay_permissions', on_delete=models.SET_NULL, null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['relay__code', 'user__first_name', 'user__last_name']
        constraints = [
            models.UniqueConstraint(fields=['relay', 'user'], name='unique_relay_permission_per_user'),
        ]

    @property
    def can_operate(self):
        return self.permission == 'operate'

    def __str__(self):
        return f'{self.user} - {self.relay.code} ({self.get_permission_display()})'

class RelayData(models.Model):
    INGRESS_TRANSPORT_CHOICES = (
        ('mqtt', 'MQTT live'),
        ('radio_dnp3', 'Radio DNP3 live'),
        ('radio_dnp3_replay', 'Radio DNP3 buffered replay'),
        ('http', 'HTTP fallback'),
    )
    """A periodic measurement snapshot from a relay.

    Replaces the old `Data` model. The fields are tailored to PCS-9611
    measurements (currents, voltages, power, frequency, breaker status,
    protection-element flags). All measurements are stored in primary
    (engineering) units.

    A field device publishes one of these every few seconds (configurable
    via the MQTT_POLL_INTERVAL_* settings).
    """
    days = models.DateField()
    timestamp = models.DateTimeField(db_index=True)
    hourly = models.TimeField()

    # Voltages (line-to-line, primary kV)
    voltage_ab = models.FloatField(null=True, blank=True)
    voltage_bc = models.FloatField(null=True, blank=True)
    voltage_ca = models.FloatField(null=True, blank=True)
    voltage_an = models.FloatField(null=True, blank=True)
    voltage_bn = models.FloatField(null=True, blank=True)
    voltage_cn = models.FloatField(null=True, blank=True)

    # Currents (A, primary)
    current_a = models.FloatField(null=True, blank=True)
    current_b = models.FloatField(null=True, blank=True)
    current_c = models.FloatField(null=True, blank=True)
    current_neutral = models.FloatField(null=True, blank=True)

    # Active / reactive / apparent power (MW, MVAr, MVA)
    active_power = models.FloatField(null=True, blank=True)
    reactive_power = models.FloatField(null=True, blank=True)
    apparent_power = models.FloatField(null=True, blank=True)
    power_factor = models.FloatField(null=True, blank=True)

    # Frequency, demand
    frequency_hz = models.FloatField(null=True, blank=True)
    active_power_demand = models.FloatField(null=True, blank=True)
    reactive_power_demand = models.FloatField(null=True, blank=True)

    # Energy (MWh / MVArh) - cumulative
    active_energy_import = models.FloatField(null=True, blank=True)
    active_energy_export = models.FloatField(null=True, blank=True)
    reactive_energy_import = models.FloatField(null=True, blank=True)
    reactive_energy_export = models.FloatField(null=True, blank=True)

    # Breaker / switchgear status (single-bit digital inputs)
    breaker_status = models.BooleanField(default=False,
                                         help_text='True = breaker closed.')
    breaker_trip_coil_healthy = models.BooleanField(default=True)
    breaker_close_coil_healthy = models.BooleanField(default=True)
    spring_charged = models.BooleanField(default=True)
    sf6_pressure_ok = models.BooleanField(default=True)

    # Protection element pickup / trip flags
    pickup_overcurrent = models.BooleanField(default=False)
    pickup_distance = models.BooleanField(default=False)
    pickup_differential = models.BooleanField(default=False)
    pickup_earth_fault = models.BooleanField(default=False)
    pickup_undervoltage = models.BooleanField(default=False)
    pickup_overvoltage = models.BooleanField(default=False)
    pickup_frequency = models.BooleanField(default=False)
    trip_general = models.BooleanField(default=False)

    # Internal relay diagnostics
    relay_temperature_c = models.FloatField(null=True, blank=True)
    battery_voltage = models.FloatField(null=True, blank=True)
    self_test_ok = models.BooleanField(default=True)
    comms_quality = models.FloatField(default=100.0,
                                      help_text='0-100%, percent of expected polls that succeeded.')

    # Provenance
    protocol = models.CharField(max_length=20,
                                choices=Relay.PROTOCOL_CHOICES,
                                default='modbus_rtu')
    ingress_transport = models.CharField(max_length=32,
                                         choices=INGRESS_TRANSPORT_CHOICES,
                                         default='mqtt',
                                         help_text='Transport path used by the gateway to deliver this sample.')
    buffered = models.BooleanField(default=False,
                                   help_text='True when firmware stored the sample before replaying it.')
    source_device_id = models.CharField(max_length=64, blank=True, null=True,
                                        help_text='Gateway id that originally collected or replayed the sample.')
    radio_route = models.CharField(max_length=255, blank=True, null=True,
                                   help_text='Radio DNP3 relay path, e.g. NODE-A>NODE-B>MQTT.')
    firmware_sequence = models.CharField(max_length=64, blank=True, null=True,
                                         help_text='Firmware sequence/id used to deduplicate buffered packets.')
    received_at = models.DateTimeField(default=timezone.now)
    relay = models.ForeignKey(Relay, related_name='data_points', on_delete=models.CASCADE)

    class Meta:
        get_latest_by = ['days', 'timestamp']
        ordering = ['-timestamp']
        indexes = [
            models.Index(fields=['relay', '-timestamp']),
            models.Index(fields=['relay', 'days']),
        ]

    def __str__(self):
        return f'{self.relay.code} @ {self.timestamp:%Y-%m-%d %H:%M:%S}'


class RelayEvent(models.Model):
    """A discrete event emitted by a relay (trip, alarm, control, etc.)."""
    EVENT_TYPE_CHOICES = (
        ('trip', 'Trip'),
        ('close', 'Close'),
        ('alarm', 'Alarm'),
        ('pickup', 'Pickup'),
        ('lockout', 'Lockout'),
        ('control', 'Control Command'),
        ('settings_change', 'Settings Change'),
        ('self_test', 'Self Test'),
        ('comms', 'Communication'),
        ('other', 'Other'),
    )

    SEVERITY_CHOICES = (
        ('info', 'Info'),
        ('warning', 'Warning'),
        ('critical', 'Critical'),
    )

    relay = models.ForeignKey(Relay, related_name='events', on_delete=models.CASCADE)
    event_type = models.CharField(max_length=32, choices=EVENT_TYPE_CHOICES)
    severity = models.CharField(max_length=16, choices=SEVERITY_CHOICES, default='info')
    description = models.TextField(blank=True, null=True)
    function_code = models.CharField(max_length=64, blank=True, null=True,
                                      help_text='IEC-103 function / information number, etc.')
    raw_payload = models.JSONField(null=True, blank=True,
                                    help_text='Original payload received from the field device.')
    timestamp = models.DateTimeField(db_index=True)
    acknowledged = models.BooleanField(default=False)
    acknowledged_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True,
                                         on_delete=models.SET_NULL,
                                         related_name='acknowledged_events')
    acknowledged_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-timestamp']
        indexes = [
            models.Index(fields=['relay', '-timestamp']),
            models.Index(fields=['event_type', '-timestamp']),
        ]

    def __str__(self):
        return f'{self.relay.code} {self.event_type} @ {self.timestamp:%Y-%m-%d %H:%M:%S}'


class RelayFaultRecord(models.Model):
    """Metadata of a fault / disturbance record retrieved from a relay.
    The actual COMTRADE waveform is not stored here; the file (if any) is
    stored on disk and referenced via `waveform_path`.
    """
    relay = models.ForeignKey(Relay, related_name='fault_records', on_delete=models.CASCADE)
    fault_number = models.IntegerField()
    started_at = models.DateTimeField()
    cleared_at = models.DateTimeField(null=True, blank=True)
    duration_ms = models.FloatField(null=True, blank=True)
    fault_type = models.CharField(max_length=64, blank=True, null=True)
    fault_location_km = models.FloatField(null=True, blank=True)
    fault_current_a = models.FloatField(null=True, blank=True)
    fault_voltage_kv = models.FloatField(null=True, blank=True)
    phases_involved = models.CharField(max_length=16, blank=True, null=True,
                                       help_text='e.g. "A", "AB", "ABC"')
    triggered_protection = models.CharField(max_length=255, blank=True, null=True)
    waveform_path = models.CharField(max_length=512, blank=True, null=True)
    comtrade_file = models.FileField(
        upload_to='comtrade/',
        null=True,
        blank=True,
        help_text='Optional COMTRADE waveform file (.cfg + .dat) exported from the relay.',
    )
    raw_payload = models.JSONField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-started_at']
        unique_together = ('relay', 'fault_number')
        indexes = [
            models.Index(fields=['relay', '-started_at']),
        ]

    def __str__(self):
        return f'{self.relay.code} fault#{self.fault_number} @ {self.started_at:%Y-%m-%d %H:%M:%S}'


class RelayCommand(models.Model):
    """A control command sent TO a relay (close, trip, settings change, etc.).
    Useful for audit trail and for synchronising commands sent through
    other SCADA / HMI tools.
    """
    COMMAND_TYPE_CHOICES = (
        ('trip', 'Trip Breaker'),
        ('close', 'Close Breaker'),
        ('block', 'Block Protection'),
        ('unblock', 'Unblock Protection'),
        ('settings_load', 'Load Settings'),
        ('settings_read', 'Read Settings'),
        ('reset', 'Reset'),
        ('other', 'Other'),
    )

    STATUS_CHOICES = (
        ('pending', 'Pending'),
        ('sent', 'Sent'),
        ('acked', 'Acknowledged'),
        ('failed', 'Failed'),
        ('timeout', 'Timeout'),
    )

    relay = models.ForeignKey(Relay, related_name='commands', on_delete=models.CASCADE)
    command_type = models.CharField(max_length=32, choices=COMMAND_TYPE_CHOICES)
    issued_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True,
                                   on_delete=models.SET_NULL,
                                   related_name='issued_relay_commands')
    issued_at = models.DateTimeField(auto_now_add=True)
    status = models.CharField(max_length=16, choices=STATUS_CHOICES, default='pending')
    response = models.TextField(blank=True, null=True)
    response_at = models.DateTimeField(null=True, blank=True)
    raw_payload = models.JSONField(null=True, blank=True)

    class Meta:
        ordering = ['-issued_at']

    def __str__(self):
        return f'{self.relay.code} {self.command_type} ({self.status}) @ {self.issued_at:%Y-%m-%d %H:%M:%S}'











class DesktopActivity(models.Model):
    """Audit trail for ADAQAC desktop operator activity synchronized to RMS."""
    ACTION_CHOICES = (
        ('login', 'Login'),
        ('logout', 'Logout'),
        ('connect', 'Connect Hardware'),
        ('disconnect', 'Disconnect Hardware'),
        ('read_now', 'Read Now'),
        ('sync_now', 'Sync Server'),
        ('breaker_open', 'Open Breaker'),
        ('breaker_close', 'Close Breaker'),
        ('hardware_message', 'Hardware Message'),
        ('settings_change', 'Settings Change'),
        ('other', 'Other'),
    )

    operator = models.ForeignKey(settings.AUTH_USER_MODEL, related_name='desktop_activities', on_delete=models.PROTECT)
    relay = models.ForeignKey(Relay, related_name='desktop_activities', on_delete=models.SET_NULL, null=True, blank=True)
    action = models.CharField(max_length=32, choices=ACTION_CHOICES)
    device_id = models.CharField(max_length=64, blank=True)
    workstation = models.CharField(max_length=120, blank=True)
    serial_port = models.CharField(max_length=64, blank=True)
    message = models.TextField(blank=True)
    payload = models.JSONField(default=dict, blank=True)
    client_timestamp = models.DateTimeField(null=True, blank=True)
    received_at = models.DateTimeField(default=timezone.now)

    class Meta:
        ordering = ['-received_at']
        indexes = [
            models.Index(fields=['operator', '-received_at']),
            models.Index(fields=['action', '-received_at']),
            models.Index(fields=['device_id', '-received_at']),
        ]

    def __str__(self):
        return f'{self.operator} {self.action} @ {self.received_at:%Y-%m-%d %H:%M:%S}'
