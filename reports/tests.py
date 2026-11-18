import json
import os
from decimal import Decimal
from io import StringIO
from unittest.mock import patch

from django.contrib.auth.models import Group, User
from django.contrib.staticfiles import finders
from django.core.management import CommandError, call_command
from django.db import DatabaseError, InterfaceError
from django.http import HttpResponse
from django.test import SimpleTestCase, TestCase, override_settings
from django.urls import path

from awreports.routers import AdventureWorksRouter
from awreports.urls import urlpatterns as app_urlpatterns
from reports.queries import dashboard_data, parse_year, prepared_queries
from reports.roles import access_required, ensure_role_groups, user_department, user_role
from reports.views import bars, table, usd_compact


class RouterTests(SimpleTestCase):
    """AdventureWorks is read only: Django must never create or alter tables there."""

    def setUp(self):
        self.router = AdventureWorksRouter()

    def test_migrations_never_run_on_adventureworks(self):
        self.assertIs(self.router.allow_migrate("adventureworks", "auth"), False)

    def test_app_tables_migrate_on_default(self):
        self.assertIs(self.router.allow_migrate("default", "auth"), True)


@access_required("reports.view_cost")
def finance_probe(request):
    return HttpResponse("ok")


# Test-only URLs: the app's own (the sidebar links to them by name) plus one view behind the finance rule.
urlpatterns = app_urlpatterns + [path("probe/", finance_probe)]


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

    def test_login_page_has_no_top_bar(self):
        response = self.client.get("/accounts/login/")
        self.assertNotContains(response, 'class="topbar"')
        self.assertNotContains(response, "Log out")

    def test_font_is_bundled(self):
        # The demo runs offline, so the font must ship with the app.
        self.assertIsNotNone(finders.find("reports/fonts/plus-jakarta-sans-latin-wght-normal.woff2"))

    def test_signed_in_user_is_sent_to_dashboard(self):
        self.client.force_login(make_user("emp", "Employee"))
        response = self.client.get("/accounts/login/")
        self.assertRedirects(response, "/", fetch_redirect_response=False)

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


def fake_section(code):
    return {"code": code, "title": f"{code} title", "note": "", "columns": ["A"], "rows": [(1,)]}


class ModulePageTests(TestCase):
    databases = {"default"}

    def setUp(self):
        self.client.force_login(make_user("emp", "Employee"))

    @patch("reports.views.queries.sales_report", return_value=[fake_section(c) for c in ("S1", "S2", "S3")])
    def test_sales_page_shows_s1_to_s3(self, _):
        response = self.client.get("/sales/")
        for code in ("S1", "S2", "S3"):
            self.assertContains(response, code)

    @patch("reports.views.queries.customer_report", return_value=[fake_section(c) for c in ("C1", "C2", "C3", "C4")])
    def test_customers_page_shows_c1_to_c4(self, _):
        response = self.client.get("/customers/")
        for code in ("C1", "C2", "C3", "C4"):
            self.assertContains(response, code)

    @patch("reports.views.queries.sales_report", side_effect=DatabaseError("server down"))
    def test_db_down_returns_503(self, _):
        # The cause goes to the runserver console, so it can be read during the demo.
        with self.assertLogs("reports.views", "ERROR"):
            response = self.client.get("/sales/")
        self.assertEqual(response.status_code, 503)
        self.assertContains(response, "database unavailable", status_code=503)

    @patch("reports.views.connections")
    def test_connection_check_login_failure_is_503(self, connections):
        connections.__getitem__.return_value.cursor.side_effect = InterfaceError("Login failed for user")
        with self.assertLogs("reports.views", "ERROR"):
            response = self.client.get("/connection-check/")
        self.assertContains(response, "database unavailable", status_code=503)

    @patch("reports.views.queries.sales_report", return_value=[
        {"code": "S1", "title": "t", "note": "", "columns": ["OrderYear", "Orders", "SalesAmount"],
         "rows": [(2013, 12345, Decimal("1234.5"))]}])
    def test_tables_format_numbers(self, _):
        response = self.client.get("/sales/")
        self.assertContains(response, '<td class="num">12,345</td>', html=True)
        self.assertContains(response, '<td class="num">1,234.50</td>', html=True)
        self.assertContains(response, '<td class="num">2013</td>', html=True)

    @patch("reports.views.queries.sales_report", return_value=[fake_section("S1")])
    def test_current_page_is_marked_in_top_bar(self, _):
        html = self.client.get("/sales/").content.decode()
        self.assertIn('class="topbar"', html)
        self.assertRegex(html, r'href="/sales/"[^>]*aria-current="page"')
        self.assertEqual(html.count('aria-current="page"'), 1)
        self.assertIn("reports/app.css", html)

    # A wrong aw_app password raises InterfaceError, which is not a DatabaseError.
    @patch("reports.views.queries.sales_report", side_effect=InterfaceError("Login failed for user"))
    def test_login_failure_shows_friendly_503(self, _):
        with self.assertLogs("reports.views", "ERROR"):
            response = self.client.get("/sales/")
        self.assertContains(response, "database unavailable", status_code=503)


