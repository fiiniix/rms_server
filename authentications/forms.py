from django.contrib.auth.forms import ReadOnlyPasswordHashField
from django.core.exceptions import ValidationError
from django import forms
from django.forms import ModelForm, widgets
from django.forms.widgets import NumberInput
from .models import *
from django.contrib.auth.forms import UserCreationForm
from relaySystem.models import *
from django_countries.widgets import CountrySelectWidget


# Regex used to validate the staff ID.  We allow letters, digits and
# hyphens so that IDs such as "ABC-123" or "fiiniix-eng-42" can be
# stored.  The previous version of the project only accepted digits
# (IntegerField), which rejected such IDs.
import re
STAFF_ID_REGEX = re.compile(r'^[A-Za-z0-9\-]{1,50}$')
STAFF_ID_VALIDATOR_MESSAGE = (
    'Staff ID may contain letters, digits and hyphens (max 50 characters).'
)

STAFF_LEVEL_CHOICES = [
    ('', 'Select level'),
    ('Level 1', 'Level 1 - Company wide stations'),
    ('Level 2', 'Level 2 - Same region stations'),
    ('Level 3', 'Level 3 - Same area office stations'),
    ('Level 4', 'Level 4 - Allocated station only'),
    ('Level 5', 'Level 5 - Multiple allocated stations in region'),
]

def _staff_id_widget(required=True, placeholder='staff ID (letters, digits, hyphens allowed)'):
    return forms.CharField(
        required=required,
        max_length=50,
        widget=forms.TextInput(attrs={
            'class': 'form-control',
            'placeholder': placeholder,
        }),
    )



def _resolve_company_from_instance(instance):
    if instance is not None and getattr(instance, 'company_id', None):
        return instance.company
    return None


def _company_staff_scope_choices(company=None):
    positions = Position.objects.all()
    areas = AreaOffice.objects.all()
    regions = Region.objects.all()

    if company is not None:
        positions = positions.filter(company=company)
        regions = regions.filter(company=company)
        areas = areas.filter(region__company=company)

    position_choices = [('', 'Select position')] + [(p.name, p.name) for p in positions]
    level_choices = STAFF_LEVEL_CHOICES
    area_choices = [('', 'Select area office')] + [(a.name, a.name) for a in areas]
    region_choices = [('', 'Select region')] + [(r.name, r.name) for r in regions]
    return position_choices, level_choices, area_choices, region_choices
# ================================
# USER FORMS (For main User model)
# ================================

class UserForm(forms.ModelForm):
    """Form for User registration (Fiiniix staff or external users)"""
    username = forms.CharField(required=True, widget=forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'username', 'type': 'text'}))
    first_name = forms.CharField(required=True, widget=forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'first name', 'type': 'text'}))
    last_name = forms.CharField(required=True, widget=forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'last name', 'type': 'text'}))
    email = forms.EmailField(required=True, widget=forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'email'}))
    password = forms.CharField(required=True, widget=forms.PasswordInput(attrs={'class': 'form-control', 'placeholder': 'password', 'type': 'password'}))
    phone_number = forms.CharField(required=False, widget=forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'phone'}))
    staff_id_number = _staff_id_widget(required=False,
                                       placeholder='staff ID number (letters, digits, hyphens allowed)')

    def clean_staff_id_number(self):
        value = self.cleaned_data.get('staff_id_number')
        if value in (None, ''):
            return value
        if not STAFF_ID_REGEX.match(value):
            raise ValidationError(STAFF_ID_VALIDATOR_MESSAGE)
        return value

    def __init__(self, *args, company=None, **kwargs):
        super(UserForm, self).__init__(*args, **kwargs)
        company_choices = []
        
        if company is None:
            # Use company ID as key, not name
            company_choices = [('', 'Select company')] + [(c.id, c.name) for c in Company.objects.all()]
        else:
            # Use company ID for hidden field
            company_choices = [(company.id, company.name)]
            self.fields['company'].required = False
            self.fields['company'].widget = forms.HiddenInput()
            self.initial['company'] = company.id

        position_choices, level_choices, area_choices, region_choices = _company_staff_scope_choices(company)

        # Set up company field
        if company:
            self.fields['company'].widget = forms.HiddenInput()
        else:
            self.fields['company'].widget = forms.Select(choices=company_choices, attrs={'class': 'form-control', 'placeholder': 'company'})
        
        self.fields['company'].choices = company_choices
        
        # Set up other fields
        self.fields['staff_position'].widget = forms.Select(choices=position_choices, attrs={'class': 'form-control', 'placeholder': 'position'})
        self.fields['staff_position'].required = False
        
        self.fields['staff_level'].widget = forms.Select(choices=level_choices, attrs={'class': 'form-control', 'placeholder': 'level'})
        self.fields['staff_level'].required = False
        
        self.fields['area_office'].widget = forms.Select(choices=area_choices, attrs={'class': 'form-control', 'placeholder': 'area office'})
        self.fields['area_office'].required = False
        
        self.fields['regional_office'].widget = forms.Select(choices=region_choices, attrs={'class': 'form-control', 'placeholder': 'region'})
        self.fields['regional_office'].required = False

    class Meta():
        model = CompanyUser
        # Note: CompanyUser has no date_of_birth or service_centre fields.
        fields = ['username', 'first_name', 'last_name', 'middle_name', 'profile_pic',
                 'phone_number', 'country', 'staff_position', 'staff_level',
                 'area_office', 'regional_office', 'staff_id_number', 'company',
                 'is_admin', 'admin_level']
        widgets = {"country": CountrySelectWidget()}




