from django.test import SimpleTestCase
from awreports.routers import AdventureWorksRouter


class RouterTests(SimpleTestCase):
    """AdventureWorks is read only: Django must never create or alter tables there."""

    def setUp(self):
        self.router = AdventureWorksRouter()

    def test_migrations_never_run_on_adventureworks(self):
        self.assertIs(self.router.allow_migrate("adventureworks", "auth"), False)

    def test_app_tables_migrate_on_default(self):
        self.assertIs(self.router.allow_migrate("default", "auth"), True)