class PreparedQueryTests(SimpleTestCase):
    def test_parses_rl1_to_rl5(self):
        codes = [q["code"] for q in prepared_queries("04_revenue_and_loss_samples.sql")]
        self.assertEqual(codes, ["RL1", "RL2", "RL3", "RL4", "RL5"])

    def test_parses_co1_to_co7(self):
        queries_ = prepared_queries("05_cost_samples.sql")
        self.assertEqual([q["code"] for q in queries_], [f"Co{i}" for i in range(1, 8)])
        self.assertTrue(queries_[0]["sql"].startswith("SELECT"))
        self.assertIn("planned and actual production costs", queries_[0]["question"])


class FinancePageTests(TestCase):
    databases = {"default"}

    def test_employee_gets_403_on_revenue_loss_by_url(self):
        self.client.force_login(make_user("emp", "Employee"))
        self.assertEqual(self.client.get("/revenue-loss/").status_code, 403)

    def test_supervisor_opens_cost(self):
        self.client.force_login(make_user("sup", "Supervisor"))
        response = self.client.get("/cost/")
        self.assertContains(response, "Co7")


class PresentationHelperTests(SimpleTestCase):
    def test_usd_compact(self):
        self.assertEqual(usd_compact(109846381.4), "$109.85M")
        self.assertEqual(usd_compact(1_250_000_000), "$1.25B")
        self.assertEqual(usd_compact(20400.0), "$20.4K")
        self.assertEqual(usd_compact(950.0), "$950")

    def test_usd_compact_moves_up_a_unit_when_rounding_reaches_1000(self):
        self.assertEqual(usd_compact(999_950), "$1.00M")
        self.assertEqual(usd_compact(999.5), "$1.0K")
        self.assertEqual(usd_compact(Decimal("1500")), "$1.5K")

    def test_usd_compact_keeps_the_smaller_unit_until_it_would_read_1000(self):
        self.assertEqual(usd_compact(960), "$960")
        self.assertEqual(usd_compact(996_000), "$996.0K")
        self.assertEqual(usd_compact(999_940_000), "$999.94M")

    def test_bars_keep_the_exact_amount(self):
        self.assertEqual(bars(["A"], [1234.5])[0]["exact"], "1,234.50")

    def test_bars_share_and_width(self):
        rows = bars(["Bikes", "Components"], [75.0, 25.0])
        self.assertEqual([r["share"] for r in rows], ["75.0%", "25.0%"])
        self.assertEqual([r["width"] for r in rows], [100.0, 33.3])
        self.assertEqual(rows[0]["amount"], "$75")

    def test_bars_all_zero(self):
        self.assertEqual(bars(["A"], [0.0])[0]["share"], "0.0%")

    def test_table_formats_and_aligns(self):
        t = table(["OrderYear", "Orders", "SalesAmount", "Name"],
                  [(2013, 12345, Decimal("1234.5"), "x"), (2014, 5, Decimal("2"), None)])
        self.assertEqual(t["head"], [("OrderYear", True), ("Orders", True), ("SalesAmount", True), ("Name", False)])
        self.assertEqual(t["rows"][0], [("2013", True), ("12,345", True), ("1,234.50", True), ("x", False)])
        self.assertEqual(t["rows"][1], [("2014", True), ("5", True), ("2.00", True), ("", False)])

    def test_table_counts_get_separators_years_and_ids_do_not(self):
        t = table(["Orders", "OrderYear", "OrderMonth", "SalesPersonID"], [(1600, 2013, 12, 1001)])
        self.assertEqual([text for text, _ in t["rows"][0]], ["1,600", "2013", "12", "1001"])

    def test_table_numeric_check_skips_none(self):
        t = table(["Territory", "Orders"], [(None, 3), ("Canada", 4)])
        self.assertEqual(t["head"], [("Territory", False), ("Orders", True)])