class UserFormUpdate(forms.ModelForm):
    """Form for updating User profile"""
    username = forms.CharField(required=True, widget=forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'username', 'type': 'text'}))
    first_name = forms.CharField(required=True, widget=forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'first name', 'type': 'text'}))
    last_name = forms.CharField(required=True, widget=forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'last name', 'type': 'text'}))
    middle_name = forms.CharField(required=False, widget=forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'middle name', 'type': 'text'}))
    country = CountryField(blank_label="(select country)")
    staff_id_number = _staff_id_widget(required=False,
                                       placeholder='staff ID (letters, digits, hyphens allowed)')
    phone_number = forms.CharField(required=True, widget=forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'phone'}))
    date_of_birth = forms.DateField(required=False, widget=NumberInput(attrs={'type': 'date', 'class': 'form-control'}))
    profile_pic = forms.ImageField(required=False,
        widget=forms.FileInput(
            attrs={"id": "imgInp",
                   'style': "max-height: 100px; max-width: 100px;",
                   "accept": "image/*",
                   "type": "file"}))

    password = ReadOnlyPasswordHashField()

    def clean_staff_id_number(self):
        value = self.cleaned_data.get('staff_id_number')
        if value in (None, ''):
            return value
        if not STAFF_ID_REGEX.match(value):
            raise ValidationError(STAFF_ID_VALIDATOR_MESSAGE)
        return value

    def __init__(self, *args, **kwargs):
        super(UserFormUpdate, self).__init__(*args, **kwargs)
        company = _resolve_company_from_instance(self.instance)

        company_choices = [('', 'Select company')] + [(c.id, c.name) for c in Company.objects.all()]
        position_choices, level_choices, area_choices, region_choices = _company_staff_scope_choices(company)

        department_choices = [('', 'Select department')] + [('Engineering', 'Engineering'), ('Sales', 'Sales'),
                                                           ('Marketing', 'Marketing'), ('HR', 'HR'),
                                                           ('IT', 'IT'), ('Operations', 'Operations')]

        self.fields['company'].widget = forms.Select(choices=company_choices, attrs={'class': 'form-control', 'placeholder': 'company'})
        self.fields['staff_position'].widget = forms.Select(choices=position_choices, attrs={'class': 'form-control', 'placeholder': 'position'})
        self.fields['staff_level'].widget = forms.Select(choices=level_choices, attrs={'class': 'form-control', 'placeholder': 'level'})
        self.fields['area_office'].widget = forms.Select(choices=area_choices, attrs={'class': 'form-control', 'placeholder': 'area office'})
        self.fields['regional_office'].widget = forms.Select(choices=region_choices, attrs={'class': 'form-control', 'placeholder': 'region'})
        self.fields['department'].widget = forms.Select(choices=department_choices, attrs={'class': 'form-control', 'placeholder': 'department'})
        self.fields['position'].widget = forms.Select(choices=position_choices, attrs={'class': 'form-control', 'placeholder': 'position'})

    class Meta():
        model = User
        fields = ['username', 'first_name', 'last_name', 'middle_name', 'profile_pic',
                 'date_of_birth', 'phone_number', 'country', 'staff_position', 'staff_level',
                 'area_office', 'regional_office', 'staff_id_number', 'company',
                 'department', 'position']
        widgets = {"country": CountrySelectWidget()}


