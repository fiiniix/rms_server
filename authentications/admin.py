from django import forms
from django.contrib import admin
from django.contrib.auth import get_user_model
from django.contrib.auth.admin import UserAdmin as BaseUserAdmin
from django.contrib.admin.forms import AdminAuthenticationForm
from django.contrib.auth.models import Permission
from django.utils.translation import gettext_lazy as _
from .forms import *
from .models import *
from relaySystem.models import Company, Region, AreaOffice, ServiceCentre, Level, Position

User = get_user_model()


def is_fiiniix_worker_user(user):
    return bool(
        user
        and user.is_authenticated
        and user.is_active
        and (
            user.is_superuser
            or getattr(user, 'is_fiiniix_employee', False)
            or (getattr(user, 'is_staff', False) and user.email.lower().endswith('@fiiniix.com'))
        )
    )


def get_company_profile_for_user(user):
    return getattr(user, 'company_profile', None)


def ensure_main_user_for_company_user(company_user):
    if company_user.main_user:
        main_user = company_user.main_user
    else:
        main_user = (
            User.objects.filter(phone_number=company_user.phone_number).first()
            or User.objects.filter(email__iexact=company_user.email).first()
        )
        if not main_user:
            main_user = User(
                username=company_user.username,
                email=company_user.email,
                first_name=company_user.first_name,
                last_name=company_user.last_name,
                middle_name=company_user.middle_name,
                company=company_user.company,
                phone_number=company_user.phone_number,
                staff_id_number=company_user.staff_id_number,
                country=company_user.country or 'NG',
                is_active=company_user.is_active,
                is_staff=company_user.is_staff,
                is_fiiniix_employee=False,
            )
        company_user.main_user = main_user

    main_user.username = company_user.username
    main_user.email = company_user.email
    main_user.first_name = company_user.first_name
    main_user.last_name = company_user.last_name
    main_user.middle_name = company_user.middle_name
    main_user.company = company_user.company
    main_user.phone_number = company_user.phone_number
    main_user.staff_id_number = company_user.staff_id_number
    main_user.country = company_user.country or main_user.country or 'NG'
    main_user.is_active = company_user.is_active
    main_user.is_staff = company_user.is_staff
    main_user.is_fiiniix_employee = False
    main_user.staff_position = company_user.staff_position
    main_user.staff_level = company_user.staff_level
    main_user.regional_office = company_user.regional_office
    main_user.area_office = company_user.area_office
    main_user.service_centre = company_user.service_centre
    if company_user.password:
        main_user.password = company_user.password
    main_user.save()

    if company_user.main_user_id != main_user.id:
        company_user.main_user = main_user
        company_user.save(update_fields=['main_user'])
    return main_user

# ================================
# CUSTOM ADMIN AUTHENTICATION
# ================================

class AdminIdentifierAuthenticationForm(AdminAuthenticationForm):
    """Custom admin authentication form allowing login with email, phone, or username"""
    username = forms.CharField(
        label='Email, phone number or username',
        widget=forms.TextInput(attrs={'autofocus': True})
    )


class SuperuserOnlyAdminSite(admin.AdminSite):
    """Custom admin site accessible only to superusers"""
    site_header = 'Fiiniix Superuser Admin'
    site_title = 'Fiiniix Superuser Admin Portal'
    index_title = 'Welcome to Fiiniix Superuser Admin'
    login_form = AdminIdentifierAuthenticationForm

    def has_permission(self, request):
        user = request.user
        return user.is_active and is_fiiniix_worker_user(user)


# Create admin site instance
admin_site = SuperuserOnlyAdminSite(name='fiiniixadmin')


#@admin.register(User) # Registered with custom admin_site below
# ================================
# USER ADMIN (For main User model)
# ================================