class ParseYearTests(SimpleTestCase):
    def test_valid_year(self):
        self.assertEqual(parse_year("2013"), 2013)

    def test_bad_values_mean_all_years(self):
        for value in ("abc", "1999", "", None):
            self.assertIsNone(parse_year(value))


class DashboardDataTests(SimpleTestCase):
    def test_values_are_json_safe_floats(self):
        rows = {
            "totals": (["Orders", "Sales"], [(10, Decimal("100.50"))]),
            "monthly": (["Y", "M", "Channel", "Sales"], [(2013, 1, "Online", Decimal("1.25"))]),
            "categories": (["Category", "Sales"], [("Bikes", Decimal("9.99"))]),
            "types": (["Type", "Sales"], [("Store", Decimal("3.00"))]),
            "territories": (["T", "G", "O", "S"], [("Southwest", "North America", 3, Decimal("5.50"))]),
        }
        with patch("reports.queries.run", side_effect=list(rows.values())):
            data = dashboard_data(2013)
        self.assertEqual(data["territories"], {"labels": ["Southwest"], "regions": ["North America"],
                                               "orders": [3], "sales": [5.5]})
        self.assertEqual(data["total_sales"], 100.5)
        self.assertEqual(data["orders"], 10)
        self.assertEqual(data["monthly"], {"labels": ["2013-01"], "online": [1.25], "reseller": [0.0]})
        self.assertEqual(data["categories"], {"labels": ["Bikes"], "sales": [9.99]})
        self.assertEqual(data["customer_types"], {"labels": ["Store"], "sales": [3.0]})
        json.dumps(data)

    def test_year_is_passed_as_parameter(self):
        results = [([], [(0, None)]), ([], []), ([], []), ([], []), ([], [])]
        with patch("reports.queries.run", side_effect=results) as run:
            dashboard_data(2012)
        self.assertTrue(all(call.args[1] == [2012] for call in run.call_args_list))


EMPTY_DASHBOARD = {"total_sales": 0.0, "orders": 0, "monthly": {"labels": [], "online": [], "reseller": []},
                   "categories": {"labels": [], "sales": []}, "customer_types": {"labels": [], "sales": []}}
EMPTY_DASHBOARD["territories"] = {"labels": [], "regions": [], "orders": [], "sales": []}
REAL_DASHBOARD = {**EMPTY_DASHBOARD, "orders": 31465, "total_sales": 109846381.4,
                  "categories": {"labels": ["Bikes", "Components"], "sales": [94651172.7, 15195208.7]},
                  "customer_types": {"labels": ["Individual", "Store"], "sales": [29358677.22, 80487704.18]},
                  "territories": {"labels": ["Southwest", "Canada"], "regions": ["North America", "North America"],
                                  "orders": [6224, 4067], "sales": [24184000.0, 16355000.0]}}


class DashboardPageTests(TestCase):
    databases = {"default"}

    def setUp(self):
        self.client.force_login(make_user("emp", "Employee"))

    @patch("reports.views.queries.dashboard_data", return_value=EMPTY_DASHBOARD)
    def test_dashboard_passes_year_to_query(self, data):
        self.client.get("/?year=2013")
        data.assert_called_once_with(2013)

    @patch("reports.views.queries.dashboard_data", return_value=EMPTY_DASHBOARD)
    def test_dashboard_bad_year_shows_all_years(self, data):
        response = self.client.get("/?year=abc")
        self.assertEqual(response.status_code, 200)
        data.assert_called_once_with(None)

    @patch("reports.views.queries.dashboard_data", return_value=REAL_DASHBOARD)
    def test_kpis_are_formatted(self, _):
        response = self.client.get("/")
        for text in ("$109.85M", "109,846,381.40", "31,465", "$3,491.07", "86.2%", "73.3%",
                     "Hi, emp", "Bikes share of sales", "Southwest", "6,224"):
            self.assertContains(response, text)

    @patch("reports.views.queries.dashboard_data", return_value=REAL_DASHBOARD)
    def test_customer_types_largest_first(self, _):
        self.assertEqual([t["label"] for t in self.client.get("/").context["types"]], ["Store", "Individual"])

    @patch("reports.views.queries.dashboard_data", return_value=EMPTY_DASHBOARD)
    def test_no_orders_shows_dash_not_error(self, _):
        response = self.client.get("/?year=2013")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context["avg_order"], "—")
        self.assertIsNone(response.context["top"])
        self.assertContains(response, '<p class="kpi-value">—</p>', html=True)
        self.assertContains(response, "No sales in this period.")
        self.assertNotContains(response, 'id="territory-empty"')

    @patch("reports.views.queries.dashboard_data", return_value=EMPTY_DASHBOARD)
    def test_partial_year_chip_is_short(self, _):
        # The band already says "partial year"; a longer chip wrapped in the card header at 1280px.
        self.assertEqual(self.client.get("/?year=2011").context["period"], "2011")

    @patch("reports.views.queries.dashboard_data", return_value=EMPTY_DASHBOARD)
    def test_selected_year_button_is_marked(self, _):
        html = self.client.get("/?year=2013").content.decode()
        self.assertRegex(html, r'href="\?year=2013"[^>]*aria-current="page"')

    @patch("reports.views.queries.dashboard_data", side_effect=InterfaceError("Login failed for user"))
    def test_dashboard_db_error_is_503(self, _):
        with self.assertLogs("reports.views", "ERROR"):
            response = self.client.get("/")
        self.assertContains(response, "database unavailable", status_code=503)


