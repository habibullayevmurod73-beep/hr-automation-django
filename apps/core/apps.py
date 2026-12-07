from django.apps import AppConfig

class CoreConfig(AppConfig):
    default_auto_field = 'django.db.models.BigAutoField'
    name = 'apps.core'
    verbose_name = 'Tizim yadrosi va Audit'

    def ready(self):
        import apps.core.signals  # Signallarni ro'yxatdan o'tkazish
