from django.apps import AppConfig


class NewArrivalsConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "new_arrivals"
    verbose_name = "Yangiliklarni boshqarish"

    def ready(self):
        import new_arrivals.signals  # noqa
