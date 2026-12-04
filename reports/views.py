import csv
import logging
from datetime import date
from decimal import Decimal

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.contrib.auth.models import Group, Permission, User
from django.core.exceptions import PermissionDenied
from django.core.paginator import Paginator
# Error, not DatabaseError: a wrong aw_app password raises InterfaceError, which isn't a DatabaseError.
from django.db import Error, connections
from django.http import Http404, HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.http import require_POST

from reports import queries
from reports.audit import record
from reports.forms import DepartmentForm, KPITargetForm, NoteForm, SavedFilterForm, UserForm
from reports.models import PAGES as NOTE_PAGES
from reports.models import AuditLog, KPITarget, ReportNote, SavedFilter
from reports.pages import (CHARTS, FINANCE_LIMITS, KPIS, LARGEST_FIRST, PAGES, TABLE_LIMIT, _number, build_chart,
                           column_label, usd_compact)
from reports.roles import FEATURES, ROLES, access_required, user_role

logger = logging.getLogger(__name__)

# Which permission opens each page that can hold notes and saved views.
PAGE_PERMS = {"dashboard": "reports.view_dashboard", **{key: page["perm"] for key, page in PAGES.items()}}


def _db_unavailable(request):
    # Log the cause so it shows in the runserver console; the page itself stays friendly.
    logger.exception("AdventureWorks query failed on %s", request.path)
    return render(request, "reports/db_error.html", status=503)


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
    """A query result ready to print: plain column names, amounts to 2 decimals, separators on big counts,
    numbers flagged for right alignment, and a drop-down filter for each column with a short list of values."""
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

    body = [[(cell(v, i), numeric[i]) for i, v in enumerate(row)] for row in rows]
    filters = []
    for i, name in enumerate(columns):
        if numeric[i] and not name.endswith("Year"):
            continue
        values = sorted({r[i][0] for r in body if r[i][0]}, key=lambda v: (len(v), v) if v.isdigit() else (0, v))
        if 2 <= len(values) <= 30:
            filters.append({"col": i, "label": column_label(name, unit=False), "values": values})
    return {"head": [(column_label(name), numeric[i]) for i, name in enumerate(columns)], "rows": body,
            "filters": filters[:3]}


def _csv_cell(value):
    if value is None:
        return ""
    if isinstance(value, date):
        return value.isoformat()
    return str(value)


def _csv(request, filename, columns, rows, detail):
    """Every row of one table as a CSV file, logged in the audit log like any other access to the data."""
    response = HttpResponse(content_type="text/csv; charset=utf-8")
    response["Content-Disposition"] = f'attachment; filename="{filename}"'
    response.write("﻿")  # so Excel reads the file as UTF-8
    writer = csv.writer(response)
    writer.writerow([column_label(c) for c in columns])
    writer.writerows([_csv_cell(v) for v in row] for row in rows)
    record(request, "export", user=request.user, detail=f"Downloaded {detail} as CSV")
    return response


def _page_extras(request, page, year):
    """What every report page shares: the Year filter, notes and the user's saved views."""
    user = request.user
    return {
        "page_key": page, "year": year, "years": queries.YEARS, "period": str(year) if year else "All years",
        "notes": (ReportNote.objects.filter(page=page).select_related("author")
                  if user.has_perm("reports.view_reportnote") else None),
        "note_form": NoteForm() if user.has_perm("reports.add_reportnote") else None,
        "saved_views": user.saved_filters.filter(page=page),
    }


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
              ("reports.view_kpitarget", "kpi_targets"), ("reports.manage_users", "users"),
              ("reports.manage_access", "access"), ("reports.view_auditlog", "audit_log")]


def _metric_text(metric, value):
    if metric == "orders":
        return f"{float(value):,.0f}"
    # An average order is a few thousand dollars, so it is shown exactly; totals are in millions.
    return f"${float(value):,.2f}" if metric == "avg_order_value" else usd_compact(value)