# ================================
# COMPANY USER FORMS
# ================================

class CompanyUserForm(forms.ModelForm):
    """Form for CompanyUser registration (staff and admins under a company)"""
    username = forms.CharField(required=True, widget=forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'username', 'type': 'text'}))
    first_name = forms.CharField(required=True, widget=forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'first name', 'type': 'text'}))
    last_name = forms.CharField(required=True, widget=forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'last name', 'type': 'text'}))
    email = forms.EmailField(required=True, widget=forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'email'}))
    password = forms.CharField(required=True, widget=forms.PasswordInput(attrs={'class': 'form-control', 'placeholder': 'password', 'type': 'password'}))
    phone_number = forms.CharField(required=False, widget=forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'phone'}))
    staff_id_number = _staff_id_widget(required=False,
                                       placeholder='staff id (letters, digits, hyphens allowed)')
    is_admin = forms.BooleanField(required=False, initial=False,
                                  widget=forms.CheckboxInput(attrs={'class': 'form-check-input'}))

    def clean_staff_id_number(self):
        value = self.cleaned_data.get('staff_id_number')
        if value in (None, ''):
            return value
        if not STAFF_ID_REGEX.match(value):
            raise ValidationError(STAFF_ID_VALIDATOR_MESSAGE)
        return value

    def __init__(self, *args, company=None, **kwargs):
        super(CompanyUserForm, self).__init__(*args, **kwargs)
        company_choices = []

        if company is None:
            company_choices = [('', 'Select company')] + [(c.id, c.name) for c in Company.objects.all()]
        else:
            company_choices = [(company.id, company.name)]
            self.fields['company'].required = False
            self.fields['company'].widget = forms.HiddenInput()
            self.initial['company'] = company.id

        admin_level_choices = [('', 'Select admin level')] + [(1, 'Team Head (Level 1)'), (2, 'Level 2'), (3, 'Level 3'), (4, 'Level 4')]
        position_choices, level_choices, area_choices, region_choices = _company_staff_scope_choices(company)

        if company:
            self.fields['company'].widget = forms.HiddenInput()
        else:
            self.fields['company'].widget = forms.Select(choices=company_choices, attrs={'class': 'form-control', 'placeholder': 'company'})

        self.fields['company'].choices = company_choices
        self.fields['admin_level'].widget = forms.Select(choices=admin_level_choices, attrs={'class': 'form-control', 'placeholder': 'admin level'})
        self.fields['admin_level'].required = False
        self.fields['staff_position'].widget = forms.Select(choices=position_choices, attrs={'class': 'form-control', 'placeholder': 'position'})
        self.fields['staff_position'].required = False
        self.fields['staff_level'].widget = forms.Select(choices=level_choices, attrs={'class': 'form-control', 'placeholder': 'level'})
        self.fields['staff_level'].required = False
        self.fields['area_office'].widget = forms.Select(choices=area_choices, attrs={'class': 'form-control', 'placeholder': 'area office'})
        self.fields['area_office'].required = False
        self.fields['regional_office'].widget = forms.Select(choices=region_choices, attrs={'class': 'form-control', 'placeholder': 'region'})
        self.fields['regional_office'].required = False

    class Meta():
        model = CompanyUser
        # Note: CompanyUser has no date_of_birth or service_centre fields.
        fields = ('company', 'username', 'password', 'email', 'first_name', 'last_name',
                 'phone_number', 'staff_id_number', 'is_admin', 'admin_level',
                 'staff_position', 'staff_level', 'area_office', 'regional_office')

    def clean_password(self):
        password = self.cleaned_data.get('password')
        if len(password) < 8:
            raise ValidationError('Password must be at least 8 characters long')
        return password


