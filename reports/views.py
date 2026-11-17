from django.db import DatabaseError, connections
from django.shortcuts import render

from reports import queries
from reports.roles import FINANCE_ROLES, ROLES, role_required


@role_required(*ROLES)
def connection_check(request):
    """Proof for PR1/PR2: Django reads real AdventureWorks rows through the read only aw_app login."""
    try:
        with connections["adventureworks"].cursor() as cursor:
            cursor.execute("SELECT COUNT(*) FROM Sales.SalesOrderHeader")
            total_orders = cursor.fetchone()[0]
            cursor.execute(
                "SELECT TOP 10 SalesOrderID, OrderDate, TotalDue "
                "FROM Sales.SalesOrderHeader ORDER BY SalesOrderID"
            )
            rows = cursor.fetchall()
    except DatabaseError:
        return render(request, "reports/db_error.html", status=503)
    return render(request, "reports/connection_check.html", {"total_orders": total_orders, "rows": rows})


@role_required(*ROLES)
def dashboard(request):
    year = queries.parse_year(request.GET.get("year"))
    try:
        data = queries.dashboard_data(year)
    except DatabaseError:
        return render(request, "reports/db_error.html", status=503)
    return render(request, "reports/dashboard.html", {"data": data, "year": year, "years": queries.YEARS})


def _module(request, heading, report):
    try:
        sections = report()
    except DatabaseError:
        return render(request, "reports/db_error.html", status=503)
    return render(request, "reports/module.html", {"heading": heading, "sections": sections})


@role_required(*ROLES)
def sales(request):
    return _module(request, "Sales", queries.sales_report)


@role_required(*ROLES)
def customers(request):
    return _module(request, "Customer Profile", queries.customer_report)


# From the limitations log in the master doc.
FINANCE_LIMITS = [
    "No returns, refunds or cancellations exist in the data, so loss covers discounts, sales below cost and scrap only.",
    "No operating expenses (salaries, rent), so net profit is not calculated.",
    "64 of 121,317 sold lines have no product cost for their order date; they are left out of cost and margin figures.",
    "Scrap is recorded in units only; any money value is an estimate at standard cost.",
    "Planned cost equals actual cost on all 67,131 WorkOrderRouting records, so no production cost variance is reported.",
]


def _prepared(request, heading, filename):
    return render(request, "reports/prepared.html", {
        "heading": heading, "limitations": FINANCE_LIMITS, "prepared": queries.prepared_queries(filename)})


@role_required(*FINANCE_ROLES)
def revenue_loss(request):
    return _prepared(request, "Revenue and Loss", "04_revenue_and_loss_samples.sql")


@role_required(*FINANCE_ROLES)
def cost(request):
    return _prepared(request, "Cost", "05_cost_samples.sql")
