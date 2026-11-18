# UI Restyle Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Give every page of the PR2 app one polished light look (option A) without changing a single figure, query or access rule.

**Architecture:** One hand-written stylesheet (`reports/static/reports/app.css`) with colour variables replaces the inline `<style>` blocks. Number formatting, bar widths and shares move into small tested helpers in `reports/views.py`, so templates only print prepared strings. The dashboard keeps Chart.js 4.4.1 (vendored) for the line chart only; the category and customer-type charts become plain HTML bars.

**Tech Stack:** Python 3.13, Django 5.2.18, Chart.js 4.4.1 (already vendored), plain CSS, inline SVG icons.

**Spec:** `docs/superpowers/specs/2026-11-18-ui-restyle-design.md`

## Global Constraints

- No new dependencies, nothing loaded from the internet (no CDN fonts or CSS).
- Tests mock `reports.queries` and use `databases = {"default"}`; they never touch SQL Server.
- Keep the text the tests and report rely on: "Sign in", "database unavailable", "checked on the server", the role name on the 403 page, query codes S1–S3, C1–C4, RL1–RL5, Co1–Co7.
- Palette (dataviz skill, light): blue `#2a78d6` = Online and Individual, orange `#eb6834` = Reseller and Store, category bars blue. Page `#f5f6f8`, card `#ffffff`, border `#e3e5ea`, text `#111827`, secondary `#4b5563`, muted `#6b7280`, grid `#eceef2`.
- Font: `"Segoe UI Variable Text", "Segoe UI", system-ui, -apple-system, Roboto, "Helvetica Neue", Arial, sans-serif`.
- The year filter keeps `?year=` and `queries.parse_year`.
- Every figure still matches SQL: total sales all years 109,846,381.40; orders 31,465.

## Review Focus

1. A year or filter with no rows (orders 0, empty chart lists): the page renders, average order value shows "—", no ZeroDivisionError.
2. `None` in a table cell (S3 HomeTerritory): shows blank, and the column's numeric check uses the first non-`None` value.
3. Pages for someone not signed in (login): no sidebar, no user block.
4. Long tables (S2, S3) and a 1280px-wide window: no horizontal page scroll; tables scroll inside their card.
5. Chart labels: x-axis labels never overlap or get clipped, in both all-years and single-year views.

Items 1–3 get tests in Tasks 1–3; items 4–5 are checked in the browser in Task 5.

---

### Task 1: Presentation helpers and the database-error fix

**Files:**
- Modify: `reports/views.py`
- Test: `reports/tests.py`

**Interfaces:**
- Produces:
  - `usd_compact(value: float) -> str`: `109846381.4 → "$109.85M"`, `1_250_000_000 → "$1.25B"`, `20400.0 → "$20.4K"`, `950.0 → "$950"`.
  - `bars(labels: list[str], values: list[float]) -> list[dict]`: one dict per label with keys `label`, `amount` (`usd_compact`), `share` (`"86.2%"`, 1 decimal, of the total), `width` (float, % of the largest value, 1 decimal). A total of 0 gives `"0.0%"` and width `0.0`.
  - `table(columns: list[str], rows: list[tuple]) -> dict` → `{"head": [(name, is_num)], "rows": [[(text, is_num), ...]]}`. Column is numeric if its first non-`None` value is `int`/`float`/`Decimal` (not `bool`). Decimal/float → `f"{v:,.2f}"`; int → `f"{v:,}"` only if the column's largest int is ≥ 10,000, else `str(v)`; `None` → `""`; dates → `isoformat()`; anything else `str(v)`.
  - Views catch `django.db.Error` (the base class) instead of `DatabaseError`.

- [ ] **Step 1: Write the failing tests** in a new `PresentationHelperTests(SimpleTestCase)` and two new methods in existing classes:

