from django.db import models
from django.contrib.auth.models import AbstractBaseUser, PermissionsMixin, BaseUserManager
from django.urls import reverse
from django_countries.fields import CountryField
from django.core.validators import RegexValidator
from django.core.exceptions import ValidationError
from django.utils.translation import gettext_lazy

from channels.layers import get_channel_layer
from asgiref.sync import async_to_sync


def nin_validate_length(value):
    an_integer = value
    a_string = str(an_integer)
    length = len(a_string)
    if length > 6:
        raise ValidationError(
            gettext_lazy('%(value)s is above 6 digits')
        )
    if length < 6:
        raise ValidationError(
            gettext_lazy('%(value)s is below 6 digits')
        )


phone_validator = RegexValidator(r"^(\+?\d{0,4})?\s?-?\s?(\(?\d{3}\)?)\s?-?\s?(\(?\d{3}\)?)\s?-?\s?(\(?\d{4}\)?)?$", "The phone number provided is invalid")


# ================================
# USER (Combines old User + FiiniixStaff)
# ================================

class UserManager(BaseUserManager):
    def create_user(self, email, password=None, **extra_fields):
        if not email:
            raise ValueError('Users must have an email address')

        email = self.normalize_email(email)
        user = self.model(email=email, **extra_fields)

        user.set_password(password)
        user.save()

        return user
    
    def create_superuser(self, email, password=None, **extra_fields):
        if not email:
            raise ValueError('Users must have an email address')

        email = self.normalize_email(email)
        user = self.model(
            email=email, 
            is_superuser=True, 
            is_staff=True, 
            is_active=True,
            is_fiiniix_employee=True,
            **extra_fields
        )

        user.set_password(password)
        user.save()

        return user
    
    def create_fiiniix_staff(self, email, password=None, **extra_fields):
        """Create a Fiiniix staff member (internal employee)"""
        extra_fields.setdefault('is_fiiniix_employee', True)
        extra_fields.setdefault('is_staff', True)
        extra_fields.setdefault('is_active', True)
        extra_fields.setdefault('company', None)
        return self.create_user(email, password, **extra_fields)
    
    def create_external_user(self, email, password=None, company=None, **extra_fields):
        """Create an external user (not Fiiniix employee)"""
        extra_fields.setdefault('is_fiiniix_employee', False)
        extra_fields.setdefault('is_staff', False)
        extra_fields.setdefault('is_active', False)
        extra_fields['company'] = company
        return self.create_user(email, password, **extra_fields)