class CompanyUserUpdateForm(forms.ModelForm):
    """Form for updating CompanyUser profile"""
    username = forms.CharField(required=True, widget=forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'username', 'type': 'text'}))
    first_name = forms.CharField(required=True, widget=forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'first name', 'type': 'text'}))
    last_name = forms.CharField(required=True, widget=forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'last name', 'type': 'text'}))
    middle_name = forms.CharField(required=False, widget=forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'middle name', 'type': 'text'}))
    country = CountryField(blank_label="(select country)")
    staff_id_number = _staff_id_widget(required=False,
                                       placeholder='staff ID (letters, digits, hyphens allowed)')
    phone_number = forms.CharField(required=True, widget=forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'phone'}))
    date_of_birth = forms.DateField(required=False, widget=NumberInput(attrs={'type': 'date', 'class': 'form-control'}))
    profile_pic = forms.ImageField(required=False,
        widget=forms.FileInput(
            attrs={"id": "imgInp",
                   'style': "max-height: 100px; max-width: 100px;",
                   "accept": "image/*",
                   "type": "file"}))

    password = ReadOnlyPasswordHashField()

    def clean_staff_id_number(self):
        value = self.cleaned_data.get('staff_id_number')
        if value in (None, ''):
            return value
        if not STAFF_ID_REGEX.match(value):
            raise ValidationError(STAFF_ID_VALIDATOR_MESSAGE)
        return value

    def __init__(self, *args, **kwargs):
        super(CompanyUserUpdateForm, self).__init__(*args, **kwargs)
        company = _resolve_company_from_instance(self.instance)

        company_choices = [('', 'Select company')] + [(c.id, c.name) for c in Company.objects.all()]
        admin_level_choices = [('', 'Select admin level')] + [(1, 'Team Head (Level 1)'), (2, 'Level 2'), (3, 'Level 3'), (4, 'Level 4')]
        position_choices, level_choices, area_choices, region_choices = _company_staff_scope_choices(company)

        self.fields['company'].widget = forms.Select(choices=company_choices, attrs={'class': 'form-control', 'placeholder': 'company'})
        self.fields['admin_level'].widget = forms.Select(choices=admin_level_choices, attrs={'class': 'form-control', 'placeholder': 'admin level'})
        self.fields['staff_position'].widget = forms.Select(choices=position_choices, attrs={'class': 'form-control', 'placeholder': 'position'})
        self.fields['staff_level'].widget = forms.Select(choices=level_choices, attrs={'class': 'form-control', 'placeholder': 'level'})
        self.fields['area_office'].widget = forms.Select(choices=area_choices, attrs={'class': 'form-control', 'placeholder': 'area office'})
        self.fields['regional_office'].widget = forms.Select(choices=region_choices, attrs={'class': 'form-control', 'placeholder': 'region'})

    class Meta():
        model = CompanyUser
        fields = ['username', 'first_name', 'last_name', 'middle_name', 'profile_pic',
                 'date_of_birth', 'phone_number', 'country', 'staff_position', 'staff_level',
                 'area_office', 'regional_office', 'staff_id_number', 'company',
                 'is_admin', 'admin_level']
        widgets = {"country": CountrySelectWidget()}


