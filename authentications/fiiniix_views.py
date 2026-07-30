from django.contrib.auth.decorators import user_passes_test, login_required
from django.shortcuts import render, redirect, get_object_or_404
from django.contrib import messages
from django.db import transaction
from django.db.models import Count, Q
from .admin_forms import CompanyRegistrationForm, FiiniixStaffRegistrationForm
from .forms import CompanyUserCreationForm
from relaySystem.models import Company, Relay, RelayData, RelayEvent, RelayFaultRecord, RelayCommand, DesktopActivity
from .models import User, CompanyUser, Notification

MAX_COMPANY_PROFILE_ADMINS = 3

def company_main_users(company):
    """Main User rows for a company that are not linked CompanyUser logins."""
    return User.objects.filter(company=company, company_profile__isnull=True)


def company_profile_users(company):
    """Company admins and staff registered under this company."""
    return CompanyUser.objects.filter(company=company)


def company_people_count(company):
    """Count real people under a company without double-counting linked login rows."""
    return company_profile_users(company).count() + company_main_users(company).count()


def is_fiiniix_staff(user):
    """Check if user is Fiiniix staff member"""
    return (
        user.is_authenticated
        and user.is_active
        and (
            user.is_superuser 
            or (user.is_staff and user.email.lower().endswith('@fiiniix.com')) 
            or user.is_fiiniix_employee
        )
    )



def is_fiiniix_staff_admin(user):
    """Only superusers or active Fiiniix admin staff can approve owner-staff requests."""
    return (
        user.is_authenticated
        and user.is_active
        and (
            user.is_superuser
            or (user.is_staff and (user.is_fiiniix_employee or user.email.lower().endswith('@fiiniix.com')))
        )
    )


def is_fiiniix_superuser(user):
    """Only the Fiiniix Django superuser can perform destructive company data resets."""
    return user.is_authenticated and user.is_active and user.is_superuser


def company_station_data_counts(company):
    """Return monitoring data counts for a company without deleting setup records."""
    relays = Relay.objects.filter(company=company)
    desktop_filter = Q(relay__company=company) | Q(operator__company=company)
    return {
        'relay_count': relays.count(),
        'reading_count': RelayData.objects.filter(relay__company=company).count(),
        'event_count': RelayEvent.objects.filter(relay__company=company).count(),
        'fault_count': RelayFaultRecord.objects.filter(relay__company=company).count(),
        'command_count': RelayCommand.objects.filter(relay__company=company).count(),
        'desktop_activity_count': DesktopActivity.objects.filter(desktop_filter).distinct().count(),
        'notification_count': Notification.objects.filter(company=company).count(),
    }


def delete_queryset_in_batches(queryset, batch_size=500):
    """Delete large querysets without exceeding SQLite's SQL variable limit."""
    deleted_total = 0
    model = queryset.model
    while True:
        ids = list(queryset.order_by('pk').values_list('pk', flat=True)[:batch_size])
        if not ids:
            return deleted_total
        deleted_total += model.objects.filter(pk__in=ids).delete()[0]


def fiiniix_staff_request(request):
    """Public request page for Fiiniix owner staff registration."""
    if request.user.is_authenticated:
        return redirect('relaysystem:home')

    if request.method == 'POST':
        form = FiiniixStaffRegistrationForm(request.POST)
        if form.is_valid():
            staff = form.save(commit=False)
            staff.company = None
            staff.is_fiiniix_employee = True
            staff.is_staff = True
            staff.is_active = False
            staff.save()
            messages.success(
                request,
                'Your Fiiniix staff registration has been submitted. A superuser or admin staff must approve it before you can login.'
            )
            return redirect('authentications:userlogin')
        messages.error(request, 'Please correct the errors below.')
    else:
        form = FiiniixStaffRegistrationForm()

    return render(request, 'authentications/fiiniix_staff_request.html', {'form': form})


@user_passes_test(is_fiiniix_staff_admin)
def fiiniix_pending_staff(request):
    """List inactive Fiiniix owner-staff registrations awaiting approval."""
    pending_staff = User.objects.filter(
        company__isnull=True,
        is_fiiniix_employee=True,
        is_active=False,
    ).order_by('-created_at')

    return render(request, 'authentications/fiiniix_pending_staff.html', {'pending_staff': pending_staff})


