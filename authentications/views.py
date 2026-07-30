import email
from django.shortcuts import render
from .models import *
from django.views import View
from .forms import *
from django.shortcuts import redirect, get_object_or_404
from django.contrib import messages
from django.contrib.auth.decorators import login_required, user_passes_test
from django import forms
from django.conf import settings
from relaySystem.models import Company, CompanyTheme, Region, AreaOffice, ServiceCentre, Feeder33KV, Level, Position
from django.contrib.auth.models import Group
from django.contrib.auth import authenticate, login, logout
from django.contrib.auth import get_user_model
from validate_email import validate_email
from django.http import JsonResponse
from django.http.request import split_domain_port
from django.core.serializers import serialize
import json
from authentications.serializers import UserSerializer, CompanyUserSerializer
from rest_framework import generics, request
from rest_framework import mixins
from rest_framework import permissions
from authentications.permissions import IsOwnerOrReadOnly
from rest_framework import status
from rest_framework.response import Response
from rest_framework.decorators import api_view, permission_classes
from rest_framework.authtoken.models import Token
from django.core.exceptions import ObjectDoesNotExist
from rest_framework.permissions import IsAuthenticated
from rest_framework.views import APIView
from django.contrib.admin.views.decorators import staff_member_required
from .admin_forms import CompanyRegistrationForm, CompanyThemeForm

from django.utils.encoding import force_bytes, force_str, DjangoUnicodeDecodeError
from django.utils.http import urlsafe_base64_encode
from .utils import token_generator
from django.contrib.sites.shortcuts import get_current_site
from django.core.mail import EmailMessage
from django.http import HttpResponse, Http404
from django.utils.text import slugify
from django.core import signing
from urllib.parse import quote
from channels.layers import get_channel_layer
from asgiref.sync import async_to_sync

from .backends import EmailPhoneUsernameAuthenticationBackend as EoP


DOMAIN_LOGIN_SALT = 'company-domain-login'
DOMAIN_LOGIN_MAX_AGE = 120


# ================================
# HELPER FUNCTIONS
# ================================

def get_company_for_request(request):
    company = getattr(request, 'company', None)
    if company:
        return company

    selected_company_id = request.session.get('selected_company_id')
    if selected_company_id:
        return Company.objects.filter(id=selected_company_id).first()

    return None


def get_company_host(request, company):
    if not company:
        return None

    hostname, port = split_domain_port(request.get_host())
    hostname = hostname.lower()

    if hostname in ['127.0.0.1', 'localhost'] or hostname.endswith('.localhost'):
        base_domain = 'localhost'
    else:
        base_domain = getattr(settings, 'COMPANY_BASE_DOMAIN', hostname)

    redirect_host = f"{company.slug}.{base_domain}"
    if port and port not in ['80', '443']:
        redirect_host = f"{redirect_host}:{port}"

    return redirect_host


def is_local_request(request):
    hostname = request.get_host().split(':')[0].lower()
    return hostname in ['127.0.0.1', 'localhost'] or hostname.endswith('.localhost')


def ensure_company_subdomain(request, company, path=None):
    if not company:
        return None

    company_host = get_company_host(request, company)
    if not company_host:
        return None

    current_host = request.get_host().lower()
    if current_host != company_host:
        path = path or request.path
        return redirect(f"{request.scheme}://{company_host}{path}")

    return None


def get_registered_company_for_user(user):
    company_profile = get_user_company_profile(user)
    return getattr(user, 'company', None) or getattr(company_profile, 'company', None)


def company_has_profile_admin(company):
    """A company must have at least one active admin before open registration."""
    if not company:
        return False
    return CompanyUser.objects.filter(company=company, is_admin=True, is_active=True).exists()

def redirect_to_registered_company_domain(request, company, path='/'):
    if not company:
        return None

    company_host = get_company_host(request, company)
    if company_host and request.get_host().lower() != company_host.lower():
        return redirect(f"{request.scheme}://{company_host}{path}")

    return None


def build_company_domain_login_url(request, user, company, next_path='/'):
    company_host = get_company_host(request, company)
    if not company_host or request.get_host().lower() == company_host.lower():
        return None

    token = signing.dumps({'user_id': user.pk}, salt=DOMAIN_LOGIN_SALT)
    return f"{request.scheme}://{company_host}/authentication/domain-login/{token}/?next={quote(next_path, safe='/')}"


def is_fiiniix_staff_user(user):
    """Check if user is Fiiniix staff"""
    return user.is_authenticated and (getattr(user, 'is_fiiniix_staff', False) or user.is_superuser)


def is_company_admin(user):
    """Check if user is a Company Admin"""
    return user.is_authenticated and hasattr(user, 'company_profile') and user.company_profile and user.company_profile.is_admin


def is_company_staff(user):
    """Check if user is a Company Staff member"""
    return user.is_authenticated and hasattr(user, 'company_profile') and user.company_profile and not user.company_profile.is_admin


def get_user_company_profile(user):
    """Get the CompanyUser profile for a User if it exists"""
    if isinstance(user, CompanyUser):
        return user
    return getattr(user, 'company_profile', None)


# ================================
# AUTHENTICATION VIEWS
# ================================

def user_logout(request):
    """Logout view that accepts both GET and POST requests"""
    try:
        if request.user.is_authenticated:
            # Delete the user's token if it exists
            try:
                request.user.auth_token.delete()
            except ObjectDoesNotExist:
                pass
            logout(request)
        messages.success(request, 'You have been logged out successfully.')
        return redirect('authentications:userlogin')
    except Exception as e:
        messages.error(request, f'Error logging out: {str(e)}')
        return redirect('authentications:userlogin')


@api_view(['POST'])
@permission_classes([IsAuthenticated])
def api_user_logout(request):
    """API endpoint for logout that only accepts POST"""
    try:
        # Delete the user's token to logout
        request.user.auth_token.delete()
        logout(request)
        return Response({'message': 'Successfully logged out.'}, status=status.HTTP_200_OK)
    except Exception as e:
        return Response({'error': str(e)}, status=status.HTTP_500_INTERNAL_SERVER_ERROR)


def domain_login(request, token):
    try:
        data = signing.loads(token, salt=DOMAIN_LOGIN_SALT, max_age=DOMAIN_LOGIN_MAX_AGE)
    except signing.BadSignature:
        messages.error(request, 'Login link expired. Please login again.', 'danger')
        return redirect('authentications:userlogin')

    user = get_user_model().objects.filter(pk=data.get('user_id')).first()
    if not user or not user.is_active:
        messages.error(request, 'Unable to complete login. Please login again.', 'danger')
        return redirect('authentications:userlogin')

    company = get_registered_company_for_user(user)
    if company:
        request.session['selected_company_id'] = company.id

    login(request, user, backend='authentications.backends.EmailPhoneUsernameAuthenticationBackend')
    next_url = request.GET.get('next') or '/'
    if not next_url.startswith('/') or next_url.startswith('//'):
        next_url = '/'
    return redirect(next_url)


# ================================
# NOTIFICATION VIEWS
# ================================

