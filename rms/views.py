from django.contrib.staticfiles import finders
from django.http import FileResponse, HttpResponse
from django.templatetags.static import static


def favicon(request):
    company = getattr(request, 'company', None)

    if company and getattr(company, 'logo', None):
        try:
            return FileResponse(company.logo.open('rb'), content_type='image/png')
        except Exception:
            pass

    logo_path = finders.find('images/logo.png') or finders.find('images/logo1.png')
    if logo_path:
        return FileResponse(open(logo_path, 'rb'), content_type='image/png')

    return HttpResponse(status=204)
