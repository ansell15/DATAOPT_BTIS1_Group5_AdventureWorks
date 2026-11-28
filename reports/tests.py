import re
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
from reports.roles import ROLE_PERMS, access_required, ensure_role_groups, user_department, user_role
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


COLUMNS = {
    "S1": ["OrderYear", "OrderMonth", "Channel", "Orders", "SalesAmount", "AvgOrderValue"],
    "S2": ["Region", "Territory", "Category", "Orders", "UnitsSold", "SalesAmount"],
    "S3": ["SalesPersonID", "SalesPerson", "HomeTerritory", "OrderYear", "Orders", "SalesAmount"],
    "S4": ["OrderMonth", "MonthName", "Orders", "SalesAmount", "AvgSalesPerYear"],
    "C1": ["CustomerType", "Customers", "CustomersWithOrders", "Orders", "SalesAmount", "AvgSpendPerBuyingCustomer"],
    "C2": ["CustomerType", "OrderBucket", "Customers", "SalesAmount"],
    "C3": ["IncomeBand", "Customers", "Orders", "SalesAmount", "AvgSpendPerCustomer"],
    "C4": ["Country", "Territory", "CustomerType", "Customers"],
    "RL1": ["SalesYear", "SalesMonth", "SalesChannel", "OrderCount", "GrossSales_USD", "Discounts_USD", "NetSales_USD"],
    "RL2": ["SalesOrderID", "OrderDate", "SalesOrderDetailID", "ProductID", "ProductName", "OrderQty",
            "DiscountedUnitSellingPrice_USD", "HistoricalStandardCost_USD", "BelowCostShortfall_USD"],
    "RL3": ["HeaderSubtotal_USD", "DetailLineTotal_USD", "ReconciliationDifference_USD", "SalesOrderCount",
            "SalesDetailLineCount", "MissingHistoricalCostLines"],
    "RL4": ["ProductID", "ProductName", "BelowCostLineCount", "UnitsSoldBelowCost", "BelowCostShortfall_USD"],
    "RL5": ["SpecialOfferID", "SpecialOfferDescription", "OfferType", "OfferCategory", "OrderCount", "UnitsSold",
            "GrossSales_USD", "Discounts_USD", "NetSales_USD"],
    "Co1": ["ProductionYear", "PlannedCost_USD", "ActualCost_USD", "CostVariance_USD", "RoutingOperationCount"],
    "Co2": ["ProductionYear", "ScrapReason", "WorkOrderCount", "ScrapQuantity_Units"],
    "Co3": ["VendorID", "VendorName", "ReceivedQuantity_Units", "RejectedQuantity_Units", "RejectionRate_Percent"],
    "Co4": ["ProductID", "ProductName", "StartDate", "EndDate", "StandardCost_USD"],
    "Co5": ["PurchaseYear", "ShippingMethod", "PurchaseOrderCount", "Freight_USD", "AverageFreightPerOrder_USD"],
    "Co6": ["LocationID", "ProductionLocation", "RoutingOperationCount", "PlannedCost_USD", "ActualCost_USD",
            "CostVariance_USD"],
    "Co7": ["VendorID", "VendorName", "OrderedQuantity_Units", "ReceivedQuantity_Units", "RejectedQuantity_Units",
            "RemainingToReceive_Units"],
}
MODULE_CODES = {"sales": ["S1", "S2", "S3", "S4"], "customers": ["C1", "C2", "C3", "C4"],
                "revenue_loss": ["RL1", "RL2", "RL3", "RL4", "RL5"], "cost": [f"Co{i}" for i in range(1, 8)]}


def fake_value(column, n):
    from datetime import date as day
    if column.endswith(("Date",)):
        return day(2013, 3, 1 + n % 28)
    if column.endswith(("_USD", "Amount", "Value", "Customer", "PerYear", "_Percent")):
        return Decimal("1234.5") + n
    if column.endswith(("Year",)):
        return 2013
    if column.endswith(("Month",)):
        return 3
    if column.endswith(("ID", "Count", "Orders", "Customers", "Units", "Qty", "Sold", "Lines", "BelowCost")) \
            or column in ("CustomersWithOrders",):
        return 12345 + n
    return f"{column} {n}"


def fake_section(code, rows=1):
    return {"code": code, "title": f"{code} title", "note": "", "sql": f"SELECT {code}", "by_year": True,
            "columns": COLUMNS[code], "rows": [tuple(fake_value(c, n) for c in COLUMNS[code]) for n in range(rows)]}


def fake_report(page, year=None, only=None):
    return [fake_section(code) for code in MODULE_CODES[page] if not only or code == only]


FAKE_TOTALS = {"Orders": 31465, "SalesAmount": Decimal("109846381.40"), "GrossSales": Decimal("110373889.31"),
               "Discounts": Decimal("527507.94"), "NetSales": Decimal("109846381.40")}
# With new= the patch passes no extra argument, so it can sit on a whole test class.
fake_totals = patch("reports.views.queries.order_totals", new=lambda year=None: FAKE_TOTALS)


@fake_totals
class ModulePageTests(TestCase):
    databases = {"default"}

    def setUp(self):
        self.client.force_login(make_user("emp", "Employee"))

    @patch("reports.views.queries.module_report", side_effect=fake_report)
    def test_sales_page_shows_s1_to_s4(self, report):
        response = self.client.get("/sales/")
        for code in ("S1", "S2", "S3", "S4"):
            self.assertContains(response, code)
        report.assert_called_once_with("sales", None)

    @patch("reports.views.queries.module_report", side_effect=fake_report)
    def test_customers_page_shows_c1_to_c4(self, _):
        response = self.client.get("/customers/")
        for code in ("C1", "C2", "C3", "C4"):
            self.assertContains(response, code)

    @patch("reports.views.queries.module_report", side_effect=DatabaseError("server down"))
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

    @patch("reports.views.queries.module_report", side_effect=fake_report)
    def test_tables_format_numbers(self, _):
        response = self.client.get("/sales/")
        self.assertContains(response, '<td class="num">12,345</td>', html=True)
        self.assertContains(response, '<td class="num">1,234.50</td>', html=True)
        self.assertContains(response, '<td class="num">2013</td>', html=True)

    @patch("reports.views.queries.module_report", side_effect=fake_report)
    def test_current_page_is_marked_in_top_bar(self, _):
        html = self.client.get("/sales/").content.decode()
        self.assertIn('class="topbar"', html)
        self.assertRegex(html, r'href="/sales/"[^>]*aria-current="page"')
        self.assertIn("reports/app.css", html)

    # A wrong aw_app password raises InterfaceError, which is not a DatabaseError.
    @patch("reports.views.queries.module_report", side_effect=InterfaceError("Login failed for user"))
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

    @patch("reports.views.queries.module_report", side_effect=fake_report)
    def test_supervisor_opens_cost(self, _):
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
        self.assertEqual(t["head"], [("Order year", True), ("Orders", True), ("Sales amount (USD)", True),
                                     ("Name", False)])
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