class UserAdmin(BaseUserAdmin):
    """Admin configuration for User model (Fiiniix staff and external users)"""
    
    form = UserFormUpdate
    add_form = UserForm
    list_display = ['email', 'phone_number', 'first_name', 'last_name', 'is_active', 'is_staff', 'is_fiiniix_employee', 'user_type_display']
    list_filter = ['is_active', 'is_staff', 'is_fiiniix_employee', 'company']
    search_fields = ['email', 'phone_number', 'first_name', 'last_name', 'username']
    readonly_fields = ['created_at', 'updated_at', 'last_login']
    
    fieldsets = (
        (None, {'fields': ('username', 'email', 'phone_number', 'password')}),
        (_('Personal info'), {'fields': ('first_name', 'last_name', 'middle_name', 'country', 'postcode', 'profile_pic')}),
        (_('Identification'), {'fields': ('staff_id_number',)}),
        (_('User Type'), {'fields': ('is_fiiniix_employee', 'company')}),
        (_('Fiiniix Staff Details'), {'fields': ('department', 'position'), 'classes': ('collapse',)}),
        (_('External User Details'), {'fields': ('staff_position', 'staff_level', 'regional_office', 'area_office', 'service_centre'), 'classes': ('collapse',)}),
        (_('Permissions'), {'fields': ('is_active', 'is_staff', 'is_superuser', 'groups', 'user_permissions')}),
        (_('Important dates'), {'fields': ('last_login', 'created_at', 'updated_at')}),
    )
    
    add_fieldsets = (
        (None, {
            'classes': ('wide',),
            'fields': ('company', 'username', 'password', 'email', 'first_name', 'last_name', 
                      'phone_number', 'staff_id_number', 'staff_position', 'staff_level', 
                      'area_office', 'regional_office', 'is_active', 'is_fiiniix_employee',
                      'department', 'position'),
        }),
    )
    
    ordering = ('email',)
    
    def get_queryset(self, request):
        qs = super().get_queryset(request)
        if is_fiiniix_worker_user(request.user):
            return qs
        company_profile = get_company_profile_for_user(request.user)
        if company_profile:
            return qs.filter(company=company_profile.company)
        return qs.none()

    def has_module_permission(self, request):
        return request.user.is_authenticated and (is_fiiniix_worker_user(request.user) or bool(get_company_profile_for_user(request.user)))

    def has_view_permission(self, request, obj=None):
        if is_fiiniix_worker_user(request.user):
            return True
        company_profile = get_company_profile_for_user(request.user)
        if obj is None:
            return bool(company_profile)
        return bool(company_profile and obj.company == company_profile.company)

    def has_add_permission(self, request):
        return is_fiiniix_worker_user(request.user)

    def has_change_permission(self, request, obj=None):
        if is_fiiniix_worker_user(request.user):
            return True
        company_profile = get_company_profile_for_user(request.user)
        if obj is None:
            return bool(company_profile)
        return bool(company_profile and obj.company == company_profile.company)

    def has_delete_permission(self, request, obj=None):
        return request.user.is_superuser    
    def user_type_display(self, obj):
        """Display user type"""
        return obj.user_type.replace('_', ' ').title()
    user_type_display.short_description = 'User Type'
    
    def save_model(self, request, obj, form, change):
        """Handle password hashing when saving"""
        if 'password' in form.changed_data:
            # Only hash password if it was changed in the form
            obj.set_password(form.cleaned_data['password'])
        super().save_model(request, obj, form, change)
    def delete_model(self, request, obj):
        """Deleting a main user also removes the linked company profile."""
        company_profile = getattr(obj, 'company_profile', None)
        if company_profile:
            company_profile.delete()
        obj.delete()

    def delete_queryset(self, request, queryset):
        """Bulk delete users and their linked company profiles together."""
        for user in queryset:
            self.delete_model(request, user)

# ================================
# COMPANY USER ADMIN
# ================================