```python
def test_usd_compact(self):
    self.assertEqual(usd_compact(109846381.4), "$109.85M")
    self.assertEqual(usd_compact(1_250_000_000), "$1.25B")
    self.assertEqual(usd_compact(20400.0), "$20.4K")
    self.assertEqual(usd_compact(950.0), "$950")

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

def test_table_numeric_check_skips_none(self):
    t = table(["Territory", "Orders"], [(None, 3), ("Canada", 4)])
    self.assertEqual(t["head"], [("Territory", False), ("Orders", True)])

# ModulePageTests
@patch("reports.views.queries.sales_report", side_effect=InterfaceError("Login failed for user"))
def test_login_failure_shows_friendly_503(self, _):
    response = self.client.get("/sales/")
    self.assertContains(response, "database unavailable", status_code=503)

# DashboardPageTests
@patch("reports.views.queries.dashboard_data", side_effect=InterfaceError("Login failed for user"))
def test_dashboard_db_error_is_503(self, _):
    self.assertContains(self.client.get("/"), "database unavailable", status_code=503)
```

Imports to add: `from django.db import InterfaceError`, `from reports.views import bars, table, usd_compact`.

- [ ] **Step 2: Run them to make sure they fail**

Run: `.venv/Scripts/python.exe manage.py test reports`
Expected: ImportError for `bars` (the whole module errors) — then, once importable, the two InterfaceError tests FAIL with an uncaught `InterfaceError`.

- [ ] **Step 3: Implement** `usd_compact`, `bars`, `table` in `reports/views.py`, and replace `DatabaseError` with `Error` (`from django.db import Error, connections`) in all four `except` clauses.

- [ ] **Step 4: Run the tests to make sure they pass**

Run: `.venv/Scripts/python.exe manage.py test reports`
Expected: all tests pass (29 old + 7 new = 36).

- [ ] **Step 5: Commit**

```bash
git add reports/views.py reports/tests.py
git commit -m "feat: number formatting and bar helpers; show the friendly 503 page for SQL login failures"
```

### Task 2: Stylesheet, sidebar and the simple pages

**Files:**
- Create: `reports/static/reports/app.css`
- Modify: `reports/templates/base.html`, `reports/templates/registration/login.html`, `reports/templates/403.html`, `reports/templates/reports/db_error.html`, `reports/templates/reports/connection_check.html`
- Test: `reports/tests.py`

**Interfaces:**
- Consumes: nothing from Task 1.
- Produces: CSS classes later tasks use: `.page-head` (title + `.sub`), `.card`, `.card-head`, `.badge`, `.kpis`/`.kpi` (`.kpi-label`, `.kpi-value`, `.kpi-sub`), `.pills`/`.pill` (with `aria-current="page"` for the active one), `.table-wrap`, `td.num`/`th.num`, `.bar-list`/`.bar-row`/`.bar-track`/`.bar-fill`, `.split`/`.split-part`, `.legend`/`.key`, `.empty-state`, `.code`. `base.html` keeps blocks `title`, `head`, `content` and adds `header` (page title area, empty by default).

- [ ] **Step 1: Write the failing tests**

```python
# ModulePageTests (logged in as emp)
@patch("reports.views.queries.sales_report", return_value=[fake_section("S1")])
def test_current_page_is_marked_in_sidebar(self, _):
    html = self.client.get("/sales/").content.decode()
    self.assertRegex(html, r'href="/sales/"[^>]*aria-current="page"')
    self.assertEqual(html.count('aria-current="page"'), 1)
    self.assertIn("reports/app.css", html)

# LoginPageTests
def test_login_page_has_no_sidebar(self):
    self.assertNotContains(self.client.get("/accounts/login/"), 'class="sidebar"')
```

- [ ] **Step 2: Run them to make sure they fail**

Run: `.venv/Scripts/python.exe manage.py test reports`
Expected: `test_current_page_is_marked_in_sidebar` FAILS (no `aria-current`); the login test passes already (the old page has no `class="sidebar"`) — it pins behaviour the rewrite must keep.

- [ ] **Step 3: Implement**
  - `app.css`: tokens on `:root` from Global Constraints, `color-scheme: light`, layout (fixed 232px sidebar, main column), and every class listed under Produces. Body text 14px; page title 24px/600; KPI value 28px/600 proportional figures; tables `font-variant-numeric: tabular-nums`; gridlines and borders 1px solid hairlines; focus-visible rings on links and buttons.
  - `base.html`: `<link rel="stylesheet" href="{% static 'reports/app.css' %}">`; sidebar `<nav class="sidebar">` with brand mark "AW", links with inline 18px SVG icons, active link from `request.resolver_match.url_name` with `aria-current="page"`; user block (initials circle, username, role) and the POST logout form at the bottom. No sidebar when not signed in.
  - Login: centred card, brand mark, "Sign in" heading, labelled inputs, full-width primary button, error as a red banner.
  - 403 and db_error: `.empty-state` card with an icon, the same sentences as now, and a "Back to dashboard" link.
  - connection_check: extend `base.html`, same content in a `.card` table.