@fake_totals
class DepartmentAccessTests(TestCase):
    databases = {"default"}

    def test_role_groups_get_page_permissions(self):
        emp, mgr = make_user("emp", "Employee"), make_user("mgr", "Manager")
        self.assertTrue(emp.has_perm("reports.view_sales"))
        self.assertFalse(emp.has_perm("reports.view_cost"))
        self.assertTrue(mgr.has_perm("reports.view_cost"))
        self.assertFalse(mgr.has_perm("reports.view_auditlog"))

    @patch("reports.views.queries.module_report", side_effect=fake_report)
    def test_department_user_opens_only_granted_pages(self, _):
        user = make_user("store")
        user.groups.add(make_department("Store staff", "view_dashboard", "view_sales"))
        self.client.force_login(user)
        self.assertEqual(self.client.get("/sales/").status_code, 200)
        self.assertEqual(self.client.get("/customers/").status_code, 403)
        self.assertEqual(self.client.get("/cost/").status_code, 403)

    @patch("reports.views.queries.module_report", side_effect=fake_report)
    def test_department_adds_to_role(self, _):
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

    @patch("reports.views.queries.module_report", side_effect=fake_report)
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


@fake_totals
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

    @patch("reports.views.queries.module_report", side_effect=fake_report)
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

    def test_audit_log_lists_django_admin_changes(self):
        root = make_user("root", is_superuser=True, is_staff=True)
        self.client.force_login(root)
        self.client.post("/admin/auth/group/add/", {"name": "Warehouse"})
        self.assertContains(self.client.get("/audit-log/"), "Added group Warehouse in Django admin")

    @patch("reports.views.queries.module_report", side_effect=fake_report)
    def test_topbar_link_only_with_permission(self, _):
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
        self.assertEqual(set(employee.permissions.values_list("codename", flat=True)), set(ROLE_PERMS["Employee"]))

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

    @patch("reports.queries.yearly_totals")
    @patch("reports.queries.dashboard_data")
    @patch("reports.queries.run", return_value=(["A"], [(1,)]))
    def test_runs_every_report_and_dashboard_query(self, run, dashboard, totals):
        from reports import queries
        out = StringIO()
        call_command("warmup", stdout=out)
        self.assertEqual([c.args[0] for c in run.call_args_list],
                         [sql for m in queries.MODULES.values() for _, _, _, sql in m["queries"]]
                         + [queries.ORDER_TOTALS])
        self.assertEqual([c.args[0] for c in dashboard.call_args_list], [None, 2011, 2012, 2013, 2014])
        totals.assert_called_once()
        text = out.getvalue()
        for label in ("sales", "customers", "revenue_loss", "cost", "Dashboard, all years", "Dashboard, 2013"):
            self.assertIn(label, text)
        self.assertIn("Ready", text)

    @patch("reports.queries.run", side_effect=InterfaceError("login failed"))
    def test_says_when_sql_server_is_unreachable(self, _):
        with self.assertRaisesMessage(CommandError, "SQL Server"):
            call_command("warmup", stdout=StringIO())


# --- Progress Report 3 -------------------------------------------------------------------------------------------

from reports import queries as q  # noqa: E402
from reports.models import AuditLog, KPITarget, ReportNote, SavedFilter  # noqa: E402
from reports.pages import build_chart, column_label, cost_kpis, revenue_loss_kpis, sales_kpis  # noqa: E402