class User(AbstractBaseUser, PermissionsMixin):
    """Combined model for all system users (Fiiniix staff and external users)"""
    
    # Basic Information
    username = models.CharField(max_length=255)
    email = models.EmailField(max_length=255, unique=True)
    company = models.ForeignKey('relaySystem.Company', on_delete=models.CASCADE, null=True, blank=True)
    first_name = models.CharField(max_length=255)
    last_name = models.CharField(max_length=255)
    middle_name = models.CharField(max_length=150, blank=True)
    
    # Status flags
    is_active = models.BooleanField(default=False)
    is_staff = models.BooleanField(default=False)
    is_fiiniix_employee = models.BooleanField(default=False)
    
    # Contact Information
    country = CountryField()
    phone_number = models.CharField(max_length=16, validators=[phone_validator], unique=True)
    postcode = models.CharField(max_length=12, blank=True)
    
    # Identification
    #staff_id_number = models.IntegerField(validators=[nin_validate_length])
    staff_id_number = models.CharField(max_length=50, unique=True)
    
    # Fiiniix employee specific fields (null for external users)
    department = models.CharField(max_length=255, null=True, blank=True)
    position = models.CharField(max_length=255, null=True, blank=True)
    
    # External user specific fields (for company-associated users)
    regional_office = models.CharField(max_length=255, null=True, blank=True)
    area_office = models.CharField(max_length=255, null=True, blank=True)
    service_centre = models.CharField(max_length=255, null=True, blank=True)
    staff_level = models.CharField(max_length=255, null=True, blank=True)
    staff_position = models.CharField(max_length=255, null=True, blank=True)
    
    # Profile
    profile_pic = models.ImageField(upload_to='media/userprofile/', blank=True)
    
    # Timestamps
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    # Override ManyToManyFields to avoid reverse accessor clashes
    groups = models.ManyToManyField(
        'auth.Group',
        verbose_name='groups',
        blank=True,
        help_text='The groups this user belongs to.',
        related_name='user_groups'
    )
    user_permissions = models.ManyToManyField(
        'auth.Permission',
        verbose_name='user permissions',
        blank=True,
        help_text='Specific permissions for this user.',
        related_name='user_permissions'
    )

    objects = UserManager()

    USERNAME_FIELD = 'phone_number'
    REQUIRED_FIELDS = ['email', 'first_name', 'last_name', 'staff_id_number']

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=['company', 'staff_id_number'],
                name='unique_user_staff_id_per_company',
            ),
            models.UniqueConstraint(
                fields=['staff_id_number'],
                condition=models.Q(company__isnull=True),
                name='unique_user_staff_id_without_company',
            ),
        ]

    def get_absolute_url(self):
        if self.is_fiiniix_employee:
            return reverse('authentications:fiiniixstaff-profile', args=[self.staff_id_number])
        else:
            return reverse('authentications:profileview', args=[self.staff_id_number])

    def get_full_name(self):
        return f"{self.first_name} {self.last_name}"

    def get_short_name(self):
        return f"{self.first_name[0]} {self.last_name[0]}"

    @property
    def is_fiiniix_staff(self):
        """Check if user is Fiiniix staff (based on email domain or flag)"""
        return self.is_active and (
            self.is_fiiniix_employee or 
            (self.is_staff and self.email.lower().endswith('@fiiniix.com'))
        )
    
    @property
    def user_type(self):
        """Return the user type classification"""
        if self.is_fiiniix_employee:
            return 'fiiniix_employee'
        elif self.company and hasattr(self, 'company_profile') and self.company_profile:
            return 'company_admin' if self.company_profile.is_admin else 'company_staff'
        else:
            return 'external_user'
    
    def clean(self):
        """Validate field consistency"""
        super().clean()
        
        # For Fiiniix employees
        if self.is_fiiniix_employee:
            self.is_staff = True
            # Clear external user fields
            self.regional_office = None
            self.area_office = None
            self.service_centre = None
            self.staff_level = None
            self.staff_position = None
        
        # For external users with company
        elif self.company:
            # Clear Fiiniix-specific fields
            self.department = None
            self.position = None
    
    def save(self, *args, **kwargs):
        self.clean()
        super().save(*args, **kwargs)
    
    def __str__(self):
        if self.is_fiiniix_employee:
            return f"{self.email} (Fiiniix Staff)"
        elif self.company:
            return f"{self.email} - {self.company.name}"
        else:
            return self.email


# ================================
# COMPANY USER (Combines CompanyAdmin + CompanyStaff)
# ================================

class CompanyUserManager(BaseUserManager):
    def create_user(self, email, password=None, **extra_fields):
        if not email:
            raise ValueError('Users must have an email address')

        email = self.normalize_email(email)
        user = self.model(email=email, **extra_fields)

        user.set_password(password)
        user.save()

        return user
    
    def create_superuser(self, email, password=None, **extra_fields):
        if not email:
            raise ValueError('Users must have an email address')

        email = self.normalize_email(email)
        user = self.model(
            email=email, 
            is_superuser=True, 
            is_staff=True, 
            is_active=True, 
            is_admin=False,
            **extra_fields
        )

        user.set_password(password)
        user.save()

        return user
    
    def create_company_admin(self, email, password=None, admin_level=1, **extra_fields):
        """Create a company admin user"""
        extra_fields.setdefault('is_admin', True)
        extra_fields.setdefault('is_staff', True)
        extra_fields.setdefault('is_active', True)
        extra_fields.setdefault('admin_level', admin_level)
        return self.create_user(email, password, **extra_fields)
    
    def create_company_staff(self, email, password=None, **extra_fields):
        """Create a regular company staff user"""
        extra_fields.setdefault('is_admin', False)
        extra_fields.setdefault('is_staff', False)
        extra_fields.setdefault('is_active', True)
        extra_fields.setdefault('admin_level', None)
        return self.create_user(email, password, **extra_fields)