@user_passes_test(is_fiiniix_staff_admin)
def fiiniix_approve_staff(request, user_id):
    """Approve a pending Fiiniix owner-staff registration."""
    staff = get_object_or_404(
        User,
        id=user_id,
        company__isnull=True,
        is_fiiniix_employee=True,
        is_active=False,
    )

    if request.method != 'POST':
        return redirect('authentications:fiiniix-pending-staff')

    staff.is_active = True
    staff.is_staff = True
    staff.save(update_fields=['is_active', 'is_staff'])
    messages.success(request, f'Fiiniix staff "{staff.get_full_name()}" has been approved.')
    return redirect('authentications:fiiniix-pending-staff')


@user_passes_test(is_fiiniix_staff_admin)
def fiiniix_reject_staff(request, user_id):
    """Reject and remove a pending Fiiniix owner-staff registration."""
    staff = get_object_or_404(
        User,
        id=user_id,
        company__isnull=True,
        is_fiiniix_employee=True,
        is_active=False,
    )

    if request.method != 'POST':
        return redirect('authentications:fiiniix-pending-staff')

    staff_name = staff.get_full_name()
    staff.delete()
    messages.success(request, f'Fiiniix staff request for "{staff_name}" has been rejected.')
    return redirect('authentications:fiiniix-pending-staff')

def register_staff_admin(request):
    """View for admin Fiiniix staff to register"""
    if request.method == 'POST':
        form = FiiniixStaffRegistrationForm(request.POST)
        if form.is_valid():
            staff = form.save()
            messages.success(request, f'Fiiniix staff "{staff.get_full_name()}" registered successfully!')
            return redirect('authentications:fiiniix-manage-companies')
        messages.error(request, 'Please correct the errors below.')
    else:
        form = FiiniixStaffRegistrationForm()

    return render(request, 'authentications/register_fiiniix_admin.html', {'form': form})

@user_passes_test(is_fiiniix_staff)
def fiiniix_register_staff(request):
    """View for Fiiniix staff to register another Fiiniix staff member"""
    if request.method == 'POST':
        form = FiiniixStaffRegistrationForm(request.POST)
        if form.is_valid():
            staff = form.save()
            messages.success(request, f'Fiiniix staff "{staff.get_full_name()}" registered successfully!')
            return redirect('authentications:fiiniix-manage-companies')
        messages.error(request, 'Please correct the errors below.')
    else:
        form = FiiniixStaffRegistrationForm()

    return render(request, 'authentications/fiiniix_register_staff.html', {'form': form})


@user_passes_test(is_fiiniix_staff)
def fiiniix_register_company(request):
    """View for Fiiniix staff to register a new company."""
    if request.method == 'POST':
        form = CompanyRegistrationForm(request.POST, request.FILES)
        if form.is_valid():
            company = form.save()
            messages.success(
                request,
                f'Company "{company.name}" registered successfully. Create up to {MAX_COMPANY_PROFILE_ADMINS} profile admins for this company.'
            )
            return redirect('authentications:fiiniix-create-company-admin', company_id=company.id)
        messages.error(request, 'Please correct the errors below.')
    else:
        form = CompanyRegistrationForm()

    return render(request, 'authentications/fiiniix_register_company.html', {'form': form})

