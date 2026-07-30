"""Authentication helpers for external RMS API keys."""
from django.utils import timezone
from rest_framework import authentication, exceptions, permissions

from relaySystem.models import ExternalApiKey


class ApiKeyPrincipal:
    """Small user-like object used when an API key is not tied to a login user."""

    is_authenticated = True
    is_anonymous = False
    is_superuser = False
    is_staff = False

    def __init__(self, api_key):
        self.api_key = api_key
        self.company = api_key.company
        self.id = None
        self.pk = None
        self.email = f"api-key:{api_key.key_prefix}"

    def __str__(self):
        return self.email


class ExternalApiKeyAuthentication(authentication.BaseAuthentication):
    """Authenticate `X-RMS-API-Key` or `Authorization: Api-Key <key>`."""

    keyword = 'Api-Key'

    def authenticate(self, request):
        raw_key = request.headers.get('X-RMS-API-Key') or self._authorization_key(request)
        if not raw_key:
            return None

        key_hash = ExternalApiKey.hash_key(raw_key.strip())
        try:
            api_key = ExternalApiKey.objects.select_related('company', 'user').get(
                key_hash=key_hash,
                is_active=True,
            )
        except ExternalApiKey.DoesNotExist as exc:
            raise exceptions.AuthenticationFailed('Invalid RMS API key') from exc

        if api_key.expires_at and api_key.expires_at <= timezone.now():
            raise exceptions.AuthenticationFailed('Expired RMS API key')

        ExternalApiKey.objects.filter(pk=api_key.pk).update(last_used_at=timezone.now())
        user = api_key.user if api_key.user_id else ApiKeyPrincipal(api_key)
        if hasattr(user, 'company') and not getattr(user, 'company', None):
            user.company = api_key.company
        return user, api_key

    def _authorization_key(self, request):
        auth_header = request.headers.get('Authorization', '')
        if not auth_header:
            return ''
        parts = auth_header.split(None, 1)
        if len(parts) == 2 and parts[0] in (self.keyword, 'Bearer'):
            return parts[1]
        return ''


class HasExternalApiScope(permissions.BasePermission):
    """Require a scope only when the request is authenticated by ExternalApiKey."""

    def has_permission(self, request, view):
        api_key = request.auth if isinstance(request.auth, ExternalApiKey) else None
        if not api_key:
            return True
        required_scope = getattr(view, 'required_api_scope', None)
        return not required_scope or api_key.has_scope(required_scope)
