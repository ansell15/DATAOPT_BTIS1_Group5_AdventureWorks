from django.apps import AppConfig
from django.db.models.signals import post_migrate


class ReportsConfig(AppConfig):
    name = "reports"
    default_auto_field = "django.db.models.BigAutoField"

    def ready(self):
        from reports import audit  # noqa: F401  connects the sign-in and sign-out receivers
        from reports.roles import ensure_role_groups
        post_migrate.connect(lambda **kwargs: ensure_role_groups(), sender=self, weak=False)