@user_passes_test(is_fiiniix_staff)
def fiiniix_create_company_admin(request, company_id):
    """Create one of the first three profile admins for a subscribed company."""
    company = get_object_or_404(Company, id=company_id)
    admin_count = CompanyUser.objects.filter(company=company, is_admin=True).count()
    admin_slots_remaining = max(MAX_COMPANY_PROFILE_ADMINS - admin_count, 0)
    context = {
        'company': company,
        'admin_count': admin_count,
        'admin_slots_remaining': admin_slots_remaining,
        'max_profile_admins': MAX_COMPANY_PROFILE_ADMINS,
    }

    if admin_count >= MAX_COMPANY_PROFILE_ADMINS:
        messages.info(request, f'{company.name} already has {MAX_COMPANY_PROFILE_ADMINS} company profile admins.')
        return redirect('authentications:fiiniix-company-users', company_id=company.id)

    if request.method == 'POST':
        form = CompanyUserCreationForm(request.POST, company=company)
        context['form'] = form
        if form.is_valid():
            phone_number = form.cleaned_data['phone_number']
            email = form.cleaned_data['email']
            staff_id_number = form.cleaned_data['staff_id_number']

            if CompanyUser.objects.filter(phone_number=phone_number).exists() or User.objects.filter(phone_number=phone_number).exists():
                messages.error(request, 'Phone number already registered.')
                return render(request, 'authentications/fiiniix_create_company_admin.html', context)

            if CompanyUser.objects.filter(email=email).exists() or User.objects.filter(email=email).exists():
                messages.error(request, 'Email already registered.')
                return render(request, 'authentications/fiiniix_create_company_admin.html', context)

            if CompanyUser.objects.filter(company=company, staff_id_number=staff_id_number).exists() or User.objects.filter(company=company, staff_id_number=staff_id_number).exists():
                messages.error(request, 'Staff ID number already registered for this company.')
                return render(request, 'authentications/fiiniix_create_company_admin.html', context)

            admin_user = CompanyUser.objects.create_company_admin(
                username=form.cleaned_data['username'],
                email=email,
                first_name=form.cleaned_data['first_name'],
                last_name=form.cleaned_data['last_name'],
                phone_number=phone_number,
                staff_id_number=staff_id_number,
                company=company,
                admin_level=form.cleaned_data.get('admin_level') or 1,
                staff_position=form.cleaned_data.get('staff_position'),
                staff_level=form.cleaned_data.get('staff_level'),
                area_office=form.cleaned_data.get('area_office'),
                regional_office=form.cleaned_data.get('regional_office'),
                service_centre=form.cleaned_data.get('service_centre'),
                country='NG',
            )
            admin_user.set_password(form.cleaned_data['password'])
            admin_user.save()

            main_user, _ = User.objects.get_or_create(
                phone_number=phone_number,
                defaults={
                    'username': form.cleaned_data['username'],
                    'email': email,
                    'first_name': form.cleaned_data['first_name'],
                    'last_name': form.cleaned_data['last_name'],
                    'company': company,
                    'staff_id_number': staff_id_number,
                    'is_active': True,
                    'is_staff': True,
                    'is_fiiniix_employee': False,
                    'country': 'NG',
                    'staff_position': form.cleaned_data.get('staff_position'),
                    'staff_level': form.cleaned_data.get('staff_level'),
                    'area_office': form.cleaned_data.get('area_office'),
                    'regional_office': form.cleaned_data.get('regional_office'),
                    'service_centre': form.cleaned_data.get('service_centre'),
                }
            )
            main_user.set_password(form.cleaned_data['password'])
            main_user.is_active = True
            main_user.is_staff = True
            main_user.company = company
            main_user.save()

            admin_user.main_user = main_user
            admin_user.save(update_fields=['main_user'])

            remaining = max(MAX_COMPANY_PROFILE_ADMINS - admin_count - 1, 0)
            messages.success(
                request,
                f'Company admin "{admin_user.get_full_name()}" created for {company.name}. {remaining} admin slot(s) remaining.'
            )
            return redirect('authentications:fiiniix-company-users', company_id=company.id)

        messages.error(request, 'Please correct the errors below.')
    else:
        form = CompanyUserCreationForm(company=company, initial={'is_admin': True, 'admin_level': 1})
        context['form'] = form

    return render(request, 'authentications/fiiniix_create_company_admin.html', context)