class YearFilterTests(SimpleTestCase):
    """The Year filter swaps each dated table for the same table limited to one year."""

    def test_all_years_leaves_the_query_alone(self):
        sql = "SELECT 1 FROM Sales.SalesOrderHeader AS h"
        self.assertEqual(q.year_filtered(sql, None, q._ORDERS), (sql, []))

    def test_alias_forms_are_kept(self):
        for sql, alias in (("FROM Sales.SalesOrderHeader AS h WHERE 1=1", "AS h WHERE"),
                           ("FROM Sales.SalesOrderHeader h\\nINNER JOIN x", "AS h\\nINNER")):
            out, params = q.year_filtered(sql, 2013, q._ORDERS)
            self.assertIn("WHERE YEAR(OrderDate) = %s) " + alias, out)
            self.assertEqual(params, [2013])

    def test_table_without_alias_gets_one_and_keeps_the_next_keyword(self):
        out, params = q.year_filtered("SELECT CustomerID FROM Sales.SalesOrderHeader\\n    GROUP BY CustomerID",
                                      2012, q._ORDERS)
        self.assertIn(") AS SalesOrderHeader\\n    GROUP BY CustomerID", out)
        self.assertEqual(params, [2012])

    def test_lines_follow_their_orders_date(self):
        out, params = q.year_filtered("FROM Sales.SalesOrderDetail d JOIN Sales.SalesOrderHeader h ON 1=1",
                                      2014, q._ORDERS)
        self.assertIn("SalesOrderID IN (SELECT SalesOrderID FROM Sales.SalesOrderHeader WHERE YEAR(OrderDate) = %s)) AS d",
                      out)
        self.assertEqual(params, [2014, 2014])

    def test_work_order_is_not_mistaken_for_work_order_routing(self):
        out, params = q.year_filtered("FROM Production.WorkOrderRouting wor", 2013, q._PRODUCTION)
        self.assertIn("SELECT * FROM Production.WorkOrderRouting WHERE WorkOrderID IN", out)
        self.assertEqual(params, [2013])

    def test_every_module_query_gets_one_parameter_per_dated_table(self):
        for name, module in q.MODULES.items():
            pattern = q._table_pattern(module["rules"])
            for code, _, _, sql in module["queries"]:
                out, params = q.year_filtered(sql, 2013, module["rules"])
                self.assertEqual(out.count("%s"), len(params), code)
                self.assertEqual(len(params), len(pattern.findall(sql)), code)

    def test_cost_history_is_the_only_undated_query(self):
        undated = [code for module in q.MODULES.values() for code, _, _, sql in module["queries"]
                   if not q._table_pattern(module["rules"]).search(sql)]
        self.assertEqual(undated, ["Co4"])

    @patch("reports.queries.connections")
    def test_cte_starts_with_a_semicolon_when_it_has_parameters(self, connections):
        cursor = connections.__getitem__.return_value.cursor.return_value.__enter__.return_value
        cursor.description = [("A",)]
        cursor.fetchall.return_value = []
        q.run("WITH x AS (SELECT 1 AS A) SELECT A FROM x WHERE A = %s", [1])
        self.assertTrue(cursor.execute.call_args.args[0].startswith(";WITH"))
        q.run("WITH x AS (SELECT 1 AS A) SELECT A FROM x")
        self.assertTrue(cursor.execute.call_args.args[0].startswith("WITH"))

    def test_module_report_runs_each_query_with_the_year(self):
        with patch("reports.queries.run", return_value=(["A"], [(1,)])) as run:
            sections = q.module_report("sales", 2013)
        self.assertEqual([s["code"] for s in sections], ["S1", "S2", "S3", "S4"])
        # S2 reads two dated tables (orders and their lines), so it gets the year twice.
        self.assertEqual([call.args[1] for call in run.call_args_list], [[2013], [2013, 2013], [2013], [2013]])

    def test_module_report_only_runs_the_requested_query(self):
        with patch("reports.queries.run", return_value=(["A"], [(1,)])) as run:
            sections = q.module_report("cost", None, only="Co3")
        self.assertEqual([s["code"] for s in sections], ["Co3"])
        self.assertEqual(run.call_count, 1)

    def test_seasonality_uses_full_years_only(self):
        sql = dict((code, sql) for code, _, _, sql in q.SALES)["S4"]
        self.assertIn("BETWEEN 2012 AND 2013", sql)

    def test_order_totals_are_summed_once_for_the_year(self):
        row = (14182, Decimal("43622479.05"), Decimal("1"), Decimal("2"), Decimal("3"))
        with patch("reports.queries.run", return_value=(["Orders", "SalesAmount", "GrossSales", "Discounts",
                                                         "NetSales"], [row])) as run:
            totals = q.order_totals(2013)
        self.assertEqual(totals["SalesAmount"], Decimal("43622479.05"))
        # Every one of the 5 subqueries reads a dated table, so each gets the year.
        self.assertEqual(run.call_args.args[1], [2013] * 5)

    def test_yearly_totals_add_up_to_all_years(self):
        rows = [(2012, 10, Decimal("100")), (2013, 30, Decimal("300"))]
        with patch("reports.queries.run", return_value=(["Y", "O", "S"], rows)):
            totals = q.yearly_totals()
        self.assertEqual(totals[None], {"orders": 40, "total_sales": 400.0, "avg_order_value": 10.0})
        self.assertEqual(totals[2013]["avg_order_value"], 10.0)


