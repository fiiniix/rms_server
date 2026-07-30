from django.contrib.auth.hashers import check_password
from django.contrib.auth import get_user_model
from django.db.models import Q
from django.core.exceptions import FieldDoesNotExist
from relaySystem.models import Company
from .models import CompanyStaff, CompanyAdmin, FiiniixStaff

User = get_user_model()

class EmailPhoneUsernameAuthenticationBackend(object):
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
        user_models = [User, FiiniixStaff, CompanyAdmin, CompanyStaff]
        authenticated_user = None
        
        for user_model in user_models:
            users = user_model.objects.filter(query)
            
            # Only filter by company if a company is detected from the request subdomain
            if request is not None:
                company_slug = getattr(request, 'company_slug', None)
                if company_slug:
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
                authenticated_user = user
                break

        return authenticated_user

    def get_user(self, user_id):
        # Check all user models for the user_id
        user_models = [User, FiiniixStaff, CompanyAdmin, CompanyStaff]
        for user_model in user_models:
            try:
                return user_model.objects.get(pk=user_id)
            except user_model.DoesNotExist:
                continue
        return None






from django.contrib.auth.hashers import check_password
from django.contrib.auth import get_user_model
from django.db.models import Q
from relaySystem.models import Company
from .models import CompanyStaff, CompanyAdmin, FiiniixStaff

User = get_user_model()

class EmailPhoneUsernameAuthenticationBackend(object):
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
        user_models = [User, FiiniixStaff, CompanyAdmin, CompanyStaff]
        authenticated_user = None
        
        for user_model in user_models:
            users = user_model.objects.filter(query)
            
            # Only filter by company if a company is detected from the request subdomain
            # For CompanyStaff, CompanyAdmin models that have a company ForeignKey
            if request is not None:
                company_slug = getattr(request, 'company_slug', None)
                if company_slug and user_model != User:
                    # Only apply company filter for company-specific user models
                    company = Company.objects.filter(slug=company_slug).first()
                    if company:
                        users = users.filter(company=company)

            user = users.first()
            if user is None:
                continue

            # Verify password
            if check_password(password, user.password):
                authenticated_user = user
                break

        return authenticated_user

    def get_user(self, user_id):
        # Check all user models for the user_id
        user_models = [User, FiiniixStaff, CompanyAdmin, CompanyStaff]
        for user_model in user_models:
            try:
                return user_model.objects.get(pk=user_id)
            except user_model.DoesNotExist:
                continue
        return None