def _progress(metric, actual, target):
    pct = actual / float(target) * 100 if target else 0.0
    return {"target": _metric_text(metric, target), "pct": f"{pct:.1f}%", "width": min(round(pct, 1), 100),
            "met": pct >= 100}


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
    terr = data["territories"]
    if request.GET.get("export") == "territories":
        rows = zip(terr["labels"], terr["regions"], terr["orders"], [f"{s:.2f}" for s in terr["sales"]])
        return _csv(request, f"sales-by-territory_{year or 'all-years'}.csv",
                    ["Territory", "Region", "Orders", "SalesAmount"], rows, f"Sales by territory · {year or 'All years'}")
    total, orders = data["total_sales"], data["orders"]
    types = sorted(zip(data["customer_types"]["labels"], data["customer_types"]["sales"]), key=lambda t: -t[1])
    categories = bars(data["categories"]["labels"], data["categories"]["sales"])
    progress = {}
    if request.user.has_perm("reports.view_kpitarget"):
        actuals = {"total_sales": total, "orders": orders, "avg_order_value": total / orders if orders else 0.0}
        for t in KPITarget.objects.filter(year=year):
            progress[t.metric] = _progress(t.metric, actuals[t.metric], t.target)
    context = {
        "data": data,
        "total_short": usd_compact(total),
        "avg_order": f"${total / orders:,.2f}" if orders else "—",
        "categories": categories,
        "top": categories[0] if categories else None,
        "types": bars([t for t, _ in types], [v for _, v in types]),
        "territories": [dict(row, region=region, orders=count) for row, region, count
                        in zip(bars(terr["labels"], terr["sales"]), terr["regions"], terr["orders"])],
        "regions": sorted(set(terr["regions"])),
        "progress": progress,
        # Drawn by app.js like every report chart. Customer type has 2 parts of one whole, so a segmented bar;
        # categories are compared with each other, so ranked bars; months are a trend, so a line.
        "charts": {
            "types": {"title": "Share of sales by customer type", "type": "segmented", "unit": "usd",
                      "labels": [t for t, _ in types], "datasets": [{"label": "Sales", "data": [v for _, v in types]}]},
            "categories": {"title": "Sales by product category", "type": "bar", "unit": "usd", "horizontal": True,
                           "stacked": False, "labels": data["categories"]["labels"],
                           "datasets": [{"label": "Sales (USD)", "data": data["categories"]["sales"]}],
                           "x_title": "", "y_title": "Sales (USD)"},
            "monthly": {"title": "Monthly sales by channel", "type": "line", "unit": "usd", "stacked": False,
                        "labels": data["monthly"]["labels"],
                        "datasets": [{"label": "Online", "data": data["monthly"]["online"]},
                                     {"label": "Reseller", "data": data["monthly"]["reseller"]}],
                        "x_title": "Month", "y_title": "Sales (USD)"},
        },
    }
    context.update(_page_extras(request, "dashboard", year))
    return render(request, "reports/dashboard.html", context)


# Pages whose key figures are order totals; they come from one exact query, not added up from rounded rows.
TOTALS_PAGES = {"sales", "revenue_loss"}


def _report_page(request, page):
    """Sales, Customer Profile, Revenue and Loss and Cost: key figures, a chart and a table per query."""
    year = queries.parse_year(request.GET.get("year"))
    code = request.GET.get("export")
    try:
        if code:
            sections = queries.module_report(page, year, only=code)
            if not sections:
                raise Http404("No such table on this page.")
            s = sections[0]
            return _csv(request, f"{s['code']}_{year or 'all-years'}.csv", s["columns"], s["rows"],
                        f"{s['code']} · {year or 'All years'}")
        sections = queries.module_report(page, year)
        totals = queries.order_totals(year) if page in TOTALS_PAGES else None
    except Error:
        return _db_unavailable(request)
    for s in sections:
        spec = CHARTS.get(s["code"])
        s["chart"] = build_chart(spec, s["columns"], s["rows"]) if spec and s["rows"] else None
        rows = s["rows"]
        if s["code"] in LARGEST_FIRST:
            i = s["columns"].index(LARGEST_FIRST[s["code"]])
            rows = sorted(rows, key=lambda r: -_number(r[i]))
        s["total_rows"] = len(rows)
        s["table"] = table(s["columns"], rows[:TABLE_LIMIT])
    context = {**PAGES[page], "sections": sections, "kpis": KPIS[page]({s["code"]: s for s in sections}, totals),
               "charts": [s for s in sections if s["chart"]],
               "limitations": FINANCE_LIMITS if page in ("revenue_loss", "cost") else None}
    context.update(_page_extras(request, page, year))
    return render(request, "reports/report.html", context)


@access_required("reports.view_sales")
def sales(request):
    return _report_page(request, "sales")


@access_required("reports.view_customers")
def customers(request):
    return _report_page(request, "customers")


@access_required("reports.view_revenue_loss")
def revenue_loss(request):
    return _report_page(request, "revenue_loss")