class PagesHelperTests(SimpleTestCase):
    def test_column_labels_are_plain_with_units(self):
        self.assertEqual(column_label("GrossSales_USD"), "Gross sales (USD)")
        self.assertEqual(column_label("SalesAmount"), "Sales amount (USD)")
        self.assertEqual(column_label("RejectionRate_Percent"), "Rejection rate (%)")
        self.assertEqual(column_label("ScrapQuantity_Units"), "Scrap quantity (units)")
        self.assertEqual(column_label("SalesOrderID"), "Sales order ID")
        self.assertEqual(column_label("OrderYear"), "Order year")
        self.assertEqual(column_label("GrossSales_USD", unit=False), "Gross sales")

    def test_chart_adds_up_series(self):
        spec = {"title": "t", "type": "bar", "x": "Territory", "series": "Category", "y": "Sales", "sort": True}
        rows = [("A", "Bikes", Decimal("1")), ("B", "Bikes", Decimal("5")), ("A", "Clothing", Decimal("2")),
                ("A", "Bikes", Decimal("1"))]
        chart = build_chart(spec, ["Territory", "Category", "Sales"], rows)
        self.assertEqual(chart["labels"], ["B", "A"])
        self.assertEqual(chart["datasets"], [{"label": "Bikes", "data": [5.0, 2.0]},
                                             {"label": "Clothing", "data": [0.0, 2.0]}])
        json.dumps(chart)

    def test_chart_top_n_keeps_the_largest_nonzero(self):
        spec = {"title": "t", "type": "bar", "x": "Name", "y": "V", "top": 2}
        chart = build_chart(spec, ["Name", "V"], [("a", 1), ("b", 9), ("c", 5), ("d", 0)])
        self.assertEqual(chart["labels"], ["b", "c"])

    def test_chart_year_month_and_dates_become_month_labels(self):
        spec = {"title": "t", "type": "line", "x": ("Y", "M"), "series": "C", "y": "V"}
        chart = build_chart(spec, ["Y", "M", "C", "V"], [(2013, 1, "Online", 1), (2013, 12, "Online", 2)])
        self.assertEqual(chart["labels"], ["2013-01", "2013-12"])
        from datetime import date as day
        spec = {"title": "t", "type": "bar", "x": "D", "month": True, "y": "V"}
        chart = build_chart(spec, ["D", "V"], [(day(2013, 3, 1), 1), (day(2013, 3, 9), 2), (day(2013, 4, 1), 4)])
        self.assertEqual((chart["labels"], chart["datasets"][0]["data"]), (["2013-03", "2013-04"], [3.0, 4.0]))

    def test_chart_with_two_value_columns(self):
        spec = {"title": "t", "type": "bar", "x": "Year", "y": ["PlannedCost_USD", "ActualCost_USD"]}
        chart = build_chart(spec, ["Year", "PlannedCost_USD", "ActualCost_USD"], [(2013, 5, 6)])
        self.assertEqual([d["label"] for d in chart["datasets"]], ["Planned cost", "Actual cost"])

    def test_every_chart_matches_its_query_columns(self):
        from reports.pages import CHARTS
        for code, spec in CHARTS.items():
            xs = spec["x"] if isinstance(spec["x"], tuple) else (spec["x"],)
            ys = spec["y"] if isinstance(spec["y"], list) else [spec["y"]]
            for column in [*xs, *ys] + ([spec["series"]] if spec.get("series") else []):
                self.assertIn(column, COLUMNS[code], code)

    def test_sales_kpis_match_the_dashboard_figures(self):
        sections = {"S1": {"columns": COLUMNS["S1"], "rows": [(2013, 1, "Online", 10, Decimal("100"), 0),
                                                              (2013, 1, "Reseller", 30, Decimal("300"), 0)]},
                    "S4": {"columns": COLUMNS["S4"], "rows": [(3, "March", 1, 0, Decimal("50")),
                                                              (5, "May", 1, 0, Decimal("90"))]}}
        kpis = {k["label"]: k for k in sales_kpis(sections, FAKE_TOTALS)}
        self.assertEqual(kpis["Total sales"]["sub"], "109,846,381.40 USD")
        self.assertEqual(kpis["Orders"]["value"], "31,465")
        self.assertEqual(kpis["Average order value"]["value"], "$3,491.07")
        kpis = {k["label"]: k["value"] for k in kpis.values()}
        self.assertEqual(kpis["Best month (full years)"], "May")

    def test_revenue_loss_and_cost_kpis(self):
        sections = {"RL1": {"columns": COLUMNS["RL1"], "rows": [(2013, 1, "Online", 1, 200, 20, 180)]},
                    "RL4": {"columns": COLUMNS["RL4"], "rows": [(1, "x", 3, 4, Decimal("12.5"))]}}
        totals = {"GrossSales": Decimal("200"), "Discounts": Decimal("20"), "NetSales": Decimal("180")}
        kpis = {k["label"]: k for k in revenue_loss_kpis(sections, totals)}
        self.assertEqual(kpis["Discounts given"]["sub"], "10.0% of gross sales")
        self.assertEqual(kpis["Net sales"]["sub"], "180.00 USD, the same as total sales")
        self.assertEqual(kpis["Below-cost shortfall"]["sub"], "3 lines sold below cost")
        sections = {"Co1": {"columns": COLUMNS["Co1"], "rows": [(2013, 10, 10, 0, 1)]},
                    "Co2": {"columns": COLUMNS["Co2"], "rows": [(2013, "r", 2, 7)]},
                    "Co3": {"columns": COLUMNS["Co3"], "rows": [(1, "v", 200, 5, 2.5)]},
                    "Co5": {"columns": COLUMNS["Co5"], "rows": [(2013, "s", 4, 100, 25)]}}
        kpis = {k["label"]: k["value"] for k in cost_kpis(sections)}
        self.assertEqual((kpis["Scrapped units"], kpis["Vendor rejection rate"]), ("7", "2.5%"))


@fake_totals
class ReportPageTests(TestCase):
    databases = {"default"}

    def setUp(self):
        self.client.force_login(make_user("mgr", "Manager"))

    @patch("reports.views.queries.module_report", side_effect=fake_report)
    def test_every_report_page_has_kpis_charts_and_tables(self, _):
        for url, codes in (("/sales/", MODULE_CODES["sales"]), ("/customers/", MODULE_CODES["customers"]),
                           ("/revenue-loss/", MODULE_CODES["revenue_loss"]), ("/cost/", MODULE_CODES["cost"])):
            response = self.client.get(url)
            self.assertContains(response, 'class="card kpi-strip"')
            self.assertContains(response, 'class="chart-grid"')
            for code in codes:
                self.assertContains(response, f'id="{code}"')
                self.assertContains(response, f"export={code}")

    @patch("reports.views.queries.module_report", side_effect=fake_report)
    def test_year_filter_reaches_the_queries(self, report):
        self.client.get("/revenue-loss/?year=2012")
        report.assert_called_once_with("revenue_loss", 2012)

    @patch("reports.views.queries.module_report", side_effect=fake_report)
    def test_chart_data_is_on_the_page(self, _):
        response = self.client.get("/sales/")
        self.assertContains(response, 'id="chart-data-S1"')
        self.assertContains(response, 'data-png="chart-S1"')

    @patch("reports.views.queries.module_report", side_effect=fake_report)
    def test_tables_are_scrollable_and_filterable(self, _):
        response = self.client.get("/sales/")
        self.assertContains(response, 'class="table-scroll"')
        self.assertContains(response, "data-search")
        self.assertContains(response, "Sales amount (USD)")

    @patch("reports.views.queries.module_report", side_effect=fake_report)
    def test_csv_export_has_every_row_and_is_logged(self, report):
        response = self.client.get("/sales/?year=2013&export=S2")
        report.assert_called_once_with("sales", 2013, only="S2")
        self.assertEqual(response["Content-Type"], "text/csv; charset=utf-8")
        self.assertIn('filename="S2_2013.csv"', response["Content-Disposition"])
        text = response.content.decode("utf-8-sig")
        self.assertTrue(text.startswith("Region,Territory,Category,Orders,Units sold,Sales amount (USD)"))
        entry = AuditLog.objects.get(action="export")
        self.assertEqual(entry.detail, "Downloaded S2 · 2013 as CSV")
        self.assertFalse(AuditLog.objects.filter(action="page_view").exists())

    @patch("reports.views.queries.module_report", return_value=[])
    def test_unknown_export_is_404(self, _):
        self.assertEqual(self.client.get("/sales/?export=XX").status_code, 404)

    def test_employee_cannot_export_cost(self):
        self.client.force_login(make_user("emp", "Employee"))
        self.assertEqual(self.client.get("/cost/?export=Co1").status_code, 403)

    @patch("reports.views.queries.module_report")
    def test_long_tables_show_their_largest_rows(self, report):
        section = fake_section("RL2", rows=600)
        report.return_value = [section] + [fake_section(c) for c in ("RL1", "RL3", "RL4", "RL5")]
        response = self.client.get("/revenue-loss/")
        self.assertContains(response, "Showing the 500 largest of 600 rows")
        self.assertEqual(len(response.context["sections"][0]["table"]["rows"]), 500)
        # Largest shortfall first.
        self.assertEqual(response.context["sections"][0]["table"]["rows"][0][-1][0], "1,833.50")