@user_passes_test(is_fiiniix_staff)
def fiiniix_manage_companies(request):
    """View for Fiiniix staff to manage all companies"""
    companies = Company.objects.all().order_by('name')
    company_rows = []
    
    for company in companies:
        # Count users for this company from both User and CompanyUser models
        user_count = company_main_users(company).count()
        company_user_count = company_profile_users(company).count()
        admin_count = CompanyUser.objects.filter(company=company, is_admin=True).count()
        total_users = company_people_count(company)
        station_counts = company_station_data_counts(company)
        station_record_count = (
            station_counts['reading_count']
            + station_counts['event_count']
            + station_counts['fault_count']
            + station_counts['command_count']
            + station_counts['desktop_activity_count']
        )
        
        company_rows.append({
            'company': company,
            'user_count': total_users,
            'main_user_count': user_count,
            'company_user_count': company_user_count,
            'admin_count': admin_count,
            'admin_slots_remaining': max(MAX_COMPANY_PROFILE_ADMINS - admin_count, 0),
            'relay_count': station_counts['relay_count'],
            'station_record_count': station_record_count,
        })
    
    # Get statistics
    total_companies = companies.count()
    active_companies = companies.filter(is_active=True).count()
    total_users = sum(row['user_count'] for row in company_rows)
    
    return render(
        request,
        'authentications/fiiniix_manage_companies.html',
        {
            'company_rows': company_rows,
            'company_count': total_companies,
            'active_companies': active_companies,
            'total_users': total_users,
        }
    )


@user_passes_test(is_fiiniix_staff)
def fiiniix_company_detail(request, company_id):
    """View for Fiiniix staff to see detailed company information"""
    company = get_object_or_404(Company, id=company_id)
    
    # Get all users associated with this company
    main_users = company_main_users(company)
    company_users = company_profile_users(company)
    
    # Get counts by user type
    fiiniix_employees = main_users.filter(is_fiiniix_employee=True).count()
    external_users = main_users.filter(is_fiiniix_employee=False).count()
    company_admins = company_users.filter(is_admin=True).count()
    company_staff = company_users.filter(is_admin=False).count()
    
    # Get recent users (last 5 created)
    recent_main_users = main_users.order_by('-created_at')[:5]
    recent_company_users = company_users.order_by('-created_at')[:5]
    
    context = {
        'company': company,
        'main_users': main_users,
        'company_users': company_users,
        'fiiniix_employees': fiiniix_employees,
        'external_users': external_users,
        'company_admins': company_admins,
        'company_staff': company_staff,
        'total_users': company_people_count(company),
        'recent_main_users': recent_main_users,
        'recent_company_users': recent_company_users,
        'company_created_at': company.created_at if hasattr(company, 'created_at') else 'N/A',
    }
    
    return render(request, 'authentications/fiiniix_company_detail.html', context)


@user_passes_test(is_fiiniix_staff)
def fiiniix_edit_company(request, company_id):
    """View for Fiiniix staff to edit company details"""
    company = get_object_or_404(Company, id=company_id)
    
    if request.method == 'POST':
        form = CompanyRegistrationForm(request.POST, request.FILES, instance=company)
        if form.is_valid():
            form.save()
            messages.success(request, f'Company "{company.name}" updated successfully!')
            return redirect('authentications:fiiniix-manage-companies')
        else:
            messages.error(request, 'Please correct the errors below.')
    else:
        form = CompanyRegistrationForm(instance=company)
    
    return render(request, 'authentications/fiiniix_edit_company.html', {'form': form, 'company': company})


@user_passes_test(is_fiiniix_staff)
def fiiniix_delete_company(request, company_id):
    """View for Fiiniix staff to delete a company"""
    company = get_object_or_404(Company, id=company_id)
    
    if request.method == 'POST':
        company_name = company.name
        # Get counts before deletion for the message
        user_count = company_main_users(company).count()
        company_user_count = company_profile_users(company).count()
        admin_count = CompanyUser.objects.filter(company=company, is_admin=True).count()
        total_users = company_people_count(company)
        
        # Delete all associated users
        company_main_users(company).delete()
        company_profile_users(company).delete()
        
        # Delete the company
        company.delete()
        
        messages.success(
            request, 
            f'Company "{company_name}" has been deleted. {total_users} associated user(s) were also removed.'
        )
        return redirect('authentications:fiiniix-manage-companies')
    
    # Get counts for confirmation message
    user_count = company_main_users(company).count()
    company_user_count = company_profile_users(company).count()
    admin_count = CompanyUser.objects.filter(company=company, is_admin=True).count()
    total_users = company_people_count(company)
    
    context = {
        'company': company,
        'total_users': total_users,
        'user_count': user_count,
        'company_user_count': company_user_count,
            'admin_count': admin_count,
            'admin_slots_remaining': max(MAX_COMPANY_PROFILE_ADMINS - admin_count, 0),
    }
    
    return render(request, 'authentications/fiiniix_delete_company.html', context)


