from importlib.util import find_spec

from django.apps import AppConfig
from django.core import checks
from django.db.models.signals import post_migrate


def sql_server_driver_check(app_configs, **kwargs):
    """Started with a Python that lacks mssql-django (for example without activating .venv), the server would start
    and then fail on the first page. Stop it at startup with the fix instead."""
    if find_spec("mssql") is None:
        return [checks.Error(
            "The SQL Server driver (mssql-django) isn't installed in this Python, so the app can't read AdventureWorks.",
            hint=r"Activate the project's environment first: .venv\Scripts\activate (then run the command again).",
            id="reports.E001")]
    return []


class ReportsConfig(AppConfig):
    name = "reports"
    default_auto_field = "django.db.models.BigAutoField"

    def ready(self):
        from reports import audit  # noqa: F401  connects the sign-in and sign-out receivers
        from reports.roles import ensure_role_groups
        post_migrate.connect(lambda **kwargs: ensure_role_groups(), sender=self, weak=False)
        checks.register(sql_server_driver_check)