class CompanyUser(AbstractBaseUser, PermissionsMixin):
    """Combined model for company staff and administrators"""
    
    ADMIN_LEVEL_CHOICES = [
        (1, 'Company Admin Level 1'),
        (2, 'Company Admin Level 2'),
        (3, 'Company Admin Level 3'),
        (4, 'Company Admin Level 4'),
    ]
    
    # Basic Information
    username = models.CharField(max_length=255)
    email = models.EmailField(max_length=255, unique=True)
    company = models.ForeignKey('relaySystem.Company', on_delete=models.CASCADE)
    first_name = models.CharField(max_length=255)
    last_name = models.CharField(max_length=255)
    middle_name = models.CharField(max_length=150, blank=True)
    
    # Status flags
    is_active = models.BooleanField(default=True)
    is_staff = models.BooleanField(default=False)
    is_admin = models.BooleanField(default=False)
    
    # Contact Information
    country = CountryField()
    phone_number = models.CharField(max_length=16, validators=[phone_validator], unique=True)
    postcode = models.CharField(max_length=12, blank=True)
    
    # Identification
    staff_id_number = models.CharField(max_length=50, unique=True)
    
    # Admin specific fields
    admin_level = models.IntegerField(choices=ADMIN_LEVEL_CHOICES, null=True, blank=True)
    
    # Location Information
    regional_office = models.CharField(max_length=255, null=True, blank=True)
    area_office = models.CharField(max_length=255, null=True, blank=True)
    service_centre = models.CharField(max_length=255, null=True, blank=True)
    
    # Staff specific fields
    staff_level = models.CharField(max_length=255, null=True, blank=True)
    staff_position = models.CharField(max_length=255, null=True, blank=True)
    
    # Profile
    profile_pic = models.ImageField(upload_to='media/userprofile/', blank=True)
    
    # Timestamps
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    
    # Link to main User (optional, for unified auth)
    main_user = models.OneToOneField(
        'User',
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='company_profile'
    )

    # Override ManyToManyFields to avoid reverse accessor clashes
    groups = models.ManyToManyField(
        'auth.Group',
        verbose_name='groups',
        blank=True,
        help_text='The groups this user belongs to.',
        related_name='companyuser_groups'
    )
    user_permissions = models.ManyToManyField(
        'auth.Permission',
        verbose_name='user permissions',
        blank=True,
        help_text='Specific permissions for this user.',
        related_name='companyuser_permissions'
    )

    objects = CompanyUserManager()

    USERNAME_FIELD = 'phone_number'
    REQUIRED_FIELDS = ['email', 'first_name', 'last_name', 'staff_id_number']

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=['company', 'staff_id_number'],
                name='unique_company_user_staff_id_per_company',
            ),
        ]

    def get_absolute_url(self):
        if self.is_admin:
            return reverse('authentications:companyadmin-profile', args=[self.staff_id_number])
        else:
            return reverse('authentications:companystaff-profile', args=[self.staff_id_number])

    def get_full_name(self):
        return f"{self.first_name} {self.last_name}"

    def get_short_name(self):
        return f"{self.first_name[0]} {self.last_name[0]}"
    
    def can_edit_staff(self):
        """Check if this user can edit company staff profiles"""
        return self.is_admin
    
    def get_admin_level_display_text(self):
        """Get admin level display text"""
        if self.is_admin and self.admin_level:
            return dict(self.ADMIN_LEVEL_CHOICES).get(self.admin_level, 'Unknown')
        return 'Not an admin'
    
    @property
    def user_type(self):
        """Return the user type as string"""
        return 'admin' if self.is_admin else 'staff'
    
    @property
    def display_role(self):
        """Get display role for the user"""
        if self.is_admin:
            return self.get_admin_level_display_text()
        else:
            return self.staff_position or 'Staff Member'
    
    def save(self, *args, **kwargs):
        # Ensure is_staff is True for admins
        if self.is_admin:
            self.is_staff = True
        # Ensure admin_level is None for non-admins
        if not self.is_admin:
            self.admin_level = None
        super().save(*args, **kwargs)
    
    def __str__(self):
        user_type = "Admin" if self.is_admin else "Staff"
        return f"{self.email} - {user_type} ({self.company.name})"


# ================================
# NOTIFICATION MODEL
# ================================