@access_required("reports.view_cost")
def cost(request):
    return _report_page(request, "cost")


# Notes and saved views ------------------------------------------------------------------------------------------

def _back(request, page):
    """Return to the page the form was on (same Year filter), never to another site."""
    target = request.POST.get("next", "")
    if url_has_allowed_host_and_scheme(target, allowed_hosts={request.get_host()}):
        return redirect(target)
    return redirect(page)


def _check_page(request, page, perm):
    if page not in PAGE_PERMS or not request.user.has_perm(PAGE_PERMS[page]) or not request.user.has_perm(perm):
        raise PermissionDenied


@login_required
@require_POST
def note_add(request, page):
    _check_page(request, page, "reports.add_reportnote")
    form = NoteForm(request.POST)
    if form.is_valid():
        note = form.save(commit=False)
        note.page, note.author = page, request.user
        note.save()
        record(request, "change", user=request.user, detail=f"Added a note on {dict(NOTE_PAGES)[page]}")
        messages.success(request, "Note added.")
    else:
        messages.error(request, "The note was empty or too long, so it was not saved.")
    return _back(request, page)


@login_required
@require_POST
def note_edit(request, pk):
    note = get_object_or_404(ReportNote, pk=pk)
    _check_page(request, note.page, "reports.change_reportnote")
    form = NoteForm(request.POST, instance=note)
    if form.is_valid():
        form.save()
        record(request, "change", user=request.user, detail=f"Edited a note on {note.get_page_display()}")
        messages.success(request, "Note saved.")
    else:
        messages.error(request, "The note was empty or too long, so it was not saved.")
    return _back(request, note.page)


@login_required
@require_POST
def note_delete(request, pk):
    note = get_object_or_404(ReportNote, pk=pk)
    _check_page(request, note.page, "reports.delete_reportnote")
    note.delete()
    record(request, "change", user=request.user, detail=f"Deleted a note on {note.get_page_display()}")
    messages.success(request, "Note deleted.")
    return _back(request, note.page)


@login_required
@require_POST
def saved_view_add(request, page):
    if page not in PAGE_PERMS or not request.user.has_perm(PAGE_PERMS[page]):
        raise PermissionDenied
    year = queries.parse_year(request.POST.get("year"))
    form = SavedFilterForm(request.POST)
    if form.is_valid():
        SavedFilter.objects.update_or_create(user=request.user, page=page, name=form.cleaned_data["name"],
                                             defaults={"year": year})
        messages.success(request, f"Saved view “{form.cleaned_data['name']}”.")
    else:
        messages.error(request, "Give the view a name of up to 60 characters.")
    return redirect(reverse(page) + (f"?year={year}" if year else ""))


@login_required
def saved_views(request):
    """Each user's own saved views; no one else's are listed or can be changed."""
    if request.method == "POST":
        view_id = request.POST.get("id", "")
        view = get_object_or_404(SavedFilter, pk=int(view_id) if view_id.isdigit() else 0, user=request.user)
        form = SavedFilterForm(request.POST, instance=view)
        if request.POST.get("delete"):
            view.delete()
            messages.success(request, f"Deleted “{view.name}”.")
        # The form only has the name, so Django doesn't check the (user, page, name) rule; check it here.
        elif form.is_valid() and not request.user.saved_filters.filter(
                page=view.page, name=form.cleaned_data["name"]).exclude(pk=view.pk).exists():
            form.save()
            messages.success(request, "Renamed.")
        else:
            messages.error(request, "That name is empty, too long or already used on this page.")
        return redirect("saved_views")
    views = request.user.saved_filters.all()
    for v in views:
        v.url = reverse(v.page) + v.query
    return render(request, "reports/saved_views.html", {"views": views})


# KPI targets ----------------------------------------------------------------------------------------------------

def _target_rows():
    try:
        actuals = queries.yearly_totals()
    except Error:
        actuals = None
    rows = []
    for t in KPITarget.objects.select_related("updated_by"):
        actual = actuals.get(t.year, {}).get(t.metric) if actuals else None
        rows.append({"t": t, "actual": _metric_text(t.metric, actual) if actual is not None else "—",
                     "progress": _progress(t.metric, actual, t.target) if actual is not None else None,
                     "target": _metric_text(t.metric, t.target)})
    return rows, actuals is not None