class DashboardPR3Tests(TestCase):
    databases = {"default"}

    @patch("reports.views.queries.dashboard_data", return_value=REAL_DASHBOARD)
    def test_territory_csv(self, _):
        self.client.force_login(make_user("emp", "Employee"))
        response = self.client.get("/?export=territories")
        text = response.content.decode("utf-8-sig")
        self.assertIn("Territory,Region,Orders,Sales amount (USD)", text)
        self.assertIn("Southwest,North America,6224,24184000.00", text)

    @patch("reports.views.queries.dashboard_data", return_value=REAL_DASHBOARD)
    def test_targets_show_for_manager_not_employee(self, _):
        KPITarget.objects.create(metric="total_sales", year=None, target=Decimal("100000000"))
        self.client.force_login(make_user("mgr", "Manager"))
        response = self.client.get("/")
        self.assertContains(response, "Target met")
        self.assertContains(response, "109.8% of $100.00M")
        self.client.force_login(make_user("emp", "Employee"))
        self.assertNotContains(self.client.get("/"), "Target met")

    @patch("reports.views.queries.dashboard_data", return_value=REAL_DASHBOARD)
    def test_dashboard_charts_are_in_two_columns_with_png(self, _):
        self.client.force_login(make_user("emp", "Employee"))
        response = self.client.get("/")
        self.assertContains(response, 'class="chart-grid"')
        self.assertContains(response, 'data-png="types-chart"')
        self.assertContains(response, 'data-png="categories-chart"')


class KPITargetPageTests(TestCase):
    databases = {"default"}

    def setUp(self):
        totals = patch("reports.views.queries.yearly_totals", return_value={
            None: {"orders": 31465, "total_sales": 109846381.4, "avg_order_value": 3491.07},
            2013: {"orders": 14182, "total_sales": 43622479.05, "avg_order_value": 3075.9}})
        totals.start()
        self.addCleanup(totals.stop)

    def test_manager_adds_and_edits_a_target(self):
        self.client.force_login(make_user("mgr", "Manager"))
        response = self.client.post("/kpi-targets/", {"metric": "total_sales", "year": "2013", "target": "45000000"})
        self.assertRedirects(response, "/kpi-targets/")
        target = KPITarget.objects.get()
        page = self.client.get("/kpi-targets/")
        self.assertContains(page, "96.9%")
        self.assertContains(page, "All years")
        self.assertContains(page, "Below target")
        self.client.post(f"/kpi-targets/{target.pk}/", {"metric": "total_sales", "year": "2013", "target": "40000000"})
        target.refresh_from_db()
        self.assertEqual(target.target, Decimal("40000000"))
        self.assertTrue(AuditLog.objects.filter(action="change", detail__contains="KPI target").exists())

    def test_one_target_per_figure_and_year(self):
        self.client.force_login(make_user("mgr", "Manager"))
        KPITarget.objects.create(metric="orders", year=2013, target=1)
        response = self.client.post("/kpi-targets/", {"metric": "orders", "year": "2013", "target": "5"})
        self.assertContains(response, "already a target for this figure and year")
        KPITarget.objects.create(metric="orders", year=None, target=1)
        response = self.client.post("/kpi-targets/", {"metric": "orders", "year": "", "target": "5"})
        self.assertContains(response, "already a target for this figure and year")
        self.assertEqual(KPITarget.objects.count(), 2)

    def test_target_must_be_positive(self):
        self.client.force_login(make_user("mgr", "Manager"))
        self.client.post("/kpi-targets/", {"metric": "orders", "year": "", "target": "0"})
        self.assertFalse(KPITarget.objects.exists())

    def test_supervisor_views_but_cannot_add(self):
        self.client.force_login(make_user("sup", "Supervisor"))
        response = self.client.get("/kpi-targets/")
        self.assertEqual(response.status_code, 200)
        self.assertNotContains(response, "Add target")
        self.assertEqual(self.client.post("/kpi-targets/", {"metric": "orders", "target": "5"}).status_code, 403)

    def test_employee_has_no_access(self):
        self.client.force_login(make_user("emp", "Employee"))
        self.assertEqual(self.client.get("/kpi-targets/").status_code, 403)

    def test_only_administrator_deletes(self):
        target = KPITarget.objects.create(metric="orders", year=2013, target=1)
        self.client.force_login(make_user("mgr", "Manager"))
        self.assertEqual(self.client.post(f"/kpi-targets/{target.pk}/delete/").status_code, 403)
        self.client.force_login(make_user("adm", "Administrator"))
        self.client.post(f"/kpi-targets/{target.pk}/delete/")
        self.assertFalse(KPITarget.objects.exists())


@fake_totals
@patch("reports.views.queries.module_report", side_effect=fake_report)
class NoteTests(TestCase):
    databases = {"default"}

    def test_supervisor_adds_and_edits_but_cannot_delete(self, _):
        self.client.force_login(make_user("sup", "Supervisor"))
        self.client.post("/notes/sales/add/", {"text": "Reseller sales peak in March.", "next": "/sales/?year=2013"})
        note = ReportNote.objects.get()
        self.assertEqual((note.page, note.author.username), ("sales", "sup"))
        self.assertContains(self.client.get("/sales/"), "Reseller sales peak in March.")
        self.client.post(f"/notes/{note.pk}/edit/", {"text": "Edited."})
        note.refresh_from_db()
        self.assertEqual(note.text, "Edited.")
        self.assertEqual(self.client.post(f"/notes/{note.pk}/delete/").status_code, 403)

    def test_manager_deletes(self, _):
        note = ReportNote.objects.create(page="sales", text="x")
        self.client.force_login(make_user("mgr", "Manager"))
        self.client.post(f"/notes/{note.pk}/delete/")
        self.assertFalse(ReportNote.objects.exists())

    def test_employee_reads_notes_without_a_form(self, _):
        ReportNote.objects.create(page="sales", text="Visible to employees.")
        self.client.force_login(make_user("emp", "Employee"))
        response = self.client.get("/sales/")
        self.assertContains(response, "Visible to employees.")
        self.assertNotContains(response, "Add note")
        self.assertEqual(self.client.post("/notes/sales/add/", {"text": "x"}).status_code, 403)

    def test_no_note_on_a_page_you_cannot_open(self, _):
        user = make_user("emp", "Employee")
        user.groups.add(make_department("Writers", "add_reportnote"))
        self.client.force_login(user)
        self.assertEqual(self.client.post("/notes/cost/add/", {"text": "x"}).status_code, 403)

    def test_redirect_stays_on_this_site(self, _):
        self.client.force_login(make_user("sup", "Supervisor"))
        response = self.client.post("/notes/sales/add/", {"text": "x", "next": "https://evil.example/"})
        self.assertRedirects(response, "/sales/", fetch_redirect_response=False)


