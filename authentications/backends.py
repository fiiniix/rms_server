from django.contrib.auth.hashers import check_password
from django.contrib.auth import get_user_model
from django.db.models import Q
from django.core.exceptions import FieldDoesNotExist
from relaySystem.models import Company # Assuming Company is still in relaySystem
from .models import CompanyUser

User = get_user_model()

class EmailPhoneUsernameAuthenticationBackend(object):
    def get_or_create_main_user(self, company_user):
        if company_user.main_user:
            return company_user.main_user

        main_user, created = User.objects.get_or_create(
            phone_number=company_user.phone_number,
            defaults={
                'email': company_user.email,
                'username': company_user.username,
                'first_name': company_user.first_name,
                'last_name': company_user.last_name,
                'middle_name': company_user.middle_name,
                'company': company_user.company,
                'country': company_user.country,
                'postcode': company_user.postcode,
                'staff_id_number': company_user.staff_id_number,
                'is_active': company_user.is_active,
                'is_staff': company_user.is_staff,
                'is_fiiniix_employee': False,
                'regional_office': company_user.regional_office,
                'area_office': company_user.area_office,
                'service_centre': company_user.service_centre,
                'staff_level': company_user.staff_level,
                'staff_position': company_user.staff_position,
            }
        )

        if created:
            main_user.password = company_user.password
            main_user.save()

        company_user.main_user = main_user
        company_user.save(update_fields=['main_user'])
        return main_user

    def authenticate(self, request, username=None, password=None, **kwargs):
        if not password:
            return None

        identifier = None
        if username:
            identifier = str(username).strip()
        elif kwargs.get('email'):
            identifier = str(kwargs.get('email')).strip()
        elif kwargs.get('phone_number'):
            identifier = str(kwargs.get('phone_number')).strip()

        if not identifier:
            return None

        # Create query to match phone number (exact), email (case-insensitive), or username (case-insensitive)
        # Email matching with both exact and iexact to handle various cases
        query = (
            Q(phone_number=identifier) |  # Exact match for phone
            Q(email__iexact=identifier) |  # Case-insensitive for email
            Q(username__iexact=identifier)  # Case-insensitive for username
        )
        
        # Check all user models in order of priority
        user_models = [User, CompanyUser] # FiiniixStaff, CompanyAdmin, CompanyStaff are now User and CompanyUser
        authenticated_user = None
        
        for user_model in user_models:
            users = user_model.objects.filter(query)
            
            # Only filter by company if a company is detected from the request subdomain.
            # Web login can opt out so it can redirect valid users to their registered company domain.
            if request is not None:
                company_slug = getattr(request, 'company_slug', None)
                if company_slug and not kwargs.get('allow_cross_company_login'):
                    try:
                        user_model._meta.get_field('company')
                        company = Company.objects.filter(slug=company_slug).first()
                        if company:
                            users = users.filter(company=company)
                    except FieldDoesNotExist:
                        pass

            user = users.first()
            if user is None:
                continue

            # Verify password
            if check_password(password, user.password):
                if isinstance(user, CompanyUser):
                    authenticated_user = self.get_or_create_main_user(user)
                else:
                    authenticated_user = user
                break

        return authenticated_user

    def get_user(self, user_id):
        try:
            return User.objects.get(pk=user_id)
        except User.DoesNotExist:
            return None