@api_view(['GET'])
@permission_classes([IsAuthenticated])
def check_unread_notifications(request):
    """Check if there are unread notifications - used for polling instead of constant WebSocket"""
    user = request.user
    
    try:
        if user.is_superuser:
            unread_count = Notification.objects.filter(is_read=False).count()
        elif is_company_staff(user) or is_company_admin(user):
            company_profile = get_user_company_profile(user)
            if company_profile and company_profile.staff_position == "SERVICE ENGINEER":
                area_office = getattr(company_profile, 'area_office', None)
                if area_office:
                    unread_count = Notification.objects.filter(is_read=False, area_office=area_office).count()
                else:
                    unread_count = 0
            else:
                unread_count = 0
        else:
            unread_count = 0
        
        return Response({
            'has_unread': unread_count > 0,
            'unread_count': unread_count
        }, status=status.HTTP_200_OK)
    except Exception as e:
        return Response({'error': str(e)}, status=status.HTTP_500_INTERNAL_SERVER_ERROR)


@api_view(['GET'])
@permission_classes([IsAuthenticated])
def get_unread_notifications(request):
    """Get unread notifications for display - called only when there are updates"""
    user = request.user
    
    try:
        if user.is_superuser:
            queryset = Notification.objects.filter(is_read=False).order_by('-timestamp')[:10]
        elif is_company_staff(user) or is_company_admin(user):
            company_profile = get_user_company_profile(user)
            if company_profile and company_profile.staff_position == "SERVICE ENGINEER":
                area_office = getattr(company_profile, 'area_office', None)
                if area_office:
                    queryset = Notification.objects.filter(is_read=False, area_office=area_office).order_by('-timestamp')[:10]
                else:
                    queryset = []
            else:
                queryset = []
        else:
            queryset = []
        
        notifications = [
            {
                "id": n.id,
                "message": n.message,
                "station_codes": n.station_codes,
                "area_office": n.area_office,
                "time": n.timestamp.strftime('%Y-%m-%d %H:%M:%S'),
            }
            for n in queryset
        ]
        
        return Response({
            'notifications': notifications,
            'unread_count': len(notifications)
        }, status=status.HTTP_200_OK)
    except Exception as e:
        return Response({'error': str(e)}, status=status.HTTP_500_INTERNAL_SERVER_ERROR)


@login_required
def notify_alert(request):
    if request.user.is_authenticated:
        user = request.user
        company_profile = get_user_company_profile(user)
        
        if request.user.is_superuser:
            notify = Notification.objects.all()
            serialized_data = serialize('json', notify)
            return JsonResponse({"serialized_data": serialized_data}, safe=False)
        
        elif company_profile and company_profile.staff_position == "HQ":
            from relaySystem.models import Station
            station = Station.objects.filter(company=company_profile.company)
            for s in station:
                notify2 = Notification.objects.filter(station_code=s.code)
                serialized_data = serialize('json', notify2)
                return JsonResponse({"serialized_data": serialized_data}, safe=False)
        
        elif company_profile and company_profile.staff_position in ["REGIONAL", "MTECH"]:
            from relaySystem.models import Station
            station = Station.objects.filter(regional_office=company_profile.regional_office)
            for s in station:
                each_station_notifification = Notification.objects.filter(station_code=s.code)
                serialized_data = serialize('json', each_station_notifification)
                return JsonResponse({"serialized_data": serialized_data}, safe=False)
        
        elif company_profile and company_profile.staff_position in ["SMD", "OMS", "DSO"]:
            from relaySystem.models import Station
            station = Station.objects.filter(area_office=company_profile.area_office)
            for s in station:
                each_station_notifification = Notification.objects.filter(station_code=s.code)
                serialized_data = serialize('json', each_station_notifification)
                return JsonResponse({"serialized_data": serialized_data}, safe=False)
        
        elif company_profile and company_profile.staff_position in ["SERVICE ENGINEER", "OFFICER"]:
            from relaySystem.models import Station
            station = Station.objects.filter(area_office=company_profile.area_office)
            for s in station:
                each_station_notifification = Notification.objects.filter(station_code=s.code)
                serialized_data = serialize('json', each_station_notifification)
                return JsonResponse({"serialized_data": serialized_data}, safe=False)
        
        else:
            return JsonResponse('no notification', safe=False)


@login_required
def notify(request):
    if request.user.is_authenticated:
        user = request.user
        profile = User.objects.get(email=user.email)
        return render(request, 'authentications/notify.html', {'profile': profile})


# ================================
# PROFILE VIEWS
# ================================

@login_required
def profile(request):
    """View for User profile"""
    user = request.user
    company_profile = get_user_company_profile(user)
    
    context = {
        'user': user,
        'company_profile': company_profile,
        'user_type': user.user_type
    }
    return render(request, 'authentications/profile-detail.html', context)


@login_required
def profile_view(request, slug):
    """View another user's profile by staff ID"""
    user = request.user
    company = get_company_for_request(request)
    company_profile = get_user_company_profile(user)
    if not company and company_profile:
        company = company_profile.company

    # Try to find in User first
    try:
        user_lookup = {'staff_id_number': slug}
        if company:
            user_lookup['company'] = company
        else:
            user_lookup['company__isnull'] = True

        post = User.objects.get(**user_lookup)
        company_profile = get_user_company_profile(post)
        context = {
            'post': post,
            'company_profile': company_profile,
            'user_type': post.user_type
        }
    except User.DoesNotExist:
        # If not found, try CompanyUser
        try:
            company_user_lookup = {'staff_id_number': slug}
            if company:
                company_user_lookup['company'] = company

            post = CompanyUser.objects.get(**company_user_lookup)
            context = {'post': post, 'user_type': 'company_user'}
        except CompanyUser.DoesNotExist:
            messages.error(request, 'User not found')
            return redirect('authentications:profile')
    
    return render(request, 'authentications/profile_view.html', context)


@login_required
def profile_edit(request):
    """Edit User profile"""
    user = request.user
    
    if request.method == 'POST':
        user_form = UserFormUpdate(request.POST, request.FILES, instance=user)
        
        if user_form.is_valid():
            user_form.save()
            messages.success(request, 'Your profile is updated successfully')
            return redirect('authentications:edit-profile')
        else:
            messages.error(request, 'Failed to save profile')
    else:
        user_form = UserFormUpdate(instance=user)
    
    company_profile = get_user_company_profile(user)
    return render(request, 'authentications/update_profile.html', {
        'user_form': user_form,
        'user': user,
        'company_profile': company_profile
    })


# ================================
# COMPANY SELECTION AND REGISTRATION
# ================================

class SelectCompany(View):
    """View to select a company before registration"""
    
    def get(self, request):
        if request.user.is_authenticated:
            return redirect('relaysystem:home')
        
        # Check if company is already in subdomain
        company = getattr(request, 'company', None)
        if company:
            return redirect('authentications:userlogin')
        
        # Get all available companies
        companies = Company.objects.all()
        context = {'companies': companies}
        return render(request, 'authentications/select_company.html', context)

    def post(self, request):
        if request.user.is_authenticated:
            return redirect('relaysystem:home')
        
        company_id = request.POST.get('company_id', '').strip()
        if not company_id:
            messages.error(request, 'Please select a company')
            companies = Company.objects.all()
            return render(request, 'authentications/select_company.html', {'companies': companies})
        
        try:
            company = Company.objects.get(id=company_id)
            request.session['selected_company_id'] = company.id
            request.session.save()
            messages.success(request, f'You selected {company.name}. Please login with your company account.')

            redirect_host = get_company_host(request, company)

            return redirect(f"{request.scheme}://{redirect_host}/authentication/login/")
        except Company.DoesNotExist:
            messages.error(request, 'Selected company not found')
            companies = Company.objects.all()
            return render(request, 'authentications/select_company.html', {'companies': companies})