class SavedViewTests(TestCase):
    databases = {"default"}

    def test_save_open_rename_and_delete_own_view(self):
        user = make_user("emp", "Employee")
        self.client.force_login(user)
        response = self.client.post("/saved-views/sales/add/", {"name": "2013 review", "year": "2013"})
        self.assertRedirects(response, "/sales/?year=2013", fetch_redirect_response=False)
        view = SavedFilter.objects.get()
        self.assertEqual((view.user, view.year, view.query), (user, 2013, "?year=2013"))
        self.assertContains(self.client.get("/saved-views/"), "/sales/?year=2013")
        self.client.post("/saved-views/", {"id": view.pk, "name": "Renamed"})
        view.refresh_from_db()
        self.assertEqual(view.name, "Renamed")
        self.client.post("/saved-views/", {"id": view.pk, "name": "Renamed", "delete": "1"})
        self.assertFalse(SavedFilter.objects.exists())

    def test_other_users_views_are_hidden_and_untouchable(self):
        other = SavedFilter.objects.create(user=make_user("mgr", "Manager"), page="sales", name="Mine")
        self.client.force_login(make_user("emp", "Employee"))
        self.assertNotContains(self.client.get("/saved-views/"), "Mine")
        self.assertEqual(self.client.post("/saved-views/", {"id": other.pk, "delete": "1"}).status_code, 404)

    def test_cannot_save_a_view_of_a_page_you_cannot_open(self):
        self.client.force_login(make_user("emp", "Employee"))
        self.assertEqual(self.client.post("/saved-views/cost/add/", {"name": "x"}).status_code, 403)


class UserManagementTests(TestCase):
    databases = {"default"}

    def setUp(self):
        self.admin = make_user("adm", "Administrator")
        self.client.force_login(self.admin)

    def test_only_user_managers_open_the_page(self):
        self.assertContains(self.client.get("/users/"), "adm")
        self.client.force_login(make_user("mgr", "Manager"))
        self.assertEqual(self.client.get("/users/").status_code, 403)
        self.assertEqual(self.client.get("/users/new/").status_code, 403)

    def test_add_user_with_role_and_department(self):
        dept = make_department("Store staff", "view_dashboard", "view_sales")
        response = self.client.post("/users/new/", {"username": "cashier2", "first_name": "Ana", "role": "Employee",
                                                    "departments": [dept.pk], "password": "long-enough-1",
                                                    "is_active": "on"})
        self.assertRedirects(response, "/users/")
        user = User.objects.get(username="cashier2")
        self.assertEqual((user_role(user), user_department(user)), ("Employee", "Store staff"))
        self.assertTrue(user.check_password("long-enough-1"))
        self.assertTrue(AuditLog.objects.filter(detail="Added user cashier2 (Employee + Store staff)").exists())

    def test_new_user_needs_a_password_of_8(self):
        self.client.post("/users/new/", {"username": "x", "password": "short", "is_active": "on"})
        self.assertFalse(User.objects.filter(username="x").exists())

    def test_edit_keeps_password_when_blank_and_deactivates(self):
        person = make_user("emp", "Employee")
        self.client.post(f"/users/{person.pk}/", {"username": "emp", "role": "Supervisor", "password": ""})
        person.refresh_from_db()
        self.assertTrue(person.check_password("pw"))
        self.assertFalse(person.is_active)
        self.assertEqual(user_role(person), "Supervisor")

    def test_cannot_lock_yourself_out(self):
        response = self.client.post(f"/users/{self.admin.pk}/", {"username": "adm", "role": "Administrator"})
        self.assertContains(response, "deactivate your own account")
        response = self.client.post(f"/users/{self.admin.pk}/", {"username": "adm", "role": "Employee",
                                                                  "is_active": "on"})
        self.assertContains(response, "remove your own permission to manage users")
        self.client.post(f"/users/{self.admin.pk}/delete/")
        self.assertTrue(User.objects.filter(pk=self.admin.pk).exists())

    def test_only_a_superuser_changes_a_superuser(self):
        root = make_user("root", is_superuser=True)
        self.assertEqual(self.client.get(f"/users/{root.pk}/").status_code, 403)
        self.assertEqual(self.client.post(f"/users/{root.pk}/", {"username": "root", "password": "taken-over-1"}).status_code, 403)
        self.assertEqual(self.client.post(f"/users/{root.pk}/delete/").status_code, 403)
        root.refresh_from_db()
        self.assertTrue(root.check_password("pw"))
        self.client.force_login(make_user("root2", is_superuser=True))
        self.assertEqual(self.client.get(f"/users/{root.pk}/").status_code, 200)

    def test_delete_another_user(self):
        person = make_user("emp", "Employee")
        self.client.post(f"/users/{person.pk}/delete/")
        self.assertFalse(User.objects.filter(pk=person.pk).exists())
        self.assertTrue(AuditLog.objects.filter(detail="Deleted user emp").exists())