#@admin.register(CompanyUser) # Registered with custom admin_site below
class CompanyUserAdmin(admin.ModelAdmin):
    """Admin configuration for CompanyUser model (company staff and admins)"""
    
    list_display = ['email', 'phone_number', 'first_name', 'last_name', 'company', 'is_admin', 'admin_level', 'staff_position', 'is_active']
    list_filter = ['company', 'is_admin', 'admin_level', 'is_active', 'staff_position']
    search_fields = ['email', 'phone_number', 'first_name', 'last_name', 'username']
    readonly_fields = ['created_at', 'updated_at', 'last_login']
    
    fieldsets = (
        (None, {'fields': ('username', 'email', 'phone_number', 'password')}),
        (_('Personal info'), {'fields': ('first_name', 'last_name', 'middle_name', 'country', 'postcode', 'profile_pic')}),
        (_('Identification'), {'fields': ('staff_id_number',)}),
        (_('Company Information'), {'fields': ('company', 'is_admin', 'admin_level')}),
        (_('Staff Information'), {'fields': ('staff_position', 'staff_level', 'regional_office', 'area_office', 'service_centre')}),
        (_('Permissions'), {'fields': ('is_active', 'is_staff', 'is_superuser', 'groups', 'user_permissions')}),
        (_('Important dates'), {'fields': ('last_login', 'created_at', 'updated_at')}),
    )
    
    add_fieldsets = (
        (None, {
            'classes': ('wide',),
            'fields': ('company', 'username', 'password', 'email', 'first_name', 'last_name', 
                      'phone_number', 'staff_id_number', 'is_admin', 'admin_level',
                      'staff_position', 'staff_level', 'area_office', 'regional_office', 
                      'service_centre', 'is_active'),
        }),
    )
    
    ordering = ('company', 'email')
    
    def get_queryset(self, request):
        qs = super().get_queryset(request)
        if is_fiiniix_worker_user(request.user):
            return qs
        company_profile = get_company_profile_for_user(request.user)
        if company_profile:
            return qs.filter(company=company_profile.company)
        return qs.none()
    
    def has_module_permission(self, request):
        return request.user.is_authenticated and (is_fiiniix_worker_user(request.user) or bool(get_company_profile_for_user(request.user)))

    def has_view_permission(self, request, obj=None):
        if is_fiiniix_worker_user(request.user):
            return True
        company_profile = get_company_profile_for_user(request.user)
        if obj is None:
            return bool(company_profile)
        return bool(company_profile and obj.company == company_profile.company)

    def has_add_permission(self, request):
        if is_fiiniix_worker_user(request.user):
            return True
        company_profile = get_company_profile_for_user(request.user)
        return bool(company_profile and company_profile.is_admin)
    
    def has_change_permission(self, request, obj=None):
        if is_fiiniix_worker_user(request.user):
            return True
        company_profile = get_company_profile_for_user(request.user)
        if obj is None:
            return bool(company_profile)
        return bool(company_profile and obj.company == company_profile.company)    
    def has_delete_permission(self, request, obj=None):
        """Only superusers can delete company users from Fiiniix admin."""
        return request.user.is_superuser

    def save_model(self, request, obj, form, change):
        """Handle password hashing when saving"""
        if 'password' in form.changed_data:
            obj.set_password(form.cleaned_data['password'])
        super().save_model(request, obj, form, change)
        
        # Also create/update corresponding main User
        ensure_main_user_for_company_user(obj)
    def delete_model(self, request, obj):
        """Deleting a company user also removes the linked main login user."""
        main_user = obj.main_user
        obj.delete()
        if main_user:
            main_user.delete()

    def delete_queryset(self, request, queryset):
        """Bulk delete company users and their linked main login users together."""
        for company_user in queryset:
            self.delete_model(request, company_user)

# ================================
# INLINE ADMINS
# ================================

class CompanyUserInline(admin.TabularInline):
    """Inline for CompanyUser in Company admin"""
    model = CompanyUser
    fields = ['username', 'email', 'first_name', 'last_name', 'is_admin', 'is_active']
    readonly_fields = ['created_at']
    extra = 0
    show_change_link = True
    
    def has_add_permission(self, request, obj=None):
        return request.user.is_superuser
    
    def has_delete_permission(self, request, obj=None):
        return request.user.is_superuser


class MainUserInline(admin.StackedInline):
    """Inline for main User in CompanyUser admin"""
    model = User
    fields = ['username', 'email', 'first_name', 'last_name', 'is_active']
    readonly_fields = ['created_at', 'updated_at']
    can_delete = False
    extra = 0
    verbose_name = "Main User Account"
    verbose_name_plural = "Main User Account"
    
    def has_add_permission(self, request, obj=None):
        return False  # Users are created automatically


# ================================
# NOTIFICATION ADMIN
# ================================

@admin.register(Notification)
class NotificationAdmin(admin.ModelAdmin):
    list_display = ['message', 'company', 'station_codes', 'area_office', 'is_read', 'timestamp']
    list_filter = ['is_read', 'timestamp', 'area_office', 'company']
    search_fields = ['message', 'station_codes', 'area_office']
    readonly_fields = ['timestamp']
    date_hierarchy = 'timestamp'
    
    fieldsets = (
        (None, {'fields': ('message', 'company', 'station_codes', 'area_office')}),
        ('Status', {'fields': ('is_read',)}),
        ('Timing', {'fields': ('timestamp',)}),
    )
    
    actions = ['mark_as_read', 'mark_as_unread']
    
    def mark_as_read(self, request, queryset):
        queryset.update(is_read=True)
        self.message_user(request, f"{queryset.count()} notifications marked as read.")
    mark_as_read.short_description = "Mark selected notifications as read"
    
    def mark_as_unread(self, request, queryset):
        queryset.update(is_read=False)
        self.message_user(request, f"{queryset.count()} notifications marked as unread.")
    mark_as_unread.short_description = "Mark selected notifications as unread"