- [ ] **Step 4: Run the tests to make sure they pass**

Run: `.venv/Scripts/python.exe manage.py test reports`
Expected: all pass (38).

- [ ] **Step 5: Commit**

```bash
git add reports/static/reports/app.css reports/templates reports/tests.py
git commit -m "feat: light theme stylesheet, sidebar with icons and current page, restyled login, 403 and error pages"
```

### Task 3: Dashboard

**Files:**
- Modify: `reports/views.py` (`dashboard`), `reports/templates/reports/dashboard.html`
- Test: `reports/tests.py`

**Interfaces:**
- Consumes: `usd_compact`, `bars` (Task 1); CSS classes (Task 2).
- Produces: dashboard context keys `data`, `year`, `years`, plus `total_short` (str), `avg_order` (str: `f"${total/orders:,.2f}"`, or `"—"` when orders is 0), `categories` (`bars(...)` of `data.categories`), `types` (`bars(...)` of `data.customer_types`, largest first).

- [ ] **Step 1: Write the failing tests** (in `DashboardPageTests`; `REAL_DASHBOARD` = `EMPTY_DASHBOARD` with `orders=31465`, `total_sales=109846381.4`, categories `["Bikes", "Components"]` / `[94651172.7, 15195208.7]`, customer types `["Individual", "Store"]` / `[29358677.22, 80487704.18]`):

```python
@patch("reports.views.queries.dashboard_data", return_value=REAL_DASHBOARD)
def test_kpis_are_formatted(self, _):
    response = self.client.get("/")
    for text in ("$109.85M", "109,846,381.40", "31,465", "$3,491.07", "86.2%", "73.3%"):
        self.assertContains(response, text)

@patch("reports.views.queries.dashboard_data", return_value=EMPTY_DASHBOARD)
def test_no_orders_shows_dash_not_error(self, _):
    response = self.client.get("/?year=2013")
    self.assertEqual(response.status_code, 200)
    self.assertEqual(response.context["avg_order"], "—")

@patch("reports.views.queries.dashboard_data", return_value=EMPTY_DASHBOARD)
def test_selected_year_button_is_marked(self, _):
    html = self.client.get("/?year=2013").content.decode()
    self.assertRegex(html, r'href="\?year=2013"[^>]*aria-current="page"')
```

- [ ] **Step 2: Run them to make sure they fail**

Run: `.venv/Scripts/python.exe manage.py test reports.tests.DashboardPageTests`
Expected: the 3 new tests FAIL (strings missing).

- [ ] **Step 3: Implement**
  - View: build the extra context keys above; sort `types` by value, largest first.
  - Template `header` block: title "Dashboard", subtitle "Live from AdventureWorks2019 · 2011 and 2014 are partial years", year pills (`All years` → `?`, each year → `?year=Y`).
  - KPI row: Total sales (`total_short`, exact `data.total_sales|floatformat:"2g"` + " USD" under it), Orders (`data.orders|floatformat:"0g"`), Average order value (`avg_order`).
  - Line chart card with an HTML legend (line keys) and Chart.js: 2px lines, no point dots until hover (radius 4, white 2px ring), `interaction: {mode: "index", intersect: false}`, a small inline plugin that draws a 1px vertical hover line, y-grid only in `#eceef2`, y ticks `$2M`-style, x ticks show the year at each January (and the first month) in all-years view and short month names in a single-year view, `autoSkip: false`, `maxRotation: 0`; tooltip title like "Jul 2013", values formatted `$1,234,567`.
  - Category card: `.bar-list` rows (name, track with fill `width:{{ c.width }}%`, amount and share).
  - Customer type card: `.split` with one part per type (`width:{{ t.share }}`), share printed inside when the part is at least 12% wide, legend under it with name, amount and share. Individual blue, Store orange.
  - Keep the sources note under the charts.