class Register(View):
    """Public company registration is closed.

    Fiiniix creates the first company profile admins. Those admins add all
    other company users from the authenticated company-staff screens.
    """

    def _redirect_to_company_login(self, request, company=None):
        if company:
            redirect_response = ensure_company_subdomain(request, company, '/authentication/login/')
            if redirect_response:
                return redirect_response

        messages.info(
            request,
            'Company self-registration is closed. Please login or contact your company admin to create your account.'
        )
        return redirect('authentications:userlogin')

    def get(self, request, data=None):
        if request.user.is_authenticated:
            return redirect('relaysystem:home')

        company = get_company_for_request(request)
        if not company:
            messages.info(request, 'Please select your company to continue to login.')
            return redirect('authentications:select-company')

        return self._redirect_to_company_login(request, company)

    def post(self, request):
        company = get_company_for_request(request)
        return self._redirect_to_company_login(request, company)


# ================================
# MESSAGE/NOTIFICATION VIEWS
# ================================

@login_required
def message(request):
    if request.user.is_authenticated:
        user = request.user
        company_profile = get_user_company_profile(user)
        
        if request.user.is_superuser or (company_profile and company_profile.staff_position == "HQ"):
            notify = Notification.objects.all()
            context = {'messages': notify}
            return render(request, 'message/messages.html', context)
        elif company_profile and company_profile.staff_position in ["SERVICE ENGINEER", "SMD", "OFFICER", "OMS"]:
            notify = Notification.objects.filter(area_office=company_profile.area_office)
            context = {'messages': notify}
            return render(request, 'message/messages.html', context)
        else:
            context = {'messages': []}
            return render(request, 'message/messages.html', context)
    else:
        return redirect('authentications:userlogin')


@login_required
def message_summary(request, slug):
    notifiy_detail = Notification.objects.filter(station_codes=slug)
    context = {'messages': notifiy_detail}
    return render(request, 'message/messages_detail.html', context)


# ================================
# API VIEWS
# ================================

class APILoginView(APIView):
    def post(self, request):
        email = request.data.get('email')
        password = request.data.get('password')
        user = authenticate(request, username=email, password=password)
        
        if user is not None:
            token, created = Token.objects.get_or_create(user=user)
            company_profile = get_user_company_profile(user)
            
            response_data = {
                'token': token.key,
                'email': user.email,
                'first_name': user.first_name,
                'staff_id_number': user.staff_id_number,
                'phone_number': user.phone_number,
                'user_type': user.user_type
            }
            
            if company_profile:
                response_data.update({
                    'service_centre': company_profile.service_centre,
                    'area_office': company_profile.area_office,
                    'staff_position': company_profile.staff_position,
                    'regional_office': company_profile.regional_office,
                    'is_admin': company_profile.is_admin
                })
            else:
                response_data.update({
                    'department': user.department,
                    'position': user.position
                })
            
            return Response(response_data, status=200)
        
        return Response({'error': 'Invalid credentials or wrong company subdomain'}, status=400)


class UserLoginView(View):
    form_class = UserLoginForm
    template_name = 'authentications/login.html'

    def dispatch(self, request, *args, **kwargs):
        if request.user.is_authenticated:
            if is_fiiniix_staff_user(request.user):
                return redirect('authentications:fiiniix-manage-companies')
            company = get_registered_company_for_user(request.user)
            redirect_response = redirect_to_registered_company_domain(request, company)
            if redirect_response:
                return redirect_response
            return redirect('relaysystem:home')
        return super().dispatch(request, *args, **kwargs)

    def get(self, request):
        company = get_company_for_request(request)
        if company:
            redirect_response = ensure_company_subdomain(request, company, '/authentication/login/')
            if redirect_response:
                return redirect_response

        form = self.form_class()
        messages.success(request, 'please input your credentials', 'success')
        return render(request, self.template_name, {'form': form, 'company': company})

    def post(self, request):
        company = get_company_for_request(request)
        form = self.form_class(request.POST)
        
        if form.is_valid():
            cd = form.cleaned_data
            user = authenticate(
                request,
                username=cd['identifier'],
                password=cd['password'],
                allow_cross_company_login=True,
            )
            
            if user is not None:
                is_fiiniix_staff = getattr(user, 'is_fiiniix_staff', False)
                company = get_registered_company_for_user(user)

                if not company and not is_fiiniix_staff:
                    messages.error(request, 'Please select your subscribed company before logging in.', 'danger')
                    return redirect('authentications:select-company')
                
                if is_fiiniix_staff:
                    login(request, user)
                    return redirect('authentications:fiiniix-manage-companies')
                
                if company:
                    domain_login_url = build_company_domain_login_url(request, user, company)
                    if domain_login_url:
                        return redirect(domain_login_url)

                    login(request, user)
                    request.session['selected_company_id'] = company.id
                    request.session.save()
                    redirect_response = redirect_to_registered_company_domain(request, company)
                    if redirect_response:
                        return redirect_response
                else:
                    login(request, user)
                
                return redirect('relaysystem:home')
            else:
                messages.error(request, 'Your credentials are incorrect!', 'danger')

        return render(request, self.template_name, {'form': form, 'company': company})


# ================================
# VALIDATION VIEWS
# ================================

class UsernamevalidationView(View):
    def post(self, request):
        data = json.loads(request.body)
        username = data['username']
        
        if not str(username).isalnum():
            return JsonResponse({'username_error': 'username should only contain alphanumeric characters'}, status=400)
        
        if User.objects.filter(username=username).exists():
            return JsonResponse({'username_error': 'sorry username in use'}, status=409)
        
        return JsonResponse({'username_valid': True})


class EmailvalidationView(View):
    def post(self, request):
        data = json.loads(request.body)
        email = data['email']
        
        if not validate_email(email):
            return JsonResponse({'email_error': 'email is invalid'}, status=400)
        
        if User.objects.filter(email=email).exists():
            return JsonResponse({'email_error': 'sorry email in use'}, status=409)
        
        return JsonResponse({'email_valid': True})


# ================================
# REST API VIEWS
# ================================

class UserAPIView(generics.GenericAPIView, mixins.CreateModelMixin,
                  mixins.ListModelMixin, mixins.RetrieveModelMixin,
                  mixins.DestroyModelMixin, mixins.UpdateModelMixin):
    serializer_class = UserSerializer
    queryset = User.objects.all()
    permission_classes = [permissions.IsAuthenticatedOrReadOnly, IsOwnerOrReadOnly]
    lookup_field = 'id'

    def get(self, request, id=None):
        if id:
            return self.retrieve(request)
        else:
            return self.list(request)

    def post(self, request):
        return self.create(request)

    def put(self, request, id=None):
        return self.update(request, id)

    def delete(self, request, id):
        return self.destroy(request, id)