class CompanyUserCreationForm(forms.ModelForm):
    """Form for CompanyAdmin to create new company staff members"""
    username = forms.CharField(required=True, widget=forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'username', 'type': 'text'}))
    first_name = forms.CharField(required=True, widget=forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'first name', 'type': 'text'}))
    last_name = forms.CharField(required=True, widget=forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'last name', 'type': 'text'}))
    email = forms.EmailField(required=True, widget=forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'email'}))
    password = forms.CharField(required=True, widget=forms.PasswordInput(attrs={'class': 'form-control', 'placeholder': 'password', 'type': 'password'}))
    confirm_password = forms.CharField(required=True, widget=forms.PasswordInput(attrs={'class': 'form-control', 'placeholder': 'confirm password', 'type': 'password'}))
    phone_number = forms.CharField(required=True, widget=forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'phone number'}))
    staff_id_number = _staff_id_widget(required=True,
                                       placeholder='staff ID number (letters, digits, hyphens allowed)')
    is_admin = forms.BooleanField(required=False, initial=False,
                                  widget=forms.CheckboxInput(attrs={'class': 'form-check-input'}))

    def clean_staff_id_number(self):
        value = self.cleaned_data.get('staff_id_number')
        if value in (None, ''):
            return value
        if not STAFF_ID_REGEX.match(value):
            raise ValidationError(STAFF_ID_VALIDATOR_MESSAGE)
        return value

    def __init__(self, *args, company=None, **kwargs):
        super(CompanyUserCreationForm, self).__init__(*args, **kwargs)

        admin_level_choices = [('', 'Select admin level')] + [(1, 'Team Head (Level 1)'), (2, 'Level 2'), (3, 'Level 3'), (4, 'Level 4')]
        position_choices, level_choices, area_choices, region_choices = _company_staff_scope_choices(company)
        service_centres = ServiceCentre.objects.all()
        if company is not None:
            service_centres = service_centres.filter(areaOffice__region__company=company)
        service_centre_choices = [('', 'Select service centre')] + [(s.name, s.name) for s in service_centres]

        self.fields['admin_level'].widget = forms.Select(choices=admin_level_choices, attrs={'class': 'form-control', 'placeholder': 'admin level'})
        self.fields['admin_level'].required = False

        self.fields['staff_position'].widget = forms.Select(choices=position_choices, attrs={'class': 'form-control', 'placeholder': 'position'})
        self.fields['staff_position'].required = False

        self.fields['staff_level'].widget = forms.Select(choices=level_choices, attrs={'class': 'form-control', 'placeholder': 'level'})
        self.fields['staff_level'].required = False

        self.fields['area_office'].widget = forms.Select(choices=area_choices, attrs={'class': 'form-control', 'placeholder': 'area office'})
        self.fields['area_office'].required = False

        self.fields['regional_office'].widget = forms.Select(choices=region_choices, attrs={'class': 'form-control', 'placeholder': 'region'})
        self.fields['regional_office'].required = False

        self.fields['service_centre'].widget = forms.Select(choices=service_centre_choices, attrs={'class': 'form-control', 'placeholder': 'service centre'})
        self.fields['service_centre'].required = False

    class Meta():
        model = CompanyUser
        fields = ('username', 'email', 'first_name', 'last_name', 'phone_number',
                 'staff_id_number', 'is_admin', 'admin_level', 'staff_position',
                 'staff_level', 'area_office', 'regional_office', 'service_centre')

    def clean(self):
        cleaned_data = super().clean()
        password = cleaned_data.get('password')
        confirm_password = cleaned_data.get('confirm_password')
        is_admin = cleaned_data.get('is_admin')
        admin_level = cleaned_data.get('admin_level')

        if password and confirm_password and password != confirm_password:
            raise ValidationError('Passwords do not match')

        if is_admin and not admin_level:
            self.add_error('admin_level', 'Select an admin level for admin staff.')

        if not is_admin:
            cleaned_data['admin_level'] = None

        return cleaned_data

    def clean_password(self):
        password = self.cleaned_data.get('password')
        if len(password) < 8:
            raise ValidationError('Password must be at least 8 characters long')
        return password


# ================================
# AUTHENTICATION FORMS
# ================================

class UserLoginForm(forms.Form):
    """Form for user login"""
    identifier = forms.CharField(
        max_length=50,
        widget=forms.TextInput(attrs={
            'class': 'form-control',
            'placeholder': 'Email, phone number, or username'
        })
    )
    password = forms.CharField(
        widget=forms.PasswordInput(attrs={
            'class': 'form-control',
            'placeholder': 'password',
            'type': 'password'
        })
    )


class CustomUserChangeForm(forms.ModelForm):
    """A form for updating users. Includes the fields on the user, but replaces the
    password field with the admin's disabled password hash display field."""
    password = ReadOnlyPasswordHashField()

    class Meta:
        model = User
        fields = ('email', 'password', 'is_superuser', 'is_staff', 'is_active')


class CustomCompanyUserChangeForm(forms.ModelForm):
    """A form for updating company users"""
    password = ReadOnlyPasswordHashField()

    class Meta:
        model = CompanyUser
        fields = ('email', 'password', 'is_superuser', 'is_staff', 'is_active',
                  'is_admin', 'admin_level')


# ================================
# PASSWORD RESET FORMS (Optional)
# ================================

class PasswordResetRequestForm(forms.Form):
    """Form for requesting password reset"""
    email = forms.EmailField(
        required=True,
        widget=forms.EmailInput(attrs={
            'class': 'form-control',
            'placeholder': 'Enter your email address'
        })
    )


class PasswordResetConfirmForm(forms.Form):
    """Form for confirming password reset"""
    new_password = forms.CharField(
        required=True,
        widget=forms.PasswordInput(attrs={
            'class': 'form-control',
            'placeholder': 'New password'
        })
    )
    confirm_password = forms.CharField(
        required=True,
        widget=forms.PasswordInput(attrs={
            'class': 'form-control',
            'placeholder': 'Confirm new password'
        })
    )

    def clean(self):
        cleaned_data = super().clean()
        new_password = cleaned_data.get('new_password')
        confirm_password = cleaned_data.get('confirm_password')
        if new_password and confirm_password and new_password != confirm_password:
            raise ValidationError('Passwords do not match')
        if new_password and len(new_password) < 8:
            raise ValidationError('Password must be at least 8 characters long')
        return cleaned_data







