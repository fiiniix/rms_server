"""
relaySystem/admin.py
"""
from django.contrib import admin
from .models import (
    Company, CompanyTheme, Region, AreaOffice, ServiceCentre, Feeder33KV, Level, Position,
    Relay, RelayData, RelayEvent, RelayFaultRecord, RelayDevice, RelayCommand, RelayUserPermission,
    ExternalApiKey, MqttIntegrationProfile,
)


@admin.register(Company)
class CompanyAdmin(admin.ModelAdmin):
    list_display = ('name', 'slug', 'email', 'phone', 'is_active')
    list_filter = ('is_active',)
    search_fields = ('name', 'slug', 'email')
    prepopulated_fields = {'slug': ('name',)}



@admin.register(CompanyTheme)
class CompanyThemeAdmin(admin.ModelAdmin):
    list_display = ('company', 'accent_color', 'page_background', 'surface_background', 'updated_at')
    search_fields = ('company__name', 'company__slug')

@admin.register(Region)
class RegionAdmin(admin.ModelAdmin):
    list_display = ('name', 'company')
    search_fields = ('name',)


@admin.register(AreaOffice)
class AreaOfficeAdmin(admin.ModelAdmin):
    list_display = ('name', 'region')
    search_fields = ('name',)


@admin.register(ServiceCentre)
class ServiceCentreAdmin(admin.ModelAdmin):
    list_display = ('name', 'areaOffice')
    search_fields = ('name',)



@admin.register(Feeder33KV)
class Feeder33KVAdmin(admin.ModelAdmin):
    list_display = ('name', 'code', 'company', 'region', 'area_office', 'source_station', 'is_active')
    list_filter = ('company', 'region', 'area_office', 'is_active')
    search_fields = ('name', 'code', 'source_station', 'company__name')
    prepopulated_fields = {'slug': ('name',)}

@admin.register(Level)
class LevelAdmin(admin.ModelAdmin):
    list_display = ('name', 'company')


@admin.register(Position)
class PositionAdmin(admin.ModelAdmin):
    list_display = ('name', 'company')


@admin.register(RelayDevice)
class RelayDeviceAdmin(admin.ModelAdmin):
    list_display = ('name', 'device_id', 'device_type', 'company',
                    'is_online', 'last_seen', 'ip_address')
    list_filter = ('device_type', 'is_online', 'company')
    search_fields = ('name', 'device_id')


@admin.register(Relay)
class RelayAdmin(admin.ModelAdmin):
    list_display = ('code', 'relay_name', 'relay_model', 'function',
                    'company', 'area_office', 'source_feeder', 'server_transport', 'protocol_primary', 'is_active')
    list_filter = ('relay_model', 'function', 'server_transport', 'protocol_primary',
                   'company', 'source_feeder', 'is_active')
    search_fields = ('code', 'relay_name', 'substation_name', 'bay_number')
    readonly_fields = ('slug', 'created_at', 'updated_at')


@admin.register(RelayData)
class RelayDataAdmin(admin.ModelAdmin):
    list_display = ('relay', 'timestamp', 'protocol', 'ingress_transport', 'buffered', 'voltage_ab',
                    'current_a', 'active_power', 'breaker_status',
                    'trip_general')
    list_filter = ('protocol', 'ingress_transport', 'buffered', 'trip_general', 'breaker_status', 'relay')
    date_hierarchy = 'timestamp'
    readonly_fields = ('relay', 'timestamp', 'days', 'hourly')


@admin.register(RelayEvent)
class RelayEventAdmin(admin.ModelAdmin):
    list_display = ('relay', 'event_type', 'severity', 'timestamp',
                    'acknowledged')
    list_filter = ('event_type', 'severity', 'acknowledged')
    search_fields = ('relay__code', 'description')
    date_hierarchy = 'timestamp'


@admin.register(RelayFaultRecord)
class RelayFaultRecordAdmin(admin.ModelAdmin):
    list_display = ('relay', 'fault_number', 'started_at', 'cleared_at',
                    'fault_type', 'phases_involved', 'fault_current_a')
    list_filter = ('fault_type', 'relay')
    search_fields = ('relay__code',)
    date_hierarchy = 'started_at'


@admin.register(RelayCommand)
class RelayCommandAdmin(admin.ModelAdmin):
    list_display = ('relay', 'command_type', 'status', 'issued_at',
                    'issued_by')
    list_filter = ('command_type', 'status')
    search_fields = ('relay__code',)


@admin.register(RelayUserPermission)
class RelayUserPermissionAdmin(admin.ModelAdmin):
    list_display = ('relay', 'user', 'permission', 'granted_by', 'updated_at')
    list_filter = ('permission', 'relay__company')
    search_fields = ('relay__code', 'relay__relay_name', 'user__email', 'user__first_name', 'user__last_name')
    autocomplete_fields = ('relay', 'user', 'granted_by')

@admin.register(ExternalApiKey)
class ExternalApiKeyAdmin(admin.ModelAdmin):
    list_display = ('name', 'company', 'key_prefix', 'scopes', 'is_active', 'last_used_at', 'expires_at')
    list_filter = ('company', 'is_active')
    search_fields = ('name', 'company__name', 'key_prefix', 'allowed_relay_codes')
    readonly_fields = ('key_prefix', 'key_hash', 'last_used_at', 'created_at', 'updated_at')
    fieldsets = (
        (None, {'fields': ('name', 'company', 'user', 'scopes', 'allowed_relay_codes', 'is_active')}),
        ('Key metadata', {'fields': ('key_prefix', 'key_hash', 'last_used_at', 'expires_at')}),
        ('Timestamps', {'fields': ('created_at', 'updated_at')}),
    )


@admin.register(MqttIntegrationProfile)
class MqttIntegrationProfileAdmin(admin.ModelAdmin):
    list_display = ('name', 'company', 'broker_url', 'port', 'transport', 'topic_root', 'is_active')
    list_filter = ('company', 'transport', 'use_tls', 'is_active')
    search_fields = ('name', 'company__name', 'broker_url', 'topic_root')
    filter_horizontal = ('relays',)