@access_required("reports.view_kpitarget")
def kpi_targets(request, pk=None):
    target = get_object_or_404(KPITarget, pk=pk) if pk else None
    form = None
    if request.user.has_perm("reports.change_kpitarget" if target else "reports.add_kpitarget"):
        form = KPITargetForm(request.POST or None, instance=target)
    elif target or request.method == "POST":
        raise PermissionDenied
    if request.method == "POST" and form.is_valid():
        saved = form.save(commit=False)
        saved.updated_by = request.user
        saved.save()
        record(request, "change", user=request.user,
               detail=f"{'Changed' if target else 'Set'} KPI target {saved}: {saved.target:,.2f}")
        messages.success(request, f"Target for {saved} saved.")
        return redirect("kpi_targets")
    rows, live = _target_rows()
    return render(request, "reports/kpi_targets.html", {"rows": rows, "form": form, "editing": target, "live": live})


@access_required("reports.delete_kpitarget")
@require_POST
def kpi_target_delete(request, pk):
    target = get_object_or_404(KPITarget, pk=pk)
    target.delete()
    record(request, "change", user=request.user, detail=f"Deleted KPI target {target}")
    messages.success(request, f"Target for {target} deleted.")
    return redirect("kpi_targets")


# User management ------------------------------------------------------------------------------------------------

@access_required("reports.manage_users")
def users(request):
    people = []
    for u in User.objects.prefetch_related("groups").order_by("username"):
        names = [g.name for g in u.groups.all()]
        people.append({"u": u, "role": user_role(u) or "—", "protected": _protected_from(request.user, u),
                       "departments": ", ".join(sorted(n for n in names if n not in ROLES)) or "—"})
    return render(request, "reports/users.html", {"people": people, "roles": ROLES,
                                                  "departments": Group.objects.exclude(name__in=ROLES)})


def _protected_from(editor, person):
    """What stops `editor` changing `person` ("" if nothing): only a superuser changes a superuser, and only an
    Administrator changes an Administrator, so managing users can't be used to take over a higher account."""
    if person.is_superuser and not editor.is_superuser:
        return "Superuser"
    if user_role(person) == "Administrator" and user_role(editor) != "Administrator":
        return "Administrator"
    return ""


def _check_can_manage(request, person):
    if person is not None and _protected_from(request.user, person):
        raise PermissionDenied


def _keeps_user_management(form):
    """Whether the role and departments chosen on the form still allow managing users."""
    groups = Group.objects.filter(pk__in=[g.pk for g in form.cleaned_data["departments"]])
    if form.cleaned_data["role"]:
        groups = groups | Group.objects.filter(name=form.cleaned_data["role"])
    return groups.filter(permissions__content_type__app_label="reports",
                         permissions__codename="manage_users").exists()


@access_required("reports.manage_users")
def user_edit(request, pk=None):
    person = get_object_or_404(User, pk=pk) if pk else None
    _check_can_manage(request, person)
    # Only an Administrator may hand out the Administrator role.
    form = UserForm(request.POST or None, instance=person, allow_admin=user_role(request.user) == "Administrator")
    if request.method == "POST" and form.is_valid():
        if person == request.user and not form.cleaned_data["is_active"]:
            form.add_error("is_active", "You can't deactivate your own account.")
        elif person == request.user and not request.user.is_superuser and not _keeps_user_management(form):
            form.add_error("role", "You can't remove your own permission to manage users.")
        else:
            saved = form.save()
            groups = [form.cleaned_data["role"] or "no role"] + [g.name for g in form.cleaned_data["departments"]]
            record(request, "change", user=request.user,
                   detail=f"{'Changed' if person else 'Added'} user {saved.username} ({' + '.join(groups)})")
            messages.success(request, f"User {saved.username} saved.")
            return redirect("users")
    return render(request, "reports/user_form.html", {"form": form, "person": person})


@access_required("reports.manage_users")
@require_POST
def user_delete(request, pk):
    person = get_object_or_404(User, pk=pk)
    _check_can_manage(request, person)
    if person == request.user:
        messages.error(request, "You can't delete your own account.")
    else:
        person.delete()
        record(request, "change", user=request.user, detail=f"Deleted user {person.username}")
        messages.success(request, f"User {person.username} deleted.")
    return redirect("users")


# Roles and access (RBAC) ----------------------------------------------------------------------------------------