@user_passes_test(is_fiiniix_superuser)
def fiiniix_clear_company_station_data(request, company_id):
    """Clear monitoring records for one company while keeping setup, users, and relays."""
    company = get_object_or_404(Company, id=company_id)
    counts = company_station_data_counts(company)
    total_records = (
        counts['reading_count']
        + counts['event_count']
        + counts['fault_count']
        + counts['command_count']
        + counts['desktop_activity_count']
        + counts['notification_count']
    )

    if request.method == 'POST':
        confirm_text = request.POST.get('confirm_text', '').strip()
        expected_text = f'CLEAR {company.slug}'
        if confirm_text != expected_text:
            messages.error(request, f'Type {expected_text} exactly to clear station data for {company.name}.')
            return redirect('authentications:fiiniix-clear-company-station-data', company_id=company.id)

        with transaction.atomic():
            desktop_filter = Q(relay__company=company) | Q(operator__company=company)
            deleted = {
                'readings': RelayData.objects.filter(relay__company=company).delete()[0],
                'events': RelayEvent.objects.filter(relay__company=company).delete()[0],
                'faults': RelayFaultRecord.objects.filter(relay__company=company).delete()[0],
                'commands': RelayCommand.objects.filter(relay__company=company).delete()[0],
                'desktop_activities': delete_queryset_in_batches(DesktopActivity.objects.filter(desktop_filter).distinct()),
                'notifications': Notification.objects.filter(company=company).delete()[0],
            }

        deleted_total = sum(deleted.values())
        messages.success(
            request,
            f'Cleared {deleted_total} station data record(s) for {company.name}. Company, users, relays, devices, feeders, and settings were preserved.'
        )
        return redirect('authentications:fiiniix-manage-companies')

    context = {
        'company': company,
        'counts': counts,
        'total_records': total_records,
        'confirm_text': f'CLEAR {company.slug}',
    }
    return render(request, 'authentications/fiiniix_clear_company_station_data.html', context)


@user_passes_test(is_fiiniix_staff)
def fiiniix_company_users(request, company_id):
    """View for Fiiniix staff to view all users of a specific company"""
    company = get_object_or_404(Company, id=company_id)
    
    # Get all users with annotations
    main_users = company_main_users(company).select_related('company_profile')
    company_users = company_profile_users(company).select_related('main_user')
    
    # Separate main users by type
    fiiniix_employees = main_users.filter(is_fiiniix_employee=True)
    external_users = main_users.filter(is_fiiniix_employee=False)
    
    # Separate company users by role
    company_admins = company_users.filter(is_admin=True)
    company_staff = company_users.filter(is_admin=False)
    
    context = {
        'company': company,
        'fiiniix_employees': fiiniix_employees,
        'external_users': external_users,
        'company_admins': company_admins,
        'company_staff': company_staff,
        'total_fiiniix_employees': fiiniix_employees.count(),
        'total_external_users': external_users.count(),
        'total_company_admins': company_admins.count(),
        'admin_slots_remaining': max(MAX_COMPANY_PROFILE_ADMINS - company_admins.count(), 0),
        'max_profile_admins': MAX_COMPANY_PROFILE_ADMINS,
        'total_company_staff': company_staff.count(),
        'total_users': company_people_count(company),
    }
    
    return render(request, 'authentications/fiiniix_company_users.html', context)


@user_passes_test(is_fiiniix_staff)
def fiiniix_toggle_company_status(request, company_id):
    """View for Fiiniix staff to activate/deactivate a company"""
    company = get_object_or_404(Company, id=company_id)
    
    if request.method == 'POST':
        company.is_active = not company.is_active
        company.save()
        status = "activated" if company.is_active else "deactivated"
        messages.success(request, f'Company "{company.name}" has been {status}.')
    
    return redirect('authentications:fiiniix-manage-companies')