class DeniedPageTests(TestCase):
    databases = {"default"}

    def test_403_page_names_the_role(self):
        self.client.force_login(make_user("emp", "Employee"))
        response = self.client.get("/cost/")
        self.assertContains(response, "Employee", status_code=403)
        self.assertContains(response, "checked on the server", status_code=403)


class EveryRouteProtectedTests(TestCase):
    databases = {"default"}
    ROUTES = ["/", "/sales/", "/customers/", "/revenue-loss/", "/cost/", "/connection-check/"]

    def test_anonymous_redirected_to_login(self):
        for url in self.ROUTES:
            response = self.client.get(url)
            self.assertEqual(response.status_code, 302, url)
            self.assertIn("/accounts/login/", response["Location"], url)

    def test_user_without_group_denied(self):
        self.client.force_login(make_user("nobody"))
        for url in self.ROUTES:
            self.assertEqual(self.client.get(url).status_code, 403, url)


class AdminAccessTests(TestCase):
    databases = {"default"}

    @patch.dict(os.environ, {"DEMO_PASSWORD": "demo-pass-123"})
    def test_admin1_can_open_user_management(self):
        call_command("seed_roles", stdout=StringIO())
        self.client.force_login(User.objects.get(username="admin1"))
        self.assertEqual(self.client.get("/admin/auth/user/").status_code, 200)

    @patch.dict(os.environ, {"DEMO_PASSWORD": "demo-pass-123"})
    def test_manager1_cannot_open_user_management(self):
        call_command("seed_roles", stdout=StringIO())
        self.client.force_login(User.objects.get(username="manager1"))
        self.assertNotEqual(self.client.get("/admin/auth/user/").status_code, 200)


def make_department(name, *codenames):
    from django.contrib.auth.models import Permission
    group = Group.objects.create(name=name)
    group.permissions.set(Permission.objects.filter(content_type__app_label="reports", codename__in=codenames))
    return group