class AccessPageTests(TestCase):
    """Roles and access is its own page, separate from User management."""
    databases = {"default"}

    def setUp(self):
        make_user("emp", "Employee")
        self.client.force_login(make_user("adm", "Administrator"))

    def matrix_post(self, changes):
        """The current matrix as the form would send it, with changes applied: {(group, codename): bool}."""
        from reports.views import MANAGED
        data = {"groups": [str(g.pk) for g in Group.objects.all()]}
        for g in Group.objects.all():
            held = set(g.permissions.values_list("codename", flat=True))
            for code in MANAGED:
                if changes.get((g.name, code), code in held):
                    data[f"p-{g.pk}-{code}"] = "on"
        return data

    def test_list_shows_groups_and_no_switches_until_one_is_opened(self):
        response = self.client.get("/access/")
        for text in ("Administrator", "Employee", "Edit access"):
            self.assertContains(response, text)
        self.assertNotContains(response, 'role="switch"')

    def test_opening_a_group_shows_only_its_switches(self):
        employee = Group.objects.get(name="Employee")
        response = self.client.get(f"/access/?group={employee.pk}")
        for text in ("Access for Employee", "Revenue and Loss", "KPI targets", "Report notes", "Audit log"):
            self.assertContains(response, text)
        names = set(re.findall(r'name="p-(\d+)-', response.content.decode()))
        self.assertEqual(names, {str(employee.pk)})
        self.assertEqual(self.client.get("/access/?group=abc").status_code, 200)

    def test_saving_one_group_leaves_the_others_alone(self):
        employee = Group.objects.get(name="Employee")
        admin = Group.objects.get(name="Administrator")
        before = set(admin.permissions.values_list("codename", flat=True))
        response = self.client.post("/access/", {"groups": [str(employee.pk)], f"p-{employee.pk}-view_cost": "on"})
        self.assertRedirects(response, f"/access/?group={employee.pk}")
        self.assertEqual(set(employee.permissions.values_list("codename", flat=True)), {"view_cost"})
        self.assertEqual(set(admin.permissions.values_list("codename", flat=True)), before)

    def test_grant_and_remove_a_page(self):
        self.client.post("/access/", self.matrix_post({("Employee", "view_cost"): True,
                                                       ("Employee", "view_sales"): False}))
        employee = Group.objects.get(name="Employee")
        codes = set(employee.permissions.values_list("codename", flat=True))
        self.assertIn("view_cost", codes)
        self.assertNotIn("view_sales", codes)
        self.assertTrue(AuditLog.objects.filter(detail__startswith="Access for Employee").exists())

    def test_administrator_keeps_user_and_access_management(self):
        self.client.post("/access/", self.matrix_post({("Administrator", "manage_users"): False,
                                                       ("Administrator", "manage_access"): False}))
        admin = Group.objects.get(name="Administrator")
        self.assertTrue(admin.permissions.filter(codename="manage_access").exists())
        self.assertTrue(admin.permissions.filter(codename="manage_users").exists())

    def test_add_and_delete_a_department(self):
        self.client.post("/access/departments/add/", {"name": "Warehouse"})
        group = Group.objects.get(name="Warehouse")
        self.client.post(f"/access/departments/{group.pk}/delete/")
        self.assertFalse(Group.objects.filter(name="Warehouse").exists())

    def test_role_names_cannot_be_departments_or_deleted(self):
        before = Group.objects.filter(name="Manager").count()
        response = self.client.post("/access/departments/add/", {"name": "Manager"}, follow=True)
        self.assertContains(response, "role name")
        self.assertEqual(Group.objects.filter(name="Manager").count(), before)
        employee = Group.objects.get(name="Employee")
        self.assertEqual(self.client.post(f"/access/departments/{employee.pk}/delete/").status_code, 403)

    def test_manager_cannot_open_access(self):
        self.client.force_login(make_user("mgr", "Manager"))
        self.assertEqual(self.client.get("/access/").status_code, 403)


class RoleDefaultsTests(TestCase):
    databases = {"default"}

    def test_matrix_defaults(self):
        users = {r: make_user(r.lower(), r) for r in ("Administrator", "Manager", "Supervisor", "Employee")}
        expect = {
            "reports.add_kpitarget": {"Administrator", "Manager"},
            "reports.view_kpitarget": {"Administrator", "Manager", "Supervisor"},
            "reports.delete_kpitarget": {"Administrator"},
            "reports.view_reportnote": {"Administrator", "Manager", "Supervisor", "Employee"},
            "reports.change_reportnote": {"Administrator", "Manager", "Supervisor"},
            "reports.delete_reportnote": {"Administrator", "Manager"},
            "reports.manage_users": {"Administrator"},
            "reports.view_cost": {"Administrator", "Manager", "Supervisor"},
        }
        for perm, roles in expect.items():
            self.assertEqual({r for r, u in users.items() if u.has_perm(perm)}, roles, perm)

    def test_new_feature_is_added_to_an_existing_role(self):
        employee = Group.objects.get_or_create(name="Employee")[0]
        employee.permissions.set(page_permissions_for("view_dashboard"))
        ensure_role_groups()
        self.assertTrue(employee.permissions.filter(codename="view_reportnote").exists())
        # The pages feature already had a permission, so it was left as it was.
        self.assertFalse(employee.permissions.filter(codename="view_sales").exists())


def page_permissions_for(*codenames):
    from reports.roles import page_permissions
    return page_permissions(codenames)


class ErrorPageTests(TestCase):
    databases = {"default"}

    def test_404_uses_the_app_page(self):
        self.client.force_login(make_user("emp", "Employee"))
        response = self.client.get("/no-such-page/")
        self.assertContains(response, "Page not found", status_code=404)

    def test_static_files_are_served_with_debug_off(self):
        response = self.client.get("/static/reports/app.js")
        self.assertEqual(response.status_code, 200)

    @patch.dict(os.environ, {"DEMO_PASSWORD": "demo-pass-123"})
    def test_seed_adds_example_targets_once(self):
        call_command("seed_roles", stdout=StringIO())
        call_command("seed_roles", stdout=StringIO())
        self.assertEqual(KPITarget.objects.count(), 4)


class ServerErrorLoggingTests(SimpleTestCase):
    """The 500 page says the details are in the terminal; with debug off that is only true if they're logged there."""

    def test_crashes_and_app_errors_are_printed_in_the_terminal(self):
        import logging
        for name in ("django.request", "reports"):
            handlers = logging.getLogger(name).handlers
            self.assertTrue(any(type(h) is logging.StreamHandler for h in handlers), name)

    def test_server_refuses_to_start_without_the_sql_server_driver(self):
        from reports.apps import sql_server_driver_check
        self.assertEqual(sql_server_driver_check(None), [])
        with patch("reports.apps.find_spec", return_value=None):
            errors = sql_server_driver_check(None)
        self.assertEqual([e.id for e in errors], ["reports.E001"])
        self.assertIn(".venv", errors[0].hint)