class CompanyUserAPIView(generics.GenericAPIView, mixins.CreateModelMixin,
                         mixins.ListModelMixin, mixins.RetrieveModelMixin,
                         mixins.DestroyModelMixin, mixins.UpdateModelMixin):
    serializer_class = CompanyUserSerializer
    queryset = CompanyUser.objects.all()
    permission_classes = [permissions.IsAuthenticatedOrReadOnly]
    lookup_field = 'id'

    def get(self, request, id=None):
        if id:
            return self.retrieve(request)
        else:
            return self.list(request)

    def post(self, request):
        return self.create(request)

    def put(self, request, id=None):
        return self.update(request, id)

    def delete(self, request, id):
        return self.destroy(request, id)


# ================================
# COMPANY MANAGEMENT VIEWS
# ================================

@user_passes_test(is_fiiniix_staff_user)
def register_company(request):
    if request.method == 'POST':
        form = CompanyRegistrationForm(request.POST, request.FILES)
        if form.is_valid():
            form.save()
            messages.success(request, 'Company registered successfully!')
            return redirect('authentications:register-company')
    else:
        form = CompanyRegistrationForm()
    return render(request, 'authentications/register_company.html', {'form': form})


@user_passes_test(is_fiiniix_staff_user)
def fiiniix_manage_companies(request):
    """View for Fiiniix staff to manage all companies"""
    companies = Company.objects.all()
    return render(request, 'authentications/fiiniix_manage_companies.html', {'companies': companies})


@login_required
def manage_company_staff(request):
    """View for CompanyAdmin to manage CompanyStaff and CompanyAdmin profiles"""
    user = request.user
    company_profile = get_user_company_profile(user)
    
    # Check if user is CompanyAdmin
    if not company_profile or not company_profile.is_admin:
        messages.error(request, 'You do not have permission to access this page.')
        return redirect('relaysystem:home')
    
    # Get all CompanyUser records for this admin's company
    all_company_users = CompanyUser.objects.filter(company=company_profile.company)
    
    # Separate admins and staff
    admins = all_company_users.filter(is_admin=True)
    staff_members = all_company_users.filter(is_admin=False)
    
    context = {
        'admins': admins,
        'staff_members': staff_members,
        'company': company_profile.company,
        'admin_level': company_profile.admin_level,
        'current_user_profile': company_profile
    }
    
    return render(request, 'authentications/manage_company_staff.html', context)


@login_required
def edit_company_staff(request, staff_id):
    """View for CompanyAdmin to edit CompanyUser profiles"""
    user = request.user
    company_profile = get_user_company_profile(user)

    if not company_profile or not company_profile.is_admin:
        messages.error(request, 'You do not have permission to access this page.')
        return redirect('relaysystem:home')

    if not company_profile.can_edit_staff():
        messages.error(request, 'You do not have permission to edit staff profiles.')
        return redirect('relaysystem:home')

    try:
        staff = CompanyUser.objects.get(id=staff_id, company=company_profile.company)
    except CompanyUser.DoesNotExist:
        messages.error(request, 'Staff member not found.')
        return redirect('authentications:manage-company-staff')

    company = company_profile.company

    if request.method == 'POST':
        staff.first_name = request.POST.get('first_name', staff.first_name)
        staff.last_name = request.POST.get('last_name', staff.last_name)
        staff.staff_position = request.POST.get('staff_position') or None
        staff.staff_level = request.POST.get('staff_level') or None
        staff.regional_office = request.POST.get('regional_office') or None
        staff.area_office = request.POST.get('area_office') or None
        staff.service_centre = request.POST.get('service_centre') or None
        staff.save()

        if staff.main_user:
            staff.main_user.first_name = staff.first_name
            staff.main_user.last_name = staff.last_name
            staff.main_user.staff_position = staff.staff_position
            staff.main_user.staff_level = staff.staff_level
            staff.main_user.regional_office = staff.regional_office
            staff.main_user.area_office = staff.area_office
            staff.main_user.service_centre = staff.service_centre
            staff.main_user.save()

        messages.success(request, f'Profile for {staff.get_full_name()} has been updated.')
        return redirect('authentications:manage-company-staff')

    context = {
        'staff': staff,
        'company': company,
        'is_admin_user': staff.is_admin,
        'position_choices': Position.objects.filter(company=company),
        'level_choices': STAFF_LEVEL_CHOICES,
        'region_choices': Region.objects.filter(company=company),
        'area_choices': AreaOffice.objects.filter(region__company=company),
        'service_centre_choices': ServiceCentre.objects.filter(areaOffice__region__company=company),
    }

    return render(request, 'authentications/edit_company_staff.html', context)

@login_required
def create_company_staff(request):
    """View for CompanyAdmin to create new company staff"""
    user = request.user
    company_profile = get_user_company_profile(user)
    
    # Check if user is CompanyAdmin
    if not company_profile or not company_profile.is_admin:
        messages.error(request, 'You do not have permission to access this page.')
        return redirect('relaysystem:home')
    
    if request.method == 'POST':
        form = CompanyUserCreationForm(request.POST, company=company_profile.company)
        
        if form.is_valid():
            # Check if user already exists
            phone_number = form.cleaned_data['phone_number']
            email = form.cleaned_data['email']
            staff_id_number = form.cleaned_data['staff_id_number']
            
            if CompanyUser.objects.filter(phone_number=phone_number).exists():
                messages.error(request, 'Phone number already registered.')
                return render(request, 'authentications/create_company_staff.html', {'form': form, 'company': company_profile.company})
            
            if CompanyUser.objects.filter(email=email).exists():
                messages.error(request, 'Email already registered.')
                return render(request, 'authentications/create_company_staff.html', {'form': form, 'company': company_profile.company})

            if CompanyUser.objects.filter(company=company_profile.company, staff_id_number=staff_id_number).exists():
                messages.error(request, 'Staff ID number already registered for this company.')
                return render(request, 'authentications/create_company_staff.html', {'form': form, 'company': company_profile.company})

            if User.objects.filter(phone_number=phone_number).exists():
                messages.error(request, 'Phone number already registered.')
                return render(request, 'authentications/create_company_staff.html', {'form': form, 'company': company_profile.company})

            if User.objects.filter(email=email).exists():
                messages.error(request, 'Email already registered.')
                return render(request, 'authentications/create_company_staff.html', {'form': form, 'company': company_profile.company})

            if User.objects.filter(company=company_profile.company, staff_id_number=staff_id_number).exists():
                messages.error(request, 'Staff ID number already registered for this company.')
                return render(request, 'authentications/create_company_staff.html', {'form': form, 'company': company_profile.company})
            
            # Create the company user
            is_admin = form.cleaned_data.get('is_admin', False)
            
            if is_admin:
                new_user = CompanyUser.objects.create_company_admin(
                    username=form.cleaned_data['username'],
                    email=email,
                    first_name=form.cleaned_data['first_name'],
                    last_name=form.cleaned_data['last_name'],
                    phone_number=phone_number,
                    staff_id_number=staff_id_number,
                    company=company_profile.company,
                    admin_level=form.cleaned_data.get('admin_level', 1),
                    staff_position=form.cleaned_data.get('staff_position'),
                    staff_level=form.cleaned_data.get('staff_level'),
                    regional_office=form.cleaned_data.get('regional_office'),
                    area_office=form.cleaned_data.get('area_office'),
                    service_centre=form.cleaned_data.get('service_centre')
                )
            else:
                new_user = CompanyUser.objects.create_company_staff(
                    username=form.cleaned_data['username'],
                    email=email,
                    first_name=form.cleaned_data['first_name'],
                    last_name=form.cleaned_data['last_name'],
                    phone_number=phone_number,
                    staff_id_number=staff_id_number,
                    company=company_profile.company,
                    staff_position=form.cleaned_data.get('staff_position'),
                    staff_level=form.cleaned_data.get('staff_level'),
                    regional_office=form.cleaned_data.get('regional_office'),
                    area_office=form.cleaned_data.get('area_office'),
                    service_centre=form.cleaned_data.get('service_centre')
                )
            
            # Set the password
            new_user.set_password(form.cleaned_data['password'])
            new_user.save()
            
            # Also create a corresponding main User entry
            from authentications.models import User as MainUser
            main_user, _ = MainUser.objects.get_or_create(
                phone_number=phone_number,
                defaults={
                    'username': form.cleaned_data['username'],
                    'email': email,
                    'first_name': form.cleaned_data['first_name'],
                    'last_name': form.cleaned_data['last_name'],
                    'company': company_profile.company,
                    'staff_id_number': staff_id_number,
                    'is_active': True,
                    'is_staff': new_user.is_staff,
                    'is_fiiniix_employee': False,
                    'staff_position': form.cleaned_data.get('staff_position'),
                    'staff_level': form.cleaned_data.get('staff_level'),
                    'regional_office': form.cleaned_data.get('regional_office'),
                    'area_office': form.cleaned_data.get('area_office'),
                    'service_centre': form.cleaned_data.get('service_centre'),
                }
            )
            main_user.set_password(form.cleaned_data['password'])
            main_user.save()
            new_user.main_user = main_user
            new_user.save()
            
            messages.success(
                request,
                f"New {'admin' if is_admin else 'staff'} {new_user.get_full_name()} "
                f"({staff_id_number}) has been added to {company_profile.company.name}."
            )
            return redirect('authentications:manage-company-staff')
    else:
        # GET branch
        form = CompanyUserCreationForm(company=company_profile.company)

    return render(request, 'authentications/create_company_staff.html', {
        'form': form,
        'company': company_profile.company,
    })


