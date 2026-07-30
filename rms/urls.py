"""rms (Relay Monitor System) URL Configuration

The `urlpatterns` list routes URLs to views. For more information please see:
    https://docs.djangoproject.com/en/3.2/topics/http/urls/
"""
from django.contrib import admin
from authentications.admin import admin_site as fiiniix_admin_site
from django.urls import path, include
from django.conf import settings
from django.contrib.staticfiles.urls import staticfiles_urlpatterns
from django.conf.urls.static import static
from .views import favicon
from authentications.fiiniix_views import fiiniix_staff_request
#from rest_framework.authtoken.views import obtain_auth_token

urlpatterns = [
    path('favicon.ico', favicon, name='favicon'),
    path('admin/', fiiniix_admin_site.urls),
    path('authentication/fiiniix/staff/request/', fiiniix_staff_request, name='fiiniix-staff-request-root'),
    path('authentication/', include('authentications.urls', namespace='authentications')),
    # Relay Monitor System endpoints (formerly "relaysystem")
    path('', include('relaySystem.urls', namespace='relaysystem')),
    # MQTT / device ingestion API
    path('api/v1/', include('relaySystem.api.urls', namespace='relayapi')),
    #path('message/', include('message.urls',namespace='message')),
    #path('api-auth/', include('rest_framework.urls')),
    #path('api-token-auth/', obtain_auth_token, name='api_token_auth'),
]



if settings.DEBUG:
    urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)
    urlpatterns += staticfiles_urlpatterns()



admin.site.index_title = " RMS - Relay Monitor System"
admin.site.site_header = "RMS - Relay Monitor System"
admin.site.site_title = "RMS - Relay Monitor System"