class ReviewFixesPR3Tests(TestCase):
    databases = {"default"}

    def test_renaming_a_saved_view_to_a_used_name_is_refused(self):
        user = make_user("emp", "Employee")
        SavedFilter.objects.create(user=user, page="sales", name="Q1")
        q2 = SavedFilter.objects.create(user=user, page="sales", name="Q2")
        self.client.force_login(user)
        response = self.client.post("/saved-views/", {"id": q2.pk, "name": "Q1"}, follow=True)
        self.assertContains(response, "already used on this page")
        q2.refresh_from_db()
        self.assertEqual(q2.name, "Q2")

    def test_non_numeric_saved_view_id_is_404(self):
        self.client.force_login(make_user("emp", "Employee"))
        self.assertEqual(self.client.post("/saved-views/", {"id": "abc", "delete": "1"}).status_code, 404)

    def test_stale_access_form_leaves_a_new_department_alone(self):
        self.client.force_login(make_user("adm", "Administrator"))
        shown = [str(g.pk) for g in Group.objects.all()]
        new = make_department("Warehouse", "view_dashboard")
        self.client.post("/access/", {"groups": shown})
        self.assertTrue(new.permissions.filter(codename="view_dashboard").exists())

    def test_department_user_manager_can_edit_themselves(self):
        hr = make_department("HR", "manage_users")
        me = make_user("hr1")
        me.groups.add(hr)
        self.client.force_login(me)
        response = self.client.post(f"/users/{me.pk}/", {"username": "hr1", "last_name": "Cruz",
                                                          "departments": [hr.pk], "is_active": "on"})
        self.assertRedirects(response, "/users/")
        response = self.client.post(f"/users/{me.pk}/", {"username": "hr1", "is_active": "on"})
        self.assertContains(response, "remove your own permission to manage users")

    def test_superuser_row_has_no_buttons_for_other_managers(self):
        root = make_user("root", is_superuser=True)
        self.client.force_login(make_user("adm", "Administrator"))
        self.assertNotContains(self.client.get("/users/"), f"/users/{root.pk}/delete/")


class GeminiReviewTests(TestCase):
    """Fixes from the PR3 review: Administrator accounts, saved views menu, SQL shown, charts, home page."""
    databases = {"default"}

    def setUp(self):
        ensure_role_groups()
        hr = make_department("HR", "manage_users")
        self.hr = make_user("hr1")
        self.hr.groups.add(hr)
        self.admin = make_user("adm", "Administrator")

    def test_user_manager_who_is_not_an_administrator_cannot_hand_out_administrator(self):
        self.client.force_login(self.hr)
        self.assertNotContains(self.client.get("/users/new/"), 'value="Administrator"')
        response = self.client.post("/users/new/", {"username": "sneaky", "password": "longenough1",
                                                    "role": "Administrator", "is_active": "on"})
        self.assertEqual(response.status_code, 200)
        self.assertFalse(User.objects.filter(username="sneaky").exists())

    def test_user_manager_who_is_not_an_administrator_cannot_edit_an_administrator(self):
        self.client.force_login(self.hr)
        self.assertEqual(self.client.get(f"/users/{self.admin.pk}/").status_code, 403)
        self.assertEqual(self.client.post(f"/users/{self.admin.pk}/delete/").status_code, 403)
        self.assertNotContains(self.client.get("/users/"), f'href="/users/{self.admin.pk}/"')

    def test_administrator_can_still_hand_out_administrator(self):
        self.client.force_login(self.admin)
        self.client.post("/users/new/", {"username": "boss2", "password": "longenough1",
                                         "role": "Administrator", "is_active": "on"})
        self.assertEqual(user_role(User.objects.get(username="boss2")), "Administrator")

    def test_saved_views_table_has_no_scroll_box_to_cut_off_the_rename_menu(self):
        manager = make_user("m1", "Manager")
        SavedFilter.objects.create(user=manager, page="sales", name="2013 view", year=2013)
        self.client.force_login(manager)
        response = self.client.get("/saved-views/")
        self.assertContains(response, "Rename")
        self.assertNotContains(response, 'class="table-scroll"')

    def test_user_with_only_roles_and_access_lands_on_that_page(self):
        person = make_user("rbac1")
        person.groups.add(make_department("Security", "manage_access"))
        self.client.force_login(person)
        self.assertRedirects(self.client.get("/"), "/access/")


class GeminiReviewChartTests(SimpleTestCase):
    def test_shown_sql_is_the_year_filtered_query_that_ran(self):
        with patch("reports.queries.run", return_value=([], [])):
            s = q.module_report("sales", 2013, only="S1")[0]
            self.assertIn("YEAR(OrderDate) = 2013", s["sql"])
            self.assertNotIn("%s", s["sql"])
            self.assertNotIn("= 2013", q.module_report("sales", None, only="S1")[0]["sql"])

    def test_months_with_no_rows_become_zero_when_asked(self):
        from datetime import date
        spec = {"title": "t", "type": "line", "x": "d", "month": True, "y": "v", "fill_months": True}
        chart = build_chart(spec, ["d", "v"], [(date(2011, 11, 3), 5), (date(2012, 2, 1), 7)])
        self.assertEqual(chart["labels"], ["2011-11", "2011-12", "2012-01", "2012-02"])
        self.assertEqual(chart["datasets"][0]["data"], [5, 0, 0, 7])

    def test_columns_keep_their_height_and_co1_explains_equal_bars(self):
        from reports.pages import CHARTS
        rows = [(2012, 10.0, 10.0)]
        chart = build_chart(CHARTS["Co1"], ["ProductionYear", "PlannedCost_USD", "ActualCost_USD"], rows)
        self.assertTrue(chart["fixed"])
        self.assertIn("variance is $0.00", chart["note"])
        self.assertFalse(build_chart(CHARTS["Co2"], ["ScrapReason", "ScrapQuantity_Units"], [("x", 1)])["fixed"])