class DepartmentAccessTests(TestCase):
    databases = {"default"}

    def test_role_groups_get_page_permissions(self):
        emp, mgr = make_user("emp", "Employee"), make_user("mgr", "Manager")
        self.assertTrue(emp.has_perm("reports.view_sales"))
        self.assertFalse(emp.has_perm("reports.view_cost"))
        self.assertTrue(mgr.has_perm("reports.view_cost"))
        self.assertFalse(mgr.has_perm("reports.view_auditlog"))

    @patch("reports.views.queries.sales_report", return_value=[])
    def test_department_user_opens_only_granted_pages(self, _):
        user = make_user("store")
        user.groups.add(make_department("Store staff", "view_dashboard", "view_sales"))
        self.client.force_login(user)
        self.assertEqual(self.client.get("/sales/").status_code, 200)
        self.assertEqual(self.client.get("/customers/").status_code, 403)
        self.assertEqual(self.client.get("/cost/").status_code, 403)

    def test_department_adds_to_role(self):
        user = make_user("fin", "Employee")
        user.groups.add(make_department("Finance", "view_revenue_loss", "view_cost"))
        self.client.force_login(user)
        self.assertEqual(self.client.get("/cost/").status_code, 200)

    def test_existing_group_permissions_not_overwritten(self):
        make_user("emp", "Employee")
        employee = Group.objects.get(name="Employee")
        employee.permissions.remove(*employee.permissions.filter(codename="view_sales"))
        ensure_role_groups()
        self.assertFalse(employee.permissions.filter(codename="view_sales").exists())

    def test_user_department(self):
        user = make_user("fin", "Employee")
        user.groups.add(make_department("Finance", "view_cost"))
        self.assertEqual(user_role(user), "Employee")
        self.assertEqual(user_department(user), "Finance")

    @patch("reports.views.queries.sales_report", return_value=[])
    def test_topbar_shows_department_and_only_granted_links(self, _):
        user = make_user("store")
        user.groups.add(make_department("Store staff", "view_dashboard", "view_sales"))
        self.client.force_login(user)
        response = self.client.get("/sales/")
        self.assertContains(response, "Store staff")
        self.assertNotContains(response, 'href="/customers/"')
        self.assertNotContains(response, 'href="/cost/"')

    def test_403_names_department(self):
        user = make_user("store")
        user.groups.add(make_department("Store staff", "view_dashboard", "view_sales"))
        self.client.force_login(user)
        self.assertContains(self.client.get("/cost/"), "Store staff", status_code=403)

    def test_group_admin_lists_only_page_permissions(self):
        admin = make_user("root", is_superuser=True, is_staff=True)
        self.client.force_login(admin)
        response = self.client.get("/admin/auth/group/add/")
        self.assertContains(response, "Can open Cost")
        self.assertNotContains(response, "Can delete session")

    @patch.dict(os.environ, {"DEMO_PASSWORD": "demo-pass-123"})
    def test_seed_creates_departments(self):
        call_command("seed_roles", stdout=StringIO())
        store1, finance1 = User.objects.get(username="store1"), User.objects.get(username="finance1")
        self.assertEqual(user_department(store1), "Store staff")
        self.assertIsNone(user_role(store1))
        self.assertTrue(store1.has_perm("reports.view_sales"))
        self.assertFalse(store1.has_perm("reports.view_customers"))
        self.assertEqual((user_role(finance1), user_department(finance1)), ("Employee", "Finance"))
        self.assertTrue(finance1.has_perm("reports.view_cost"))
        for name in ("marketing1", "production1"):
            self.assertIsNotNone(user_department(User.objects.get(username=name)))


class AuditLogTests(TestCase):
    databases = {"default"}

    def log(self):
        from reports.models import AuditLog
        return AuditLog.objects.order_by("id")

    def test_sign_in_is_logged_with_ip(self):
        make_user("emp", "Employee")
        self.client.post("/accounts/login/", {"username": "emp", "password": "pw"}, REMOTE_ADDR="10.0.0.5")
        entry = self.log().get(action="login")
        self.assertEqual((entry.username, entry.ip, entry.user.username), ("emp", "10.0.0.5", "emp"))

    def test_failed_sign_in_keeps_typed_username(self):
        make_user("emp", "Employee")
        self.client.post("/accounts/login/", {"username": "emp", "password": "wrong"})
        self.client.post("/accounts/login/", {"username": "ghost", "password": "x"})
        failed = self.log().filter(action="login_failed")
        self.assertEqual([e.username for e in failed], ["emp", "ghost"])
        self.assertTrue(all(e.user is None for e in failed))

    def test_sign_out_is_logged(self):
        self.client.force_login(make_user("emp", "Employee"))
        self.client.post("/accounts/logout/")
        self.assertEqual(self.log().filter(action="logout").get().username, "emp")

    @patch("reports.views.queries.sales_report", return_value=[])
    def test_page_view_is_logged(self, _):
        self.client.force_login(make_user("emp", "Employee"))
        self.client.get("/sales/")
        entry = self.log().get(action="page_view")
        self.assertEqual((entry.path, entry.status, entry.username), ("/sales/", 200, "emp"))

    def test_denied_page_is_logged(self):
        self.client.force_login(make_user("emp", "Employee"))
        self.client.get("/cost/")
        entry = self.log().get(action="denied")
        self.assertEqual((entry.path, entry.status), ("/cost/", 403))

    def test_anonymous_and_static_requests_not_logged(self):
        self.client.get("/sales/")
        self.client.force_login(make_user("emp", "Employee"))
        self.client.get("/static/reports/app.css")
        # force_login itself is a sign-in, so only page entries must be absent.
        self.assertFalse(self.log().filter(action__in=["page_view", "denied"]).exists())

    def test_audit_log_page_admin_only(self):
        self.client.force_login(make_user("mgr", "Manager"))
        self.assertEqual(self.client.get("/audit-log/").status_code, 403)
        self.client.force_login(make_user("root", is_superuser=True, is_staff=True))
        response = self.client.get("/audit-log/")
        self.assertContains(response, "Audit log")
        self.assertContains(response, "denied")

    def test_audit_log_filters(self):
        from reports.models import AuditLog
        AuditLog.objects.create(username="emp", action="login", path="/accounts/login/")
        AuditLog.objects.create(username="mgr", action="logout", path="/accounts/logout/")
        self.client.force_login(make_user("root", is_superuser=True, is_staff=True))
        response = self.client.get("/audit-log/", {"action": "logout"})
        self.assertContains(response, "<td>mgr</td>", html=False)
        self.assertNotContains(response, "<td>emp</td>", html=False)
        response = self.client.get("/audit-log/", {"user": "em"})
        self.assertContains(response, "<td>emp</td>", html=False)
        self.assertNotContains(response, "<td>mgr</td>", html=False)

    def test_audit_log_lists_user_management_changes(self):
        root = make_user("root", is_superuser=True, is_staff=True)
        self.client.force_login(root)
        self.client.post("/admin/auth/group/add/", {"name": "Warehouse"})
        self.assertContains(self.client.get("/audit-log/"), "Warehouse")

    def test_topbar_link_only_with_permission(self):
        self.client.force_login(make_user("mgr", "Manager"))
        self.assertNotContains(self.client.get("/cost/"), 'href="/audit-log/"')
        self.client.force_login(make_user("root", is_superuser=True, is_staff=True))
        self.assertContains(self.client.get("/cost/"), 'href="/audit-log/"')