@login_required
@login_required
def company_theme_settings(request):
    company_profile = _require_company_admin(request)
    if not company_profile:
        return redirect('relaysystem:home')

    company = company_profile.company
    theme, _ = CompanyTheme.objects.get_or_create(company=company)

    if request.method == 'POST' and request.POST.get('action') == 'reset':
        defaults = {
            'page_background': '#07111f',
            'page_background_alt': '#0b1220',
            'surface_background': '#0b1220',
            'card_background': '#0f172a',
            'header_background': '#111827',
            'border_color': 'rgba(148,163,184,.12)',
            'accent_color': '#0b5b6e',
            'text_color': '#e5eef8',
            'muted_text_color': '#94a3b8',
        }
        for key, value in defaults.items():
            setattr(theme, key, value)
        theme.company = company
        theme.save()
        messages.success(request, 'Theme settings restored to default.')
        return redirect('authentications:company-theme-settings')

    form = CompanyThemeForm(request.POST or None, instance=theme)
    if request.method == 'POST' and form.is_valid():
        theme = form.save(commit=False)
        theme.company = company
        theme.save()
        messages.success(request, 'Theme settings updated successfully.')
        return redirect('authentications:company-theme-settings')

    return render(request, 'authentications/company_theme_settings.html', {
        'company': company,
        'company_profile': company_profile,
        'form': form,
        'theme': theme,
    })


def company_admin_dashboard(request):
    """Dashboard for company admins"""
    user = request.user
    company_profile = get_user_company_profile(user)
    
    if not company_profile or not company_profile.is_admin:
        messages.error(request, 'Access denied.')
        return redirect('relaysystem:home')
    
    # Get statistics
    total_staff = CompanyUser.objects.filter(company=company_profile.company, is_admin=False).count()
    total_admins = CompanyUser.objects.filter(company=company_profile.company, is_admin=True).count()
    
    context = {
        'company_profile': company_profile,
        'total_staff': total_staff,
        'total_admins': total_admins,
        'company': company_profile.company,
        'admin_level': company_profile.admin_level
    }
    
    return render(request, 'authentications/company_admin_dashboard.html', context)

COMPANY_SETUP_CONFIG = {
    'regions': {'model': Region, 'title': 'Regions', 'fields': ['name', 'slug'], 'parent_field': None, 'parent_queryset': None},
    'area-offices': {'model': AreaOffice, 'title': 'Area Offices', 'fields': ['name', 'slug', 'region'], 'parent_field': 'region', 'parent_queryset': lambda company: Region.objects.filter(company=company)},
    'service-centres': {'model': ServiceCentre, 'title': 'Service Centres', 'fields': ['name', 'slug', 'areaOffice'], 'parent_field': 'areaOffice', 'parent_queryset': lambda company: AreaOffice.objects.filter(region__company=company)},
    '33kv-feeders': {'model': Feeder33KV, 'title': '33kV Feeders', 'fields': ['name', 'code', 'slug', 'region', 'area_office', 'source_station', 'is_active', 'notes'], 'parent_field': None, 'parent_queryset': None},
    'states': {'model': State, 'title': 'States', 'fields': ['country', 'state_choice'], 'parent_field': None, 'parent_queryset': None},
    'lgas': {'model': LGA, 'title': 'LGAs', 'fields': ['state', 'lga_choice'], 'parent_field': 'state', 'parent_queryset': lambda company: State.objects.filter(company=company)},
    'staff-levels': {'model': Level, 'title': 'Staff Levels', 'fields': ['name', 'slug'], 'parent_field': None, 'parent_queryset': None},
    'staff-positions': {'model': Position, 'title': 'Staff Positions', 'fields': ['name', 'slug'], 'parent_field': None, 'parent_queryset': None},
}

