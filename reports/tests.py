import os
from io import StringIO
from unittest.mock import patch

from django.contrib.auth.models import Group, User
from django.core.management import CommandError, call_command
from django.http import HttpResponse
from django.test import SimpleTestCase, TestCase, override_settings
from django.urls import include, path

from awreports.routers import AdventureWorksRouter
from reports.roles import FINANCE_ROLES, user_role, role_required


class RouterTests(SimpleTestCase):
    """AdventureWorks is read only: Django must never create or alter tables there."""

    def setUp(self):
        self.router = AdventureWorksRouter()

    def test_migrations_never_run_on_adventureworks(self):
        self.assertIs(self.router.allow_migrate("adventureworks", "auth"), False)

    def test_app_tables_migrate_on_default(self):
        self.assertIs(self.router.allow_migrate("default", "auth"), True)


@role_required(*FINANCE_ROLES)
def finance_probe(request):
    return HttpResponse("ok")


# Test-only URLs: one view behind the finance rule.
urlpatterns = [
    path("accounts/", include("django.contrib.auth.urls")),
    path("probe/", finance_probe),
]


def make_user(username, role=None, **extra):
    user = User.objects.create_user(username, password="pw", **extra)
    if role:
        user.groups.add(Group.objects.get_or_create(name=role)[0])
    return user


@override_settings(ROOT_URLCONF="reports.tests")
class RoleRuleTests(TestCase):
    databases = {"default"}

    def test_anonymous_redirects_to_login(self):
        response = self.client.get("/probe/")
        self.assertEqual(response.status_code, 302)
        self.assertIn("/accounts/login/", response["Location"])

    def test_employee_denied_finance(self):
        self.client.force_login(make_user("emp", "Employee"))
        self.assertEqual(self.client.get("/probe/").status_code, 403)

    def test_manager_allowed_finance(self):
        self.client.force_login(make_user("mgr", "Manager"))
        self.assertEqual(self.client.get("/probe/").status_code, 200)

    def test_user_without_group_denied(self):
        self.client.force_login(make_user("nobody"))
        self.assertEqual(self.client.get("/probe/").status_code, 403)

    def test_superuser_is_administrator(self):
        self.assertEqual(user_role(make_user("root", is_superuser=True)), "Administrator")


class LoginPageTests(TestCase):
    databases = {"default"}

    def test_login_page_renders(self):
        response = self.client.get("/accounts/login/")
        self.assertContains(response, "Sign in")

    def test_wrong_password_stays_on_login(self):
        make_user("emp", "Employee")
        response = self.client.post("/accounts/login/", {"username": "emp", "password": "wrong"})
        self.assertEqual(response.status_code, 200)
        self.assertFalse(response.wsgi_request.user.is_authenticated)


class SeedRolesTests(TestCase):
    databases = {"default"}

    @patch.dict(os.environ, {"DEMO_PASSWORD": "demo-pass-123"})
    def test_creates_one_user_per_role(self):
        call_command("seed_roles", stdout=StringIO())
        for username, role in [("admin1", "Administrator"), ("manager1", "Manager"),
                               ("supervisor1", "Supervisor"), ("employee1", "Employee")]:
            self.assertEqual(user_role(User.objects.get(username=username)), role)

    @patch.dict(os.environ, {"DEMO_PASSWORD": ""})
    def test_refuses_without_password(self):
        with self.assertRaises(CommandError):
            call_command("seed_roles", stdout=StringIO())