class Notification(models.Model):
    company = models.ForeignKey('relaySystem.Company', on_delete=models.CASCADE, null=True, blank=True, default=1)
    is_read = models.BooleanField(default=False)
    message = models.TextField()
    timestamp = models.DateTimeField(auto_now_add=True)
    station_codes = models.CharField(max_length=255, default=None)
    area_office = models.CharField(max_length=255, default=None)

    def get_absolute_url(self):
        return reverse('authentications:notify-detail', args=[self.station_codes])
    
    def __str__(self):
        return self.message

    

# ================================
# STATE MODEL
# ================================

class State(models.Model):
    company = models.ForeignKey('relaySystem.Company', on_delete=models.CASCADE, null=True, blank=True, default=1)
    stateName = models.CharField(max_length=225)
    slug = models.CharField(max_length=255, unique=True, null=True)

    def __str__(self):
        return self.stateName
    
    
# ================================
# LGA MODEL
# ================================

class LGA(models.Model):
    company = models.ForeignKey('relaySystem.Company', on_delete=models.CASCADE, null=True, blank=True, default=1)
    state = models.ForeignKey(State, related_name='local_gov', on_delete=models.CASCADE)
    localGovName = models.CharField(max_length=225) 
    slug = models.CharField(max_length=255, unique=False, null=True)
    
    def __str__(self):
        return self.localGovName


# ================================
# HELPER FUNCTIONS FOR MIGRATION
# ================================

'''
#Helper functions to migrate existing User, FiiniixStaff, CompanyAdmin, and CompanyStaff data to the new unified models"""
def migrate_existing_users():
    
    # Helper function to migrate existing User and FiiniixStaff to SystemUser
    # Run this in Django shell or as a data migration
    
    from django.contrib.auth import get_user_model
    
    # Migrate from old User model
    try:
        from authentications.models import User as OldUser
        for old_user in OldUser.objects.all():
            system_user, created = User.objects.get_or_create(
                phone_number=old_user.phone_number,
                defaults={
                    'email': old_user.email,
                    'username': old_user.username,
                    'company': old_user.company,
                    'first_name': old_user.first_name,
                    'last_name': old_user.last_name,
                    'middle_name': old_user.middle_name,
                    'country': old_user.country,
                    'staff_id_number': old_user.staff_id_number,
                    'postcode': old_user.postcode,
                    'regional_office': old_user.regional_office,
                    'area_office': old_user.area_office,
                    'service_centre': old_user.service_centre,
                    'staff_level': old_user.staff_level,
                    'staff_position': old_user.staff_position,
                    'profile_pic': old_user.profile_pic,
                    'is_active': old_user.is_active,
                    'is_staff': old_user.is_staff,
                    'is_fiiniix_employee': old_user.is_fiiniix_staff,
                    'created_at': old_user.created_at,
                    'updated_at': old_user.updated_at,
                }
            )
            if created:
                system_user.set_password(old_user.password)
                system_user.save()
    except ImportError:
        pass
    
    # Migrate from old FiiniixStaff model
    try:
        from authentications.models import FiiniixStaff as OldFiiniixStaff
        for old_staff in OldFiiniixStaff.objects.all():
            system_user, created = User.objects.get_or_create(
                phone_number=old_staff.phone_number,
                defaults={
                    'email': old_staff.email,
                    'username': old_staff.username,
                    'first_name': old_staff.first_name,
                    'last_name': old_staff.last_name,
                    'middle_name': old_staff.middle_name,
                    'country': old_staff.country,
                    'staff_id_number': old_staff.staff_id_number,
                    'department': old_staff.department,
                    'position': old_staff.position,
                    'profile_pic': old_staff.profile_pic,
                    'is_active': old_staff.is_active,
                    'is_staff': old_staff.is_staff,
                    'is_fiiniix_employee': True,
                    'created_at': old_staff.created_at,
                    'updated_at': old_staff.updated_at,
                }
            )
            if created:
                system_user.set_password(old_staff.password)
                system_user.save()
    except ImportError:
        pass


def migrate_company_users():
    
    # function to migrate existing CompanyAdmin and CompanyStaff to CompanyUser
    
    try:
        from authentications.models import CompanyAdmin as OldCompanyAdmin
        for old_admin in OldCompanyAdmin.objects.all():
            company_user, created = CompanyUser.objects.get_or_create(
                phone_number=old_admin.phone_number,
                defaults={
                    'email': old_admin.email,
                    'username': old_admin.username,
                    'company': old_admin.company,
                    'first_name': old_admin.first_name,
                    'last_name': old_admin.last_name,
                    'middle_name': old_admin.middle_name,
                    'country': old_admin.country,
                    'staff_id_number': old_admin.staff_id_number,
                    'admin_level': old_admin.admin_level,
                    'postcode': old_admin.postcode,
                    'regional_office': old_admin.regional_office,
                    'area_office': old_admin.area_office,
                    'service_centre': old_admin.service_centre,
                    'profile_pic': old_admin.profile_pic,
                    'is_active': old_admin.is_active,
                    'is_staff': old_admin.is_staff,
                    'is_admin': True,
                    'created_at': old_admin.created_at,
                    'updated_at': old_admin.updated_at,
                }
            )
            if created:
                company_user.set_password(old_admin.password)
                company_user.save()
    except ImportError:
        pass
    
    try:
        from authentications.models import CompanyStaff as OldCompanyStaff
        for old_staff in OldCompanyStaff.objects.all():
            company_user, created = CompanyUser.objects.get_or_create(
                phone_number=old_staff.phone_number,
                defaults={
                    'email': old_staff.email,
                    'username': old_staff.username,
                    'company': old_staff.company,
                    'first_name': old_staff.first_name,
                    'last_name': old_staff.last_name,
                    'middle_name': old_staff.middle_name,
                    'country': old_staff.country,
                    'staff_id_number': old_staff.staff_id_number,
                    'postcode': old_staff.postcode,
                    'regional_office': old_staff.regional_office,
                    'area_office': old_staff.area_office,
                    'service_centre': old_staff.service_centre,
                    'staff_level': old_staff.staff_level,
                    'staff_position': old_staff.staff_position,
                    'profile_pic': old_staff.profile_pic,
                    'is_active': old_staff.is_active,
                    'is_staff': old_staff.is_staff,
                    'is_admin': False,
                    'created_at': old_staff.created_at,
                    'updated_at': old_staff.updated_at,
                }
            )
            if created:
                company_user.set_password(old_staff.password)
                company_user.save()
    except ImportError:
        pass
 
'''