HARD_CODED_LOCATION_CATALOG = {
    'NG': {
        'name': 'Nigeria',
        'states': {
            'Abia': ['Aba North', 'Aba South', 'Arochukwu', 'Bende', 'Ikwuano', 'Isiala Ngwa North', 'Isiala Ngwa South', 'Umuahia North', 'Umuahia South'],
            'Adamawa': ['Demsa', 'Fufore', 'Girei', 'Gombi', 'Hong', 'Mubi North', 'Mubi South', 'Numan', 'Yola North', 'Yola South'],
            'Akwa Ibom': ['Abak', 'Eket', 'Etinan', 'Ikot Ekpene', 'Itu', 'Oron', 'Uyo'],
            'Anambra': ['Aguata', 'Awka North', 'Awka South', 'Nnewi North', 'Nnewi South', 'Onitsha North', 'Onitsha South'],
            'Bauchi': ['Bauchi', 'Darazo', 'Katagum', 'Misau', 'Ningi', 'Tafawa Balewa', 'Toro'],
            'Bayelsa': ['Brass', 'Ekeremor', 'Kolokuma/Opokuma', 'Nembe', 'Ogbia', 'Sagbama', 'Yenagoa'],
            'Benue': ['Gboko', 'Guma', 'Katsina-Ala', 'Konshisha', 'Makurdi', 'Otukpo', 'Vandeikya'],
            'Borno': ['Bama', 'Biu', 'Dikwa', 'Gwoza', 'Jere', 'Maiduguri', 'Monguno'],
            'Cross River': ['Akamkpa', 'Calabar Municipal', 'Calabar South', 'Ikom', 'Obudu', 'Ogoja', 'Yakurr'],
            'Delta': ['Aniocha North', 'Ethiope East', 'Ika North East', 'Isoko North', 'Sapele', 'Ughelli North', 'Warri South'],
            'Ebonyi': ['Abakaliki', 'Afikpo North', 'Ezza North', 'Ezza South', 'Ikwo', 'Ishielu', 'Ohaukwu'],
            'Edo': ['Akoko-Edo', 'Egor', 'Esan Central', 'Esan West', 'Oredo', 'Orhionmwon', 'Uhunmwonde'],
            'Ekiti': ['Ado Ekiti', 'Ekiti East', 'Ekiti South-West', 'Ekiti West', 'Ikere', 'Ikole', 'Irepodun/Ifelodun'],
            'Enugu': ['Enugu East', 'Enugu North', 'Enugu South', 'Nsukka', 'Oji River', 'Udi', 'Uzo-Uwani'],
            'FCT': ['Abaji', 'Bwari', 'Gwagwalada', 'Kuje', 'Kwali', 'Municipal Area Council'],
            'Gombe': ['Akko', 'Balanga', 'Billiri', 'Dukku', 'Gombe', 'Kaltungo', 'Yamaltu/Deba'],
            'Imo': ['Aboh Mbaise', 'Ahiazu Mbaise', 'Ideato North', 'Ikeduru', 'Mbaitoli', 'Orlu', 'Owerri Municipal'],
            'Jigawa': ['Birnin Kudu', 'Dutse', 'Gumel', 'Hadejia', 'Kazaure', 'Ringim', 'Sule Tankarkar'],
            'Kaduna': ['Chikun', 'Igabi', 'Jema\'a', 'Kaduna North', 'Kaduna South', 'Kafanchan', 'Zaria'],
            'Kano': ['Dala', 'Fagge', 'Gwale', 'Kano Municipal', 'Nassarawa', 'Tarauni', 'Ungogo'],
            'Katsina': ['Bakori', 'Daura', 'Dutsin-Ma', 'Funtua', 'Kankia', 'Katsina', 'Malumfashi'],
            'Kebbi': ['Argungu', 'Bagudo', 'Birnin Kebbi', 'Bunza', 'Jega', 'Koko/Besse', 'Yauri'],
            'Kogi': ['Ankpa', 'Dekina', 'Idah', 'Kabba/Bunu', 'Lokoja', 'Okene', 'Yagba East'],
            'Kwara': ['Asa', 'Baruten', 'Edu', 'Ifelodun', 'Ilorin East', 'Ilorin South', 'Ilorin West'],
            'Lagos': ['Agege', 'Ajeromi-Ifelodun', 'Alimosho', 'Amuwo-Odofin', 'Apapa', 'Eti-Osa', 'Ikeja', 'Ikorodu', 'Kosofe', 'Lagos Island', 'Lagos Mainland', 'Mushin', 'Ojo', 'Oshodi-Isolo', 'Surulere'],
            'Nasarawa': ['Akwanga', 'Doma', 'Karu', 'Keana', 'Keffi', 'Lafia', 'Nasarawa'],
            'Niger': ['Agaie', 'Bida', 'Chanchaga', 'Kontagora', 'Lapai', 'Minna', 'Suleja'],
            'Ogun': ['Abeokuta North', 'Abeokuta South', 'Ado-Odo/Ota', 'Ewekoro', 'Ijebu Ode', 'Obafemi Owode', 'Sagamu'],
            'Ondo': ['Akure North', 'Akure South', 'Idanre', 'Ilaje', 'Okitipupa', 'Ondo East', 'Ondo West'],
            'Osun': ['Atakunmosa West', 'Ede North', 'Ejigbo', 'Ife Central', 'Ilesa East', 'Irepodun', 'Osogbo'],
            'Oyo': ['Afijio', 'Akinyele', 'Egbeda', 'Ibadan North', 'Ibadan South-West', 'Ibarapa Central', 'Ogbomosho North', 'Oyo East'],
            'Plateau': ['Barkin Ladi', 'Bassa', 'Jos East', 'Jos North', 'Jos South', 'Mangu', 'Pankshin'],
            'Rivers': ['Bonny', 'Eleme', 'Etche', 'Ikwerre', 'Obio/Akpor', 'Okrika', 'Port Harcourt'],
            'Sokoto': ['Binji', 'Bodinga', 'Dange Shuni', 'Gwadabawa', 'Illela', 'Sokoto North', 'Sokoto South'],
            'Taraba': ['Bali', 'Gashaka', 'Ibi', 'Jalingo', 'Karim Lamido', 'Takum', 'Wukari'],
            'Yobe': ['Damaturu', 'Fika', 'Geidam', 'Gujba', 'Nguru', 'Potiskum', 'Yunusari'],
            'Zamfara': ['Anka', 'Bungudu', 'Gusau', 'Kaura Namoda', 'Maradun', 'Talata Mafara', 'Zurmi'],
        },
    },
    'GH': {
        'name': 'Ghana',
        'states': {
            'Ashanti': ['Kumasi Metropolitan', 'Obuasi Municipal', 'Ejisu Municipal'],
            'Greater Accra': ['Accra Metropolitan', 'Tema Metropolitan', 'Ga East Municipal'],
            'Northern': ['Tamale Metropolitan', 'Sagnarigu Municipal', 'Yendi Municipal'],
        },
    },
    'ZA': {
        'name': 'South Africa',
        'states': {
            'Gauteng': ['City of Johannesburg', 'City of Tshwane', 'Ekurhuleni'],
            'KwaZulu-Natal': ['eThekwini', 'Msunduzi', 'uMhlathuze'],
            'Western Cape': ['City of Cape Town', 'Drakenstein', 'Stellenbosch'],
        },
    },
    'ML': {
        'name': 'Mali',
        'states': {
            'Kayes': ['Bafoulabé', 'Diéma', 'Kita', 'Kéniéba', 'Kayes', 'Nioro du Sahel', 'Yélimané'],
            'Koulikoro': ['Banamba', 'Dioïla', 'Kangaba', 'Kati', 'Kolokani', 'Koulikoro', 'Nara'],
            'Sikasso': ['Bougouni', 'Kadiolo', 'Kolondiéba', 'Koutiala', 'Sikasso', 'Yanfolila', 'Yorosso'],
            'Ségou': ['Barouéli', 'Bla', 'Macina', 'Niono', 'San', 'Ségou', 'Tominian'],
            'Mopti': ['Bandiagara', 'Bankass', 'Djenné', 'Douentza', 'Koro', 'Mopti', 'Ténenkou', 'Youwarou'],
            'Tombouctou': ['Diré', 'Goundam', 'Gourma-Rharous', 'Niafunké', 'Tombouctou'],
            'Gao': ['Ansongo', 'Bourem', 'Gao', 'Ménaka'],
            'Kidal': ['Abeïbara', 'Kidal', 'Tin-Essako', 'Tessalit'],
            'Bamako': ['Commune I', 'Commune II', 'Commune III', 'Commune IV', 'Commune V', 'Commune VI'],
        },
    },
}


