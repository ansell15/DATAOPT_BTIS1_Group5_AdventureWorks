import logging
from datetime import date
from decimal import Decimal

# Error, not DatabaseError: a wrong aw_app password raises InterfaceError, which isn't a DatabaseError.
from django.db import Error, connections
from django.contrib.admin.models import LogEntry
from django.core.paginator import Paginator
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.shortcuts import redirect, render

from reports import queries
from reports.models import AuditLog
from reports.roles import access_required

logger = logging.getLogger(__name__)


def _db_unavailable(request):
    # Log the cause so it shows in the runserver console; the page itself stays friendly.
    logger.exception("AdventureWorks query failed on %s", request.path)
    return render(request, "reports/db_error.html", status=503)


def usd_compact(value):
    """$109.85M style, for the KPI cards and chart legends."""
    value = float(value)
    # Move up a unit only when the smaller unit would print 1,000: 999,950 reads $1.00M, 996,000 stays $996.0K.
    # The last number is the smaller unit's precision as round() digits (M shows 0.01M = 10^4, K shows 0.1K = 10^2).
    for size, suffix, digits, smaller in ((1e9, "B", 2, -4), (1e6, "M", 2, -2), (1e3, "K", 1, 0)):
        if round(value, smaller) >= size:
            return f"${value / size:,.{digits}f}{suffix}"
    return f"${value:,.0f}"


def bars(labels, values):
    """Rows for a chart legend or bar list: amount, exact amount, share of the total, width against the largest."""
    total, top = sum(values), max(values, default=0)
    rows = []
    for label, value in zip(labels, values):
        pct = round(value / total * 100, 1) if total else 0.0
        rows.append({"label": label, "amount": usd_compact(value), "exact": f"{value:,.2f}", "pct": pct,
                     "share": f"{pct:.1f}%", "width": round(value / top * 100, 1) if top else 0.0})
    return rows


def _is_number(value):
    return isinstance(value, (int, float, Decimal)) and not isinstance(value, bool)


def table(columns, rows):
    """A query result ready to print: amounts to 2 decimals, separators on big counts, numbers flagged for right alignment."""
    numeric = []
    for i in range(len(columns)):
        values = [row[i] for row in rows if row[i] is not None]
        numeric.append(bool(values) and _is_number(values[0]))
    # Counts get separators; years, months and IDs stay plain (2013, not 2,013).
    grouped = [not name.endswith(("Year", "Month", "ID")) for name in columns]

    def cell(value, i):
        if value is None:
            return ""
        if isinstance(value, (Decimal, float)):
            return f"{value:,.2f}"
        if _is_number(value):
            return f"{value:,}" if grouped[i] else str(value)
        if isinstance(value, date):
            return value.isoformat()
        return str(value)

    return {"head": list(zip(columns, numeric)),
            "rows": [[(cell(v, i), numeric[i]) for i, v in enumerate(row)] for row in rows]}


@access_required("reports.view_dashboard")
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
    except Error:
        return _db_unavailable(request)
    return render(request, "reports/connection_check.html", {"total_orders": total_orders, "rows": rows})


# Menu order. A department without the dashboard lands on its first page instead of a 403 after sign-in.
HOME_PAGES = [("reports.view_sales", "sales"), ("reports.view_customers", "customers"),
              ("reports.view_revenue_loss", "revenue_loss"), ("reports.view_cost", "cost"),
              ("reports.view_auditlog", "audit_log")]


@login_required
def dashboard(request):
    if not request.user.has_perm("reports.view_dashboard"):
        for perm, name in HOME_PAGES:
            if request.user.has_perm(perm):
                return redirect(name)
        raise PermissionDenied
    year = queries.parse_year(request.GET.get("year"))
    try:
        data = queries.dashboard_data(year)
    except Error:
        return _db_unavailable(request)
    total, orders = data["total_sales"], data["orders"]
    types = sorted(zip(data["customer_types"]["labels"], data["customer_types"]["sales"]), key=lambda t: -t[1])
    categories = bars(data["categories"]["labels"], data["categories"]["sales"])
    terr = data["territories"]
    return render(request, "reports/dashboard.html", {
        "data": data, "year": year, "years": queries.YEARS,
        "period": str(year) if year else "All years",
        "total_short": usd_compact(total),
        "avg_order": f"${total / orders:,.2f}" if orders else "—",
        "categories": categories,
        "top": categories[0] if categories else None,
        "types": bars([t for t, _ in types], [v for _, v in types]),
        "territories": [dict(row, region=region, orders=count) for row, region, count
                        in zip(bars(terr["labels"], terr["sales"]), terr["regions"], terr["orders"])],
    })


def _module(request, heading, report):
    try:
        sections = report()
    except Error:
        return _db_unavailable(request)
    for s in sections:
        s["table"] = table(s["columns"], s["rows"])
    return render(request, "reports/module.html", {"heading": heading, "sections": sections})


@access_required("reports.view_sales")
def sales(request):
    return _module(request, "Sales", queries.sales_report)


@access_required("reports.view_customers")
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


@access_required("reports.view_revenue_loss")
def revenue_loss(request):
    return _prepared(request, "Revenue and Loss", "04_revenue_and_loss_samples.sql")


@access_required("reports.view_cost")
def cost(request):
    return _prepared(request, "Cost", "05_cost_samples.sql")


@access_required("reports.view_auditlog")
def audit_log(request):
    entries = AuditLog.objects.all()
    user_q, action = request.GET.get("user", "").strip(), request.GET.get("action", "")
    if user_q:
        entries = entries.filter(username__icontains=user_q)
    if action in dict(AuditLog.ACTIONS):
        entries = entries.filter(action=action)
    page = Paginator(entries, 50).get_page(request.GET.get("page"))
    return render(request, "reports/audit_log.html", {
        "page": page, "actions": AuditLog.ACTIONS, "user_q": user_q, "action": action,
        "changes": LogEntry.objects.select_related("user", "content_type")[:50]})