class ReviewFixTests(TestCase):
    databases = {"default"}

    def test_department_without_dashboard_goes_to_first_allowed_page(self):
        user = make_user("clerk")
        user.groups.add(make_department("Finance clerks", "view_revenue_loss", "view_cost"))
        self.client.force_login(user)
        self.assertRedirects(self.client.get("/"), "/revenue-loss/", fetch_redirect_response=False)

    def test_user_with_no_pages_still_gets_403_on_home(self):
        self.client.force_login(make_user("nobody"))
        self.assertEqual(self.client.get("/").status_code, 403)

    def test_empty_role_group_is_refilled(self):
        employee = Group.objects.get_or_create(name="Employee")[0]
        employee.permissions.clear()
        ensure_role_groups()
        self.assertEqual(set(employee.permissions.values_list("codename", flat=True)),
                         {"view_dashboard", "view_sales", "view_customers"})

    def test_anonymous_403_is_logged(self):
        from django.test import Client
        from reports.models import AuditLog
        Client(enforce_csrf_checks=True).post("/accounts/login/", {"username": "x", "password": "y"})
        entry = AuditLog.objects.get(action="denied")
        self.assertEqual((entry.status, entry.user, entry.path), (403, None, "/accounts/login/"))

    @patch.dict(os.environ, {"DEMO_PASSWORD": "demo-pass-123"})
    def test_seed_fills_an_existing_empty_department(self):
        Group.objects.create(name="Finance")
        call_command("seed_roles", stdout=StringIO())
        self.assertTrue(User.objects.get(username="finance1").has_perm("reports.view_cost"))


class WarmupCommandTests(SimpleTestCase):
    """Before a demo: run every report query once, so the first page visit isn't the slow one."""

    @patch("reports.queries.dashboard_data")
    @patch("reports.queries.run", return_value=(["A"], [(1,)]))
    def test_runs_every_report_and_dashboard_query(self, run, dashboard):
        from reports import queries
        out = StringIO()
        call_command("warmup", stdout=out)
        self.assertEqual([c.args[0] for c in run.call_args_list],
                         [sql for _, _, _, sql in queries.SALES + queries.CUSTOMERS])
        self.assertEqual([c.args[0] for c in dashboard.call_args_list], [None, 2011, 2012, 2013, 2014])
        text = out.getvalue()
        for code in ("S1", "S2", "S3", "C1", "C2", "C3", "C4", "Dashboard, all years", "Dashboard, 2013"):
            self.assertIn(code, text)
        self.assertIn("Ready", text)

    @patch("reports.queries.run", side_effect=InterfaceError("login failed"))
    def test_says_when_sql_server_is_unreachable(self, _):
        with self.assertRaisesMessage(CommandError, "SQL Server"):
            call_command("warmup", stdout=StringIO())
