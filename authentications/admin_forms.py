from django import forms
from relaySystem.models import Company, CompanyTheme
from .models import User

class CompanyRegistrationForm(forms.ModelForm):
    class Meta:
        model = Company
        fields = ['name', 'slug', 'logo', 'email', 'phone', 'address', 'website', 'is_active']
        widgets = {
            'name': forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'Company Name'}),
            'slug': forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'Company Slug'}),
            'email': forms.EmailInput(attrs={'class': 'form-control', 'placeholder': 'Company Email'}),
            'phone': forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'Company Phone'}),
            'address': forms.Textarea(attrs={'class': 'form-control', 'placeholder': 'Company Address', 'rows': 3}),
            'website': forms.URLInput(attrs={'class': 'form-control', 'placeholder': 'Company Website'}),
        }

    def clean_slug(self):
        slug = self.cleaned_data['slug']
        qs = Company.objects.filter(slug=slug)
        if self.instance.pk:
            qs = qs.exclude(pk=self.instance.pk)
        if qs.exists():
            raise forms.ValidationError('A company with this slug already exists.')
        return slug


class FiiniixStaffRegistrationForm(forms.ModelForm):
    password = forms.CharField(
        widget=forms.PasswordInput(attrs={'class': 'form-control', 'placeholder': 'Password'})
    )
    confirm_password = forms.CharField(
        widget=forms.PasswordInput(attrs={'class': 'form-control', 'placeholder': 'Confirm Password'})
    )

    class Meta:
        model = User
        fields = [
            'username', 'email', 'first_name', 'last_name', 'middle_name',
            'phone_number', 'staff_id_number', 'country', 'department', 'position'
        ]
        widgets = {
            'username': forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'Username'}),
            'email': forms.EmailInput(attrs={'class': 'form-control', 'placeholder': 'Email'}),
            'first_name': forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'First Name'}),
            'last_name': forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'Last Name'}),
            'middle_name': forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'Middle Name'}),
            'phone_number': forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'Phone Number'}),
            'staff_id_number': forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'Staff ID (letters, digits, hyphens allowed)'}),
            'country': forms.Select(attrs={'class': 'form-control'}),
            'department': forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'Department'}),
            'position': forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'Position'}),
        }

    def clean_email(self):
        email = self.cleaned_data['email'].strip().lower()
        if User.objects.filter(email__iexact=email).exists():
            raise forms.ValidationError('A user with this email already exists.')
        return email

    def clean_phone_number(self):
        phone_number = self.cleaned_data['phone_number']
        if User.objects.filter(phone_number=phone_number).exists():
            raise forms.ValidationError('A user with this phone number already exists.')
        return phone_number

    def clean_staff_id_number(self):
        value = self.cleaned_data.get('staff_id_number')
        if value in (None, ''):
            return value
        # The model column is CharField, so we accept letters, digits and hyphens.
        import re
        if not re.match(r'^[A-Za-z0-9\-]{1,50}$', str(value)):
            raise forms.ValidationError('Staff ID may contain letters, digits and hyphens (max 50 characters).')
        if User.objects.filter(company__isnull=True, staff_id_number=value).exists():
            raise forms.ValidationError('A Fiiniix staff member with this staff ID already exists.')
        return value

    def clean(self):
        cleaned_data = super().clean()
        password = cleaned_data.get('password')
        confirm_password = cleaned_data.get('confirm_password')

        if password and confirm_password and password != confirm_password:
            raise forms.ValidationError('Passwords do not match.')

        if password and len(password) < 8:
            raise forms.ValidationError('Password must be at least 8 characters long.')

        return cleaned_data

    def save(self, commit=True):
        password = self.cleaned_data['password']
        user = super().save(commit=False)
        user.company = None
        user.is_fiiniix_employee = True
        user.is_staff = True
        user.is_active = True
        user.set_password(password)

        if commit:
            user.save()

        return user


class CompanyThemeForm(forms.ModelForm):
    class Meta:
        model = CompanyTheme
        fields = [
            'page_background', 'page_background_alt', 'surface_background',
            'card_background', 'header_background', 'border_color',
            'accent_color', 'text_color', 'muted_text_color',
        ]
        widgets = {
            'page_background': forms.TextInput(attrs={'class': 'form-control', 'type': 'color'}),
            'page_background_alt': forms.TextInput(attrs={'class': 'form-control', 'type': 'color'}),
            'surface_background': forms.TextInput(attrs={'class': 'form-control', 'type': 'color'}),
            'card_background': forms.TextInput(attrs={'class': 'form-control', 'type': 'color'}),
            'header_background': forms.TextInput(attrs={'class': 'form-control', 'type': 'color'}),
            'border_color': forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'rgba(148,163,184,.12)'}),
            'accent_color': forms.TextInput(attrs={'class': 'form-control', 'type': 'color'}),
            'text_color': forms.TextInput(attrs={'class': 'form-control', 'type': 'color'}),
            'muted_text_color': forms.TextInput(attrs={'class': 'form-control', 'type': 'color'}),
        }