# ================================
# STATE AND LGA ADMIN
# ================================

@admin.register(State)
class StateAdmin(admin.ModelAdmin):
    list_display = ['stateName', 'slug', 'company']
    list_filter = ['company']
    search_fields = ['stateName']
    prepopulated_fields = {'slug': ('stateName',)}
    
    fieldsets = (
        (None, {'fields': ('stateName', 'slug', 'company')}),
    )


@admin.register(LGA)
class LGAAdmin(admin.ModelAdmin):
    list_display = ['localGovName', 'state', 'slug', 'company']
    list_filter = ['state', 'company']
    search_fields = ['localGovName', 'state__stateName']
    
    fieldsets = (
        (None, {'fields': ('localGovName', 'state', 'slug', 'company')}),
    )


# ================================
# ================================
# COMPANY HIERARCHY ADMIN
# ================================

class CompanyOwnedAdminMixin:
    def company_profile(self, request):
        return get_company_profile_for_user(request.user)

    def company_admin_can_manage(self, request):
        profile = self.company_profile(request)
        return bool(profile and profile.is_admin)

    def has_module_permission(self, request):
        return request.user.is_authenticated and (
            is_fiiniix_worker_user(request.user) or self.company_admin_can_manage(request)
        )

    def has_view_permission(self, request, obj=None):
        if is_fiiniix_worker_user(request.user):
            return True
        return self.company_admin_can_manage(request)

    def has_add_permission(self, request):
        return is_fiiniix_worker_user(request.user) or self.company_admin_can_manage(request)

    def has_change_permission(self, request, obj=None):
        if is_fiiniix_worker_user(request.user):
            return True
        return self.company_admin_can_manage(request)

    def has_delete_permission(self, request, obj=None):
        return request.user.is_superuser


class CompanyScopedAdmin(CompanyOwnedAdminMixin, admin.ModelAdmin):
    list_display = ('name', 'slug', 'email', 'phone', 'is_active')
    list_filter = ('is_active',)
    search_fields = ('name', 'slug', 'email')
    prepopulated_fields = {'slug': ('name',)}

    def get_queryset(self, request):
        qs = super().get_queryset(request)
        if is_fiiniix_worker_user(request.user):
            return qs
        profile = self.company_profile(request)
        if profile:
            return qs.filter(pk=profile.company_id)
        return qs.none()

    def has_add_permission(self, request):
        return is_fiiniix_worker_user(request.user)

    def has_change_permission(self, request, obj=None):
        if is_fiiniix_worker_user(request.user):
            return True
        profile = self.company_profile(request)
        if obj is None:
            return self.company_admin_can_manage(request)
        return bool(profile and profile.is_admin and obj.pk == profile.company_id)

    def has_delete_permission(self, request, obj=None):
        return request.user.is_superuser

class RegionScopedAdmin(CompanyOwnedAdminMixin, admin.ModelAdmin):
    list_display = ('name', 'company')
    list_filter = ('company',)
    search_fields = ('name', 'company__name')
    prepopulated_fields = {'slug': ('name',)}

    def get_fields(self, request, obj=None):
        if is_fiiniix_worker_user(request.user):
            return ('name', 'slug', 'company')
        return ('name', 'slug')

    def get_queryset(self, request):
        qs = super().get_queryset(request)
        if is_fiiniix_worker_user(request.user):
            return qs
        profile = self.company_profile(request)
        if profile:
            return qs.filter(company=profile.company)
        return qs.none()

    def formfield_for_foreignkey(self, db_field, request, **kwargs):
        if db_field.name == 'company' and not is_fiiniix_worker_user(request.user):
            profile = self.company_profile(request)
            kwargs['queryset'] = Company.objects.filter(pk=profile.company_id) if profile else Company.objects.none()
        return super().formfield_for_foreignkey(db_field, request, **kwargs)

    def save_model(self, request, obj, form, change):
        if not is_fiiniix_worker_user(request.user):
            profile = self.company_profile(request)
            if profile:
                obj.company = profile.company
        super().save_model(request, obj, form, change)