- [ ] **Step 4: Run the tests to make sure they pass**

Run: `.venv/Scripts/python.exe manage.py test reports`
Expected: all pass (41).

- [ ] **Step 5: Commit**

```bash
git add reports/views.py reports/templates/reports/dashboard.html reports/tests.py
git commit -m "feat: restyled dashboard: KPI row, year buttons, cleaner line chart, ranked category bars, split bar"
```

### Task 4: Sales, Customer Profile, Revenue and Loss, Cost pages

**Files:**
- Modify: `reports/views.py` (`_module`), `reports/templates/reports/module.html`, `reports/templates/reports/prepared.html`
- Test: `reports/tests.py`

**Interfaces:**
- Consumes: `table` (Task 1); CSS classes (Task 2).
- Produces: each section dict gains `table` = `table(s["columns"], s["rows"])`.

- [ ] **Step 1: Write the failing test** (in `ModulePageTests`):

```python
@patch("reports.views.queries.sales_report", return_value=[
    {"code": "S1", "title": "t", "note": "", "columns": ["OrderYear", "Orders", "SalesAmount"],
     "rows": [(2013, 12345, Decimal("1234.5"))]}])
def test_tables_format_numbers(self, _):
    response = self.client.get("/sales/")
    self.assertContains(response, '<td class="num">12,345</td>', html=True)
    self.assertContains(response, '<td class="num">1,234.50</td>', html=True)
    self.assertContains(response, '<td class="num">2013</td>', html=True)
```

- [ ] **Step 2: Run it to make sure it fails**

Run: `.venv/Scripts/python.exe manage.py test reports.tests.ModulePageTests`
Expected: FAIL (raw `12345`, no `num` class).

- [ ] **Step 3: Implement**
  - `_module`: add `s["table"] = table(s["columns"], s["rows"])` for every section.
  - `module.html`: `header` block with title and subtitle; one card per section: `.badge` with the code, title, note, and a `.table-wrap` table from `s.table` (`th.num` / `td.num` where numeric), row count under the table.
  - `prepared.html`: `header` block; an info banner "SQL ready · live results come in Progress Report 3"; a Limitations card; one card per query with code badge, title, question, and the SQL in a `pre.code` block.

- [ ] **Step 4: Run the tests to make sure they pass**

Run: `.venv/Scripts/python.exe manage.py test reports`
Expected: all pass (42).

- [ ] **Step 5: Commit**

```bash
git add reports/views.py reports/templates/reports/module.html reports/templates/reports/prepared.html reports/tests.py
git commit -m "feat: restyled report pages: formatted, right-aligned numbers and SQL blocks"
```

### Task 5: Check it live, validate the palette, update the report

**Files:**
- No code unless a check fails (fix with a test first if it is behaviour, directly if it is pure CSS).

- [ ] **Step 1: Validate the chart palette**

Run: `node <dataviz>/scripts/validate_palette.js "#2a78d6,#eb6834" --mode light --surface "#ffffff"`
Expected: no FAIL lines.

- [ ] **Step 2: Live check** at `http://127.0.0.1:8000` (Ansell's runserver, live SQL) as `manager1` and `employee1`:
  - Every page: dashboard (all years and 2013), Sales, Customer Profile, Revenue and Loss, Cost, 403 (`employee1` on `/cost/`), login with a wrong password, connection check.
  - Figures: all years 109,846,381.40 / 31,465; 2013 43,622,479.05 / 14,182.
  - Labels never overlap or get clipped; no horizontal page scroll at 1280px.

- [ ] **Step 3: Update the PR2 tab** of the master Google Doc with one `replaceAllText` batch:
  - "a doughnut chart from the C1 query" → "a split bar from the C1 query"
  - "It shows total sales and number of orders, and 3 charts:" → "It shows total sales, number of orders and average order value, and 3 charts:"
  Then read the tab back and confirm both sentences.

- [ ] **Step 4: Full suite**

Run: `.venv/Scripts/python.exe manage.py test reports`
Expected: 42 tests, OK.
