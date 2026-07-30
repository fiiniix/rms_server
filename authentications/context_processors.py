from django.templatetags.static import static

from relaySystem.models import CompanyTheme


def _company_logo_url(company):
    if not company or not getattr(company, 'logo', None):
        return None

    try:
        return company.logo.url
    except ValueError:
        return None


def brand_assets(request):
    company = getattr(request, 'company', None)
    host = request.get_host().split(':')[0].lower()
    is_root_local = host in {'localhost', '127.0.0.1'}

    company_logo_url = _company_logo_url(company)
    default_logo_url = static('images/logo.png')
    theme = getattr(company, 'theme', None) if company and not is_root_local else None

    default_vars = {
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
    theme_vars = default_vars.copy()
    if theme:
        for key in theme_vars:
            theme_vars[key] = getattr(theme, key, theme_vars[key])

    theme_css_vars = '; '.join([
        f'--app-bg: {theme_vars["page_background"]}',
        f'--app-bg-alt: {theme_vars["page_background_alt"]}',
        f'--app-surface: {theme_vars["surface_background"]}',
        f'--app-card: {theme_vars["card_background"]}',
        f'--app-header: {theme_vars["header_background"]}',
        f'--app-border: {theme_vars["border_color"]}',
        f'--app-accent: {theme_vars["accent_color"]}',
        f'--app-text: {theme_vars["text_color"]}',
        f'--app-muted: {theme_vars["muted_text_color"]}',
    ])

    brand_company = None if is_root_local else company
    brand_logo_url = default_logo_url if is_root_local else (company_logo_url or default_logo_url)

    return {
        'brand_company': brand_company,
        'brand_logo_url': brand_logo_url,
        'brand_favicon_url': brand_logo_url,
        'theme_css_vars': theme_css_vars,
        'theme_values': theme_vars,
    }