def _location_country_choices():
    return [(code, data['name']) for code, data in HARD_CODED_LOCATION_CATALOG.items()]


def _location_state_choices(country_code=None):
    countries = [country_code] if country_code in HARD_CODED_LOCATION_CATALOG else HARD_CODED_LOCATION_CATALOG.keys()
    choices = []
    for code in countries:
        country = HARD_CODED_LOCATION_CATALOG[code]
        for state_name in country['states'].keys():
            choices.append((state_name, state_name))
    return choices


def _location_lga_choices(state_name=None):
    choices = []
    for country in HARD_CODED_LOCATION_CATALOG.values():
        for candidate_state, lgas in country['states'].items():
            if state_name and candidate_state != state_name:
                continue
            for lga_name in lgas:
                choices.append((lga_name, lga_name))
    return choices


def _country_code_for_state(state_name):
    for code, country in HARD_CODED_LOCATION_CATALOG.items():
        if state_name in country['states']:
            return code
    return next(iter(HARD_CODED_LOCATION_CATALOG))


def _lgas_for_state(state_name):
    for country in HARD_CODED_LOCATION_CATALOG.values():
        if state_name in country['states']:
            return country['states'][state_name]
    return []


def _location_catalog_context(setup_type):
    if setup_type not in ('states', 'lgas'):
        return {}
    return {'location_catalog': HARD_CODED_LOCATION_CATALOG}

def _feeder_region_area_map(company):
    region_map = {}
    for region in Region.objects.filter(company=company).order_by('name'):
        region_map[str(region.id)] = [
            {'id': str(area.id), 'name': area.name}
            for area in AreaOffice.objects.filter(region=region).order_by('name')
        ]
    return {'feeder_region_area_map': region_map}



def _resolve_feeder_region(company, value):
    token = str(value or '').strip()
    if not token:
        return None
    if token.isdigit():
        return Region.objects.filter(company=company, pk=token).first()
    label = token.split(' (', 1)[0].strip()
    return Region.objects.filter(company=company, name__iexact=label).first()


def _resolve_feeder_area_office(company, value):
    token = str(value or '').strip()
    if not token:
        return None
    if token.isdigit():
        return AreaOffice.objects.filter(region__company=company, pk=token).first()
    label = token.split(' (', 1)[0].strip()
    return AreaOffice.objects.filter(region__company=company, name__iexact=label).first()
def _company_setup_config_or_404(setup_type):
    config = COMPANY_SETUP_CONFIG.get(setup_type)
    if not config:
        raise Http404('Company setup section not found.')
    return config


def _company_setup_queryset(config, company):
    model = config['model']
    if model in (Region, Level, Position, State, Feeder33KV):
        return model.objects.filter(company=company)
    if model is AreaOffice:
        return model.objects.filter(region__company=company)
    if model is ServiceCentre:
        return model.objects.filter(areaOffice__region__company=company)
    if model is LGA:
        return model.objects.filter(company=company)
    return model.objects.none()

def _company_setup_duplicate_queryset(model, company, name):
    name = (name or '').strip()
    if not name:
        return model.objects.none()
    if model is Region:
        return Region.objects.filter(company=company, name__iexact=name)
    if model is AreaOffice:
        return AreaOffice.objects.filter(region__company=company, name__iexact=name)
    if model is ServiceCentre:
        return ServiceCentre.objects.filter(areaOffice__region__company=company, name__iexact=name)
    if model is State:
        return State.objects.filter(company=company, stateName__iexact=name)
    if model is LGA:
        return LGA.objects.filter(company=company, localGovName__iexact=name)
    if model is Level:
        return Level.objects.filter(company=company, name__iexact=name)
    if model is Position:
        return Position.objects.filter(company=company, name__iexact=name)
    return model.objects.none()


def _company_setup_duplicate_exists(model, company, name, instance=None):
    qs = _company_setup_duplicate_queryset(model, company, name)
    if instance and instance.pk:
        qs = qs.exclude(pk=instance.pk)
    return qs.exists()


def _company_setup_unique_error(title):
    return f'This {title.lower()} entry already exists for this company.'


def _company_setup_slug(company, name):
    return f'{company.pk}-{slugify(name)}'

