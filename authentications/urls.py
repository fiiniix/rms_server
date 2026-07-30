from django.urls import path
from .views import *
from .fiiniix_views import *

app_name = 'authentications'

urlpatterns = [
    # ================================
    # PROFILE URLS
    # ================================
    path('profile/', profile, name='profile'),
    path('profile-view/<slug:slug>/', profile_view, name='profileview'),
    path('edit-profile/', profile_edit, name='edit-profile'),
    
    # ================================
    # AUTHENTICATION URLS
    # ================================
    path('login/', UserLoginView.as_view(), name='userlogin'),
    path('domain-login/<str:token>/', domain_login, name='domain-login'),
    path('logout/', user_logout, name='logout'),
    path('select-company/', SelectCompany.as_view(), name='select-company'),
    path('register/', Register.as_view(), name='register'),
    
    # ================================
    # API URLS
    # ================================
    path('api-login/', APILoginView.as_view(), name='api-login'),
    path('api-logout/', api_user_logout, name='api-logout'),
    path('api/check-unread/', check_unread_notifications, name='check-unread'),
    path('api/get-unread/', get_unread_notifications, name='get-unread'),
    
    # ================================
    # USER API URLS (Main User model)
    # ================================
    path('userapi/', UserAPIView.as_view(), name='userapi'),
    path('userapi/<int:id>/', UserAPIView.as_view(), name='userapi-detail'),
    
    # ================================
    # COMPANY USER API URLS
    # ================================
    path('company-user-api/', CompanyUserAPIView.as_view(), name='company-user-api'),
    path('company-user-api/<int:id>/', CompanyUserAPIView.as_view(), name='company-user-api-detail'),
    
    # ================================
    # NOTIFICATION URLS
    # ================================
    path('notificate/', notify_alert, name='notificate'),
    path('notification/', message, name='notification'),
    path('notify-detail/<slug:slug>/', message_summary, name='notify-detail'),
    
    # ================================
    # COMPANY MANAGEMENT URLS (Fiiniix Staff)
    # ================================
    path('register-company/', register_company, name='register-company'),
    path('fiiniix/register-staff/', fiiniix_register_staff, name='fiiniix-register-staff'),
    path('register-staff/', register_staff_admin, name='register-staff'),
    path('fiiniix/staff/request/', fiiniix_staff_request, name='fiiniix-staff-request'),
    path('fiiniix/staff/pending/', fiiniix_pending_staff, name='fiiniix-pending-staff'),
    path('fiiniix/staff/<int:user_id>/approve/', fiiniix_approve_staff, name='fiiniix-approve-staff'),
    path('fiiniix/staff/<int:user_id>/reject/', fiiniix_reject_staff, name='fiiniix-reject-staff'),
    path('fiiniix/register-company/', fiiniix_register_company, name='fiiniix-register-company'),
    path('fiiniix/manage-companies/', fiiniix_manage_companies, name='fiiniix-manage-companies'),
    path('fiiniix/company-detail/<int:company_id>/', fiiniix_company_detail, name='fiiniix-company-detail'),
    path('fiiniix/edit-company/<int:company_id>/', fiiniix_edit_company, name='fiiniix-edit-company'),
    path('fiiniix/delete-company/<int:company_id>/', fiiniix_delete_company, name='fiiniix-delete-company'),
    path('fiiniix/clear-company-station-data/<int:company_id>/', fiiniix_clear_company_station_data, name='fiiniix-clear-company-station-data'),
    path('fiiniix/company-users/<int:company_id>/', fiiniix_company_users, name='fiiniix-company-users'),
    path('fiiniix/company-admin/<int:company_id>/create/', fiiniix_create_company_admin, name='fiiniix-create-company-admin'),
    path('fiiniix/toggle-company-status/<int:company_id>/', fiiniix_toggle_company_status, name='fiiniix-toggle-company-status'),
    
    # ================================
    # COMPANY STAFF MANAGEMENT URLS (Company Admins)
    # ================================
    path('manage-company-staff/', manage_company_staff, name='manage-company-staff'),
    path('create-company-staff/', create_company_staff, name='create-company-staff'),
    path('edit-company-staff/<int:staff_id>/', edit_company_staff, name='edit-company-staff'),
    path('company-admin-dashboard/', company_admin_dashboard, name='company-admin-dashboard'),
    path('company-theme-settings/', company_theme_settings, name='company-theme-settings'),
    path('company-setup/<str:setup_type>/', company_setup_list, name='company-setup-list'),
    path('company-setup/<str:setup_type>/create/', company_setup_create, name='company-setup-create'),
    path('company-setup/<str:setup_type>/<int:object_id>/edit/', company_setup_edit, name='company-setup-edit'),
    path('company-setup/<str:setup_type>/<int:object_id>/delete/', company_setup_delete, name='company-setup-delete'),
    
    # ================================
    # VALIDATION URLS (AJAX)
    # ================================
    path('validate-username/', UsernamevalidationView.as_view(), name='validate-username'),
    path('validate-email/', EmailvalidationView.as_view(), name='validate-email'),
]