class AreaOfficeScopedAdmin(CompanyOwnedAdminMixin, admin.ModelAdmin):
    list_display = ('name', 'region', 'company_name')
    list_filter = ('region__company', 'region')
    search_fields = ('name', 'region__name', 'region__company__name')
    prepopulated_fields = {'slug': ('name',)}

    def company_name(self, obj):
        return obj.region.company
    company_name.short_description = 'Company'

    def get_queryset(self, request):
        qs = super().get_queryset(request)
        if is_fiiniix_worker_user(request.user):
            return qs
        profile = self.company_profile(request)
        if profile:
            return qs.filter(region__company=profile.company)
        return qs.none()

    def formfield_for_foreignkey(self, db_field, request, **kwargs):
        if db_field.name == 'region' and not is_fiiniix_worker_user(request.user):
            profile = self.company_profile(request)
            kwargs['queryset'] = Region.objects.filter(company=profile.company) if profile else Region.objects.none()
        return super().formfield_for_foreignkey(db_field, request, **kwargs)


class ServiceCentreScopedAdmin(CompanyOwnedAdminMixin, admin.ModelAdmin):
    list_display = ('name', 'areaOffice', 'company_name')
    list_filter = ('areaOffice__region__company', 'areaOffice')
    search_fields = ('name', 'areaOffice__name', 'areaOffice__region__company__name')
    prepopulated_fields = {'slug': ('name',)}

    def company_name(self, obj):
        return obj.areaOffice.region.company
    company_name.short_description = 'Company'

    def get_queryset(self, request):
        qs = super().get_queryset(request)
        if is_fiiniix_worker_user(request.user):
            return qs
        profile = self.company_profile(request)
        if profile:
            return qs.filter(areaOffice__region__company=profile.company)
        return qs.none()

    def formfield_for_foreignkey(self, db_field, request, **kwargs):
        if db_field.name == 'areaOffice' and not is_fiiniix_worker_user(request.user):
            profile = self.company_profile(request)
            kwargs['queryset'] = AreaOffice.objects.filter(region__company=profile.company) if profile else AreaOffice.objects.none()
        return super().formfield_for_foreignkey(db_field, request, **kwargs)

class CompanyLookupScopedAdmin(CompanyOwnedAdminMixin, admin.ModelAdmin):
    list_display = ('name', 'company')
    list_filter = ('company',)
    search_fields = ('name', 'company__name')
    prepopulated_fields = {'slug': ('name',)}

    def get_fields(self, request, obj=None):
        if is_fiiniix_worker_user(request.user):
            return ('name', 'slug', 'company')
        return ('name', 'slug')

    def get_queryset(self, request):
        qs = super().get_queryset(request)
        if is_fiiniix_worker_user(request.user):
            return qs
        profile = self.company_profile(request)
        if profile:
            return qs.filter(company=profile.company)
        return qs.none()

    def formfield_for_foreignkey(self, db_field, request, **kwargs):
        if db_field.name == 'company' and not is_fiiniix_worker_user(request.user):
            profile = self.company_profile(request)
            kwargs['queryset'] = Company.objects.filter(pk=profile.company_id) if profile else Company.objects.none()
        return super().formfield_for_foreignkey(db_field, request, **kwargs)

    def save_model(self, request, obj, form, change):
        if not is_fiiniix_worker_user(request.user):
            profile = self.company_profile(request)
            if profile:
                obj.company = profile.company
        super().save_model(request, obj, form, change)


class LevelScopedAdmin(CompanyLookupScopedAdmin):
    pass


class PositionScopedAdmin(CompanyLookupScopedAdmin):
    pass

class StateScopedAdmin(CompanyOwnedAdminMixin, StateAdmin):
    def get_fields(self, request, obj=None):
        if is_fiiniix_worker_user(request.user):
            return ('stateName', 'slug', 'company')
        return ('stateName', 'slug')

    def get_queryset(self, request):
        qs = super().get_queryset(request)
        if is_fiiniix_worker_user(request.user):
            return qs
        profile = self.company_profile(request)
        if profile:
            return qs.filter(company=profile.company)
        return qs.none()

    def formfield_for_foreignkey(self, db_field, request, **kwargs):
        if db_field.name == 'company' and not is_fiiniix_worker_user(request.user):
            profile = self.company_profile(request)
            kwargs['queryset'] = Company.objects.filter(pk=profile.company_id) if profile else Company.objects.none()
        return super().formfield_for_foreignkey(db_field, request, **kwargs)

    def save_model(self, request, obj, form, change):
        if not is_fiiniix_worker_user(request.user):
            profile = self.company_profile(request)
            if profile:
                obj.company = profile.company
        super().save_model(request, obj, form, change)

    def has_delete_permission(self, request, obj=None):
        return request.user.is_superuser