def _company_setup_form_class(config, company):
    model = config['model']

    if model is State:
        class CompanyStateForm(forms.Form):
            country = forms.ChoiceField(
                choices=_location_country_choices(),
                widget=forms.Select(attrs={'class': 'form-control'}),
            )
            state_choice = forms.ChoiceField(
                label='State',
                choices=[],
                widget=forms.Select(attrs={'class': 'form-control'}),
            )

            def __init__(self, *args, instance=None, **kwargs):
                self.instance = instance
                initial = kwargs.pop('initial', {}) or {}
                if instance:
                    initial['country'] = _country_code_for_state(instance.stateName)
                    initial['state_choice'] = instance.stateName
                super().__init__(*args, initial=initial, **kwargs)
                country_code = self.data.get('country') if self.is_bound else self.initial.get('country')
                country_code = country_code or next(iter(HARD_CODED_LOCATION_CATALOG))
                self.fields['state_choice'].choices = _location_state_choices(country_code)

            def clean_state_choice(self):
                country_code = self.cleaned_data.get('country')
                state_name = self.cleaned_data['state_choice']
                valid_states = dict(_location_state_choices(country_code))
                if state_name not in valid_states:
                    raise forms.ValidationError('Select a state under the selected country.')
                if _company_setup_duplicate_exists(State, company, state_name, self.instance):
                    raise forms.ValidationError(_company_setup_unique_error('State'))
                return state_name

            def save(self, commit=True):
                country_code = self.cleaned_data['country']
                state_name = self.cleaned_data['state_choice']
                obj = self.instance or State(company=company)
                obj.company = company
                obj.stateName = state_name
                obj.slug = f'{company.pk}-{country_code.lower()}-{slugify(state_name)}'
                if commit:
                    obj.save()
                return obj

        return CompanyStateForm

    if model is LGA:
        class CompanyLGAForm(forms.Form):
            state = forms.ModelChoiceField(
                queryset=State.objects.filter(company=company),
                label='Company state',
                widget=forms.Select(attrs={'class': 'form-control'}),
            )
            lga_choice = forms.ChoiceField(
                label='LGA',
                choices=[],
                widget=forms.Select(attrs={'class': 'form-control'}),
            )

            def __init__(self, *args, instance=None, **kwargs):
                self.instance = instance
                initial = kwargs.pop('initial', {}) or {}
                if instance:
                    initial['state'] = instance.state
                    initial['lga_choice'] = instance.localGovName
                super().__init__(*args, initial=initial, **kwargs)
                state_obj = None
                state_id = self.data.get('state') if self.is_bound else self.initial.get('state')
                if state_id:
                    try:
                        state_obj = State.objects.get(pk=state_id.pk if hasattr(state_id, 'pk') else state_id, company=company)
                    except (State.DoesNotExist, ValueError, TypeError):
                        state_obj = None
                self.fields['lga_choice'].choices = _location_lga_choices(state_obj.stateName if state_obj else None)

            def clean(self):
                cleaned_data = super().clean()
                state = cleaned_data.get('state')
                lga_name = cleaned_data.get('lga_choice')
                if state and lga_name and lga_name not in _lgas_for_state(state.stateName):
                    self.add_error('lga_choice', 'Select an LGA under the selected company state.')
                if lga_name and _company_setup_duplicate_exists(LGA, company, lga_name, self.instance):
                    self.add_error('lga_choice', _company_setup_unique_error('LGA'))
                return cleaned_data

            def save(self, commit=True):
                state = self.cleaned_data['state']
                lga_name = self.cleaned_data['lga_choice']
                obj = self.instance or LGA(company=company)
                obj.company = company
                obj.state = state
                obj.localGovName = lga_name
                obj.slug = f'{state.slug}-{slugify(lga_name)}'
                if commit:
                    obj.save()
                return obj

        return CompanyLGAForm
    form_fields = config['fields']
    parent_field = config.get('parent_field')
    widget_overrides = {}
    for field in form_fields:
        if field == parent_field:
            continue
        if config['model'] is Feeder33KV and field in {'region', 'area_office'}:
            continue
        widget_overrides[field] = forms.TextInput(attrs={'class': 'form-control'})
    base_form = forms.modelform_factory(config['model'], fields=form_fields, widgets=widget_overrides)

    class CompanySetupForm(base_form):
        def __init__(self, *args, **kwargs):
            super().__init__(*args, **kwargs)
            for field_name, field in self.fields.items():
                field.widget.attrs.setdefault('class', 'form-control')
            parent_queryset = config.get('parent_queryset')
            if parent_field and parent_queryset and parent_field in self.fields:
                self.fields[parent_field].queryset = parent_queryset(company)
            if config['model'] is Feeder33KV:
                self.fields['region'].queryset = Region.objects.filter(company=company)
                self.fields['region'].empty_label = 'Select region'
                self.fields['area_office'].queryset = AreaOffice.objects.filter(region__company=company)
                self.fields['area_office'].empty_label = 'Select area office'
                if self.is_bound:
                    region_value = self.data.get('region')
                    region_obj = _resolve_feeder_region(company, region_value)
                    if region_obj:
                        self.fields['region'].initial = region_obj.pk
                        self.fields['area_office'].queryset = AreaOffice.objects.filter(region=region_obj, region__company=company)
                        area_value = self.data.get('area_office')
                        area_obj = _resolve_feeder_area_office(company, area_value)
                        if area_obj:
                            self.fields['area_office'].initial = area_obj.pk
                elif getattr(self.instance, 'region_id', None):
                    self.fields['area_office'].queryset = AreaOffice.objects.filter(region=self.instance.region, region__company=company)

        def clean(self):
            cleaned_data = super().clean()
            name = cleaned_data.get('name')
            if name and _company_setup_duplicate_exists(config['model'], company, name, self.instance):
                self.add_error('name', _company_setup_unique_error(config['title']))
            if config['model'] is Feeder33KV:
                region = cleaned_data.get('region') or _resolve_feeder_region(company, self.data.get('region'))
                area_office = cleaned_data.get('area_office') or _resolve_feeder_area_office(company, self.data.get('area_office'))
                if region and region.company_id != company.id:
                    self.add_error('region', 'Select a valid choice. That choice is not one of the available choices.')
                if area_office:
                    if area_office.region.company_id != company.id:
                        self.add_error('area_office', 'Select a valid choice. That choice is not one of the available choices.')
                    elif region and area_office.region_id != region.id:
                        self.add_error('area_office', 'Select a valid area office under the chosen region.')
                if region:
                    cleaned_data['region'] = region
                if area_office:
                    cleaned_data['area_office'] = area_office
            return cleaned_data

        def save(self, commit=True):
            obj = super().save(commit=False)
            if hasattr(obj, 'company_id'):
                obj.company = company
            if hasattr(obj, 'slug') and hasattr(obj, 'name'):
                obj.slug = _company_setup_slug(company, obj.name)
            if commit:
                obj.save()
            return obj
    return CompanySetupForm

def _require_company_admin(request):
    company_profile = get_user_company_profile(request.user)
    if not company_profile or not company_profile.is_admin:
        messages.error(request, 'Only company admins can manage company setup.')
        return None
    return company_profile


@login_required
def company_setup_list(request, setup_type):
    company_profile = _require_company_admin(request)
    if not company_profile:
        return redirect('relaysystem:home')
    config = _company_setup_config_or_404(setup_type)
    company = company_profile.company
    objects = _company_setup_queryset(config, company).order_by('id')
    return render(request, 'authentications/company_setup_list.html', {'setup_type': setup_type, 'title': config['title'], 'objects': objects, 'company': company})


@login_required
def company_setup_create(request, setup_type):
    company_profile = _require_company_admin(request)
    if not company_profile:
        return redirect('relaysystem:home')
    config = _company_setup_config_or_404(setup_type)
    company = company_profile.company
    form_class = _company_setup_form_class(config, company)
    form = form_class(request.POST or None)
    if request.method == 'POST' and form.is_valid():
        form.save()
        messages.success(request, f'{config["title"]} entry created successfully.')
        return redirect('authentications:company-setup-list', setup_type=setup_type)
    context = {'setup_type': setup_type, 'title': config['title'], 'form': form, 'company': company, 'action_label': 'Create'}
    context.update(_location_catalog_context(setup_type))
    if setup_type == '33kv-feeders':
        context.update(_feeder_region_area_map(company))
    return render(request, 'authentications/company_setup_form.html', context)


@login_required
def company_setup_edit(request, setup_type, object_id):
    company_profile = _require_company_admin(request)
    if not company_profile:
        return redirect('relaysystem:home')
    config = _company_setup_config_or_404(setup_type)
    company = company_profile.company
    obj = get_object_or_404(_company_setup_queryset(config, company), id=object_id)
    form_class = _company_setup_form_class(config, company)
    form = form_class(request.POST or None, instance=obj)
    if request.method == 'POST' and form.is_valid():
        form.save()
        messages.success(request, f'{config["title"]} entry updated successfully.')
        return redirect('authentications:company-setup-list', setup_type=setup_type)
    context = {'setup_type': setup_type, 'title': config['title'], 'form': form, 'company': company, 'action_label': 'Update'}
    context.update(_location_catalog_context(setup_type))
    if setup_type == '33kv-feeders':
        context.update(_feeder_region_area_map(company))
    return render(request, 'authentications/company_setup_form.html', context)


@login_required
def company_setup_delete(request, setup_type, object_id):
    company_profile = _require_company_admin(request)
    if not company_profile:
        return redirect('relaysystem:home')
    config = _company_setup_config_or_404(setup_type)
    company = company_profile.company
    obj = get_object_or_404(_company_setup_queryset(config, company), id=object_id)
    if request.method == 'POST':
        obj.delete()
        messages.success(request, f'{config["title"]} entry deleted successfully.')
        return redirect('authentications:company-setup-list', setup_type=setup_type)
    return render(request, 'authentications/company_setup_confirm_delete.html', {'setup_type': setup_type, 'title': config['title'], 'object': obj, 'company': company})


