# ================================
# USAGE EXAMPLES
# ================================

"""
# Create a Fiiniix staff member
fiiniix_user = SystemUser.objects.create_fiiniix_staff(
    email='john.doe@fiiniix.com',
    password='securepassword123',
    first_name='John',
    last_name='Doe',
    phone_number='+1234567890',
    staff_id_number=123456,
    department='Engineering',
    position='Senior Developer',
    username='johndoe',
    country='US'
)

# Create an external user
external_user = SystemUser.objects.create_external_user(
    email='jane.smith@example.com',
    password='securepassword123',
    first_name='Jane',
    last_name='Smith',
    phone_number='+1234567891',
    staff_id_number=123457,
    company=some_company_instance,
    username='janesmith',
    country='US',
    regional_office='North Region',
    area_office='Downtown',
    staff_position='Manager'
)

# Create a company admin
company_admin = CompanyUser.objects.create_company_admin(
    email='admin@company.com',
    password='adminpassword123',
    admin_level=1,
    first_name='Admin',
    last_name='User',
    phone_number='+1234567892',
    staff_id_number=123458,
    company=some_company_instance,
    username='adminuser',
    country='US',
    regional_office='HQ',
    area_office='Main Office'
)

# Create a company staff member
company_staff = CompanyUser.objects.create_company_staff(
    email='staff@company.com',
    password='staffpassword123',
    first_name='Staff',
    last_name='Member',
    phone_number='+1234567893',
    staff_id_number=123459,
    company=some_company_instance,
    username='staffmember',
    country='US',
    staff_level='Senior',
    staff_position='Technician'
)

# Query examples
all_fiiniix_staff = SystemUser.objects.filter(is_fiiniix_employee=True)
active_external_users = SystemUser.objects.filter(is_fiiniix_employee=False, is_active=True)
company_admins = CompanyUser.objects.filter(is_admin=True)
company_staff_members = CompanyUser.objects.filter(is_admin=False)

# Link company user to system user (optional)
company_admin.system_user = fiiniix_user
company_admin.save()
"""

