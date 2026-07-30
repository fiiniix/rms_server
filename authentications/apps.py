from django.apps import AppConfig


class AuthenticationsConfig(AppConfig):
    default_auto_field = 'django.db.models.BigAutoField'
    name = 'authentications'


    # 1. 👇 Add this line for signals
    def ready(self):
        import authentications.signals