PERM_ROWS = [
    ("Pages", [("view_dashboard", "Dashboard"), ("view_sales", "Sales"), ("view_customers", "Customer Profile"),
               ("view_revenue_loss", "Revenue and Loss"), ("view_cost", "Cost")]),
    ("KPI targets", [("view_kpitarget", "View"), ("add_kpitarget", "Add"), ("change_kpitarget", "Edit"),
                     ("delete_kpitarget", "Delete")]),
    ("Report notes", [("view_reportnote", "View"), ("add_reportnote", "Add"), ("change_reportnote", "Edit"),
                      ("delete_reportnote", "Delete")]),
    ("Administration", [("view_auditlog", "Audit log"), ("manage_users", "Users"),
                        ("manage_access", "Roles and access")]),
]
MANAGED = [code for perms in FEATURES.values() for code in perms]
# The Administrator role always keeps these, so no one can lock everyone out of this page.
LOCKED = {"manage_users", "manage_access"}


def _groups():
    groups = list(Group.objects.prefetch_related("permissions"))
    return sorted(groups, key=lambda g: (ROLES.index(g.name) if g.name in ROLES else len(ROLES), g.name))


@access_required("reports.manage_access")
def access(request):
    groups = _groups()
    perms = {p.codename: p for p in Permission.objects.filter(content_type__app_label="reports", codename__in=MANAGED)}
    held = {g.pk: {p.codename for p in g.permissions.all() if p.codename in perms} for g in groups}
    if request.method == "POST":
        changed = []
        # Only groups that were on the submitted form: one added since the page loaded keeps its permissions.
        shown = set(request.POST.getlist("groups"))
        for g in [g for g in groups if str(g.pk) in shown]:
            chosen = {c for c in perms if request.POST.get(f"p-{g.pk}-{c}")}
            if g.name == "Administrator":
                chosen |= LOCKED
            added, removed = chosen - held[g.pk], held[g.pk] - chosen
            if added or removed:
                g.permissions.add(*[perms[c] for c in added])
                g.permissions.remove(*[perms[c] for c in removed])
                changed.append(g.name)
                record(request, "change", user=request.user, detail=(
                    f"Access for {g.name}: " + "; ".join(
                        part for part in (f"added {', '.join(sorted(added))}" if added else "",
                                          f"removed {', '.join(sorted(removed))}" if removed else "") if part)
                )[:300])
        messages.success(request, f"Access saved for {', '.join(changed)}." if changed else "Nothing changed.")
        return redirect(f"{reverse('access')}?group={shown.pop()}" if len(shown) == 1 else reverse("access"))
    # One role or department is open at a time, so the others can't be changed by accident.
    selected = next((g for g in groups if str(g.pk) == request.GET.get("group")), None)
    members = {g.pk: g.user_set.count() for g in groups}
    columns = [(g, members[g.pk], g.name in ROLES, len(held[g.pk])) for g in groups]
    rows = selected and [(section, [(code, label, code in held[selected.pk],
                                     selected.name == "Administrator" and code in LOCKED) for code, label in items])
                         for section, items in PERM_ROWS]
    return render(request, "reports/access.html", {"columns": columns, "selected": selected, "rows": rows,
                                                   "total": len(perms), "form": DepartmentForm()})


@access_required("reports.manage_access")
@require_POST
def department_add(request):
    form = DepartmentForm(request.POST)
    if form.is_valid():
        group = form.save()
        record(request, "change", user=request.user, detail=f"Added department {group.name}")
        messages.success(request, f"Department {group.name} added. Switch on the pages it may open.")
        return redirect(f"{reverse('access')}?group={group.pk}")
    else:
        messages.error(request, " ".join(e for errors in form.errors.values() for e in errors))
    return redirect("access")


@access_required("reports.manage_access")
@require_POST
def department_delete(request, pk):
    group = get_object_or_404(Group, pk=pk)
    if group.name in ROLES:
        raise PermissionDenied
    group.delete()
    record(request, "change", user=request.user, detail=f"Deleted department {group.name}")
    messages.success(request, f"Department {group.name} deleted.")
    return redirect("access")


# Audit log ------------------------------------------------------------------------------------------------------

@access_required("reports.view_auditlog")
def audit_log(request):
    entries = AuditLog.objects.all()
    user_q, action = request.GET.get("user", "").strip(), request.GET.get("action", "")
    if user_q:
        entries = entries.filter(username__icontains=user_q)
    if action in dict(AuditLog.ACTIONS):
        entries = entries.filter(action=action)
    page = Paginator(entries, 200).get_page(request.GET.get("page"))
    return render(request, "reports/audit_log.html", {
        "page": page, "actions": AuditLog.ACTIONS, "user_q": user_q, "action": action})