@user_passes_test(is_fiiniix_staff)
def fiiniix_company_statistics(request):
    """View for Fiiniix staff to see overall statistics across all companies"""
    # Get overall statistics
    total_companies = Company.objects.count()
    active_companies = Company.objects.filter(is_active=True).count()
    inactive_companies = total_companies - active_companies
    
    # User statistics
    total_main_users = User.objects.filter(company_profile__isnull=True).count()
    total_company_users = CompanyUser.objects.count()
    total_fiiniix_employees = User.objects.filter(is_fiiniix_employee=True).count()
    total_external_users = User.objects.filter(is_fiiniix_employee=False).count()
    total_company_admins = CompanyUser.objects.filter(is_admin=True).count()
    total_company_staff = CompanyUser.objects.filter(is_admin=False).count()
    
    # Company with most users
    companies_with_counts = []
    for company in Company.objects.all():
        user_count = company_main_users(company).count()
        company_user_count = company_profile_users(company).count()
        companies_with_counts.append({
            'company': company,
            'total_users': company_people_count(company),
            'main_users': user_count,
            'company_users': company_user_count,
        })
    
    # Sort by total users and get top 5
    top_companies = sorted(companies_with_counts, key=lambda x: x['total_users'], reverse=True)[:5]
    
    # Recent companies (last 10)
    recent_companies = Company.objects.all().order_by('-id')[:10]
    
    context = {
        'total_companies': total_companies,
        'active_companies': active_companies,
        'inactive_companies': inactive_companies,
        'total_main_users': total_main_users,
        'total_company_users': total_company_users,
        'total_users': total_main_users + total_company_users,
        'total_fiiniix_employees': total_fiiniix_employees,
        'total_external_users': total_external_users,
        'total_company_admins': total_company_admins,
        'total_company_staff': total_company_staff,
        'top_companies': top_companies,
        'recent_companies': recent_companies,
    }
    
    return render(request, 'authentications/fiiniix_statistics.html', context)


@user_passes_test(is_fiiniix_staff)
def fiiniix_search_companies(request):
    """View for Fiiniix staff to search companies"""
    query = request.GET.get('q', '')
    
    if query:
        companies = Company.objects.filter(
            Q(name__icontains=query) |
            Q(slug__icontains=query) |
            Q(email__icontains=query) |
            Q(phone__icontains=query)
        ).order_by('name')
    else:
        companies = Company.objects.none()
    
    company_rows = []
    for company in companies:
        user_count = company_main_users(company).count()
        company_user_count = company_profile_users(company).count()
        company_rows.append({
            'company': company,
            'total_users': company_people_count(company),
        })
    
    context = {
        'query': query,
        'company_rows': company_rows,
        'total_results': companies.count(),
    }
    
    return render(request, 'authentications/fiiniix_search_companies.html', context)


@user_passes_test(is_fiiniix_staff)
def fiiniix_export_companies(request):
    """View for Fiiniix staff to export company data"""
    import csv
    from django.http import HttpResponse
    from datetime import datetime
    
    # Create the HttpResponse object with CSV header
    response = HttpResponse(content_type='text/csv')
    response['Content-Disposition'] = f'attachment; filename="companies_export_{datetime.now().strftime("%Y%m%d_%H%M%S")}.csv"'
    
    # Create CSV writer
    writer = csv.writer(response)
    
    # Write header row
    writer.writerow([
        'Company Name', 'Slug', 'Email', 'Phone', 'Address', 'Website',
        'Status', 'Total Users', 'Main Users', 'Company Users', 'Created Date'
    ])
    
    # Write data rows
    for company in Company.objects.all().order_by('name'):
        main_user_count = company_main_users(company).count()
        company_user_count = company_profile_users(company).count()
        
        writer.writerow([
            company.name,
            company.slug,
            company.email or '',
            company.phone or '',
            company.address or '',
            company.website or '',
            'Active' if company.is_active else 'Inactive',
            company_people_count(company),
            main_user_count,
            company_user_count,
            company.created_at.strftime('%Y-%m-%d %H:%M:%S') if hasattr(company, 'created_at') else '',
        ])
    
    messages.success(request, 'Companies exported successfully!')
    return response







