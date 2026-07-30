from django.utils.deprecation import MiddlewareMixin
from django.conf import settings
from django.http import HttpResponseRedirect
from django.http.request import split_domain_port
from django.core import signing
from relaySystem.models import Company
from urllib.parse import urlparse
from urllib.parse import quote


DOMAIN_LOGIN_SALT = 'company-domain-login'


def _website_hostname(website):
    if not website:
        return None

    parsed = urlparse(website)
    return (parsed.hostname or parsed.path.split('/')[0]).lower()


def _company_host(request, company):
    if not company:
        return None

    hostname, port = split_domain_port(request.get_host())
    hostname = hostname.lower()

    if hostname in ['127.0.0.1', 'localhost'] or hostname.endswith('.localhost'):
        base_domain = 'localhost'
    else:
        base_domain = getattr(settings, 'COMPANY_BASE_DOMAIN', hostname)

    host = f"{company.slug}.{base_domain}"
    if port and port not in ['80', '443']:
        host = f"{host}:{port}"

    return host


def _registered_company(user):
    company = getattr(user, 'company', None)
    if company:
        return company

    company_profile = getattr(user, 'company_profile', None)
    return getattr(company_profile, 'company', None)


class SubdomainCompanyMiddleware(MiddlewareMixin):
    def process_request(self, request):
        host = request.get_host().split(':')[0].lower()
        request.company_slug = None
        request.company = None

        base_domains = getattr(settings, 'COMPANY_BASE_DOMAINS', None)
        if not base_domains:
            base_domain = getattr(settings, 'COMPANY_BASE_DOMAIN', None)
            base_domains = [base_domain] if base_domain else []

        for base_domain in base_domains:
            if not base_domain:
                continue

            if host == base_domain:
                return

            if host.endswith('.' + base_domain):
                subdomain = host[: -len(base_domain) - 1]
                if subdomain and '.' not in subdomain:
                    request.company_slug = subdomain
                    request.company = Company.objects.filter(slug=subdomain).first()
                    return

        for company in Company.objects.exclude(website__isnull=True).exclude(website='').only('slug', 'website', 'logo'):
            if _website_hostname(company.website) == host:
                request.company_slug = company.slug
                request.company = company
                return


class AuthenticatedCompanyDomainMiddleware(MiddlewareMixin):
    def process_request(self, request):
        user = getattr(request, 'user', None)
        if not user or not user.is_authenticated:
            return

        if getattr(user, 'is_fiiniix_staff', False):
            return

        if request.path.startswith(settings.STATIC_URL) or request.path.startswith(settings.MEDIA_URL):
            return

        company = _registered_company(user)
        company_host = _company_host(request, company)

        if company_host and request.get_host().lower() != company_host.lower():
            token = signing.dumps({'user_id': user.pk}, salt=DOMAIN_LOGIN_SALT)
            return HttpResponseRedirect(
                f"{request.scheme}://{company_host}/authentication/domain-login/{token}/?next={quote(request.get_full_path(), safe='/')}"
            )