class LGAScopedAdmin(CompanyOwnedAdminMixin, LGAAdmin):
    def get_queryset(self, request):
        qs = super().get_queryset(request)
        if is_fiiniix_worker_user(request.user):
            return qs
        profile = self.company_profile(request)
        if profile:
            return qs.filter(company=profile.company)
        return qs.none()

    def formfield_for_foreignkey(self, db_field, request, **kwargs):
        if not is_fiiniix_worker_user(request.user):
            profile = self.company_profile(request)
            if db_field.name == 'state':
                kwargs['queryset'] = State.objects.filter(company=profile.company) if profile else State.objects.none()
            elif db_field.name == 'company':
                kwargs['queryset'] = Company.objects.filter(pk=profile.company_id) if profile else Company.objects.none()
        return super().formfield_for_foreignkey(db_field, request, **kwargs)

    def save_model(self, request, obj, form, change):
        if not is_fiiniix_worker_user(request.user):
            profile = self.company_profile(request)
            if profile:
                obj.company = profile.company
        super().save_model(request, obj, form, change)

    def has_delete_permission(self, request, obj=None):
        return request.user.is_superuser

# REGISTER MODELS WITH CUSTOM ADMIN SITE
# ================================

# ================================
# REGISTER WITH DEFAULT ADMIN SITE (FOR SUPERUSERS)
# ================================

# Register User model with default admin
admin.site.register(User, UserAdmin)

# Register CompanyUser model with default admin
admin.site.register(CompanyUser, CompanyUserAdmin)

# Register Permission with default admin (if needed, otherwise remove)
admin.site.register(Permission)

# Register models with the custom admin site
admin_site.register(User, UserAdmin)
admin_site.register(CompanyUser, CompanyUserAdmin)
admin_site.register(Company, CompanyScopedAdmin) # Company is also registered via decorator in relaySystem/admin.py
admin_site.register(Region, RegionScopedAdmin)
admin_site.register(AreaOffice, AreaOfficeScopedAdmin)
admin_site.register(ServiceCentre, ServiceCentreScopedAdmin)
admin_site.register(Level, LevelScopedAdmin)
admin_site.register(Position, PositionScopedAdmin)
admin_site.register(State, StateScopedAdmin) # State is also registered via decorator
admin_site.register(LGA, LGAScopedAdmin) # LGA is also registered via decorator
admin_site.register(Notification, NotificationAdmin) # Notification is also registered via decorator
admin_site.register(Permission)
# ================================
# OPTIONAL: COMPANY ADMINISTRATION (FOR COMPANY-LEVEL ACCESS)
# ================================

class CompanyUserAdminForCompany(admin.ModelAdmin):
    """Simplified CompanyUser admin for company-level access"""
    
    list_display = ['email', 'first_name', 'last_name', 'staff_position', 'is_admin', 'is_active']
    list_filter = ['is_admin', 'is_active', 'staff_position']
    search_fields = ['email', 'first_name', 'last_name']
    
    def get_queryset(self, request):
        qs = super().get_queryset(request)
        if hasattr(request.user, 'company_profile') and request.user.company_profile:
            return qs.filter(company=request.user.company_profile.company)
        return qs.none()
    
    def has_add_permission(self, request):
        return hasattr(request.user, 'company_profile') and request.user.company_profile and request.user.company_profile.is_admin
    
    def has_change_permission(self, request, obj=None):
        if obj and hasattr(request.user, 'company_profile') and request.user.company_profile:
            if request.user.company_profile.is_admin:
                return obj.company == request.user.company_profile.company
        return False
    
    def has_delete_permission(self, request, obj=None):
        return request.user.is_superuser


# If you want to create a separate admin site for company admins
class CompanyAdminSite(admin.AdminSite):
    """Admin site for company-level administrators"""
    site_header = 'Company Admin Portal'
    site_title = 'Company Admin'
    index_title = 'Welcome to Company Admin Portal'
    
    def has_permission(self, request):
        user = request.user
        return (user.is_active and 
                hasattr(user, 'company_profile') and 
                user.company_profile and 
                user.company_profile.is_admin)


# Create company admin site instance (uncomment to use)
# company_admin_site = CompanyAdminSite(name='companyadmin')
# company_admin_site.register(CompanyUser, CompanyUserAdminForCompany)














