# Navy Dashboard Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Rebuild the app's look in the approved navy dashboard style without changing any figure or access rule.

**Architecture:** `base.html` gets a navy `header.topbar` (bar + `{% block band %}`) and a `main.page` that overlaps the band. One stylesheet with the bundled Plus Jakarta Sans. The dashboard gains a 5th query (territories) and Chart.js doughnuts; the other pages move their titles into the band.

**Tech Stack:** Python 3.13, Django 5.2.18, Chart.js 4.4.1 (vendored), plain CSS, Plus Jakarta Sans variable woff2 (vendored).

**Spec:** `docs/superpowers/specs/2026-11-18-navy-dashboard-design.md`

## Global Constraints

- Nothing loaded from the internet; tests mock `reports.queries`; `databases = {"default"}`.
- Keep test-relied text: "Sign in", "database unavailable", "checked on the server", role name on 403, query codes.
- Keep `?year=` links with `aria-current="page"` on the selected one, and exactly one `aria-current` on module pages.
- Colours: navy `#1c2230`; Online/Individual `#1baf7a`; Reseller/Store `#eda100`; Bikes `#6250d6`, Components `#eb6834`, Clothing `#2a78d6`, Accessories `#e87ba4`. Muted text no lighter than `#6b7385` (4.7:1 on white).
- Figures: all years 109,846,381.40 / 31,465; 2013 43,622,479.05 / 14,182; territories sum to the total.

## Review Focus

1. Empty year data (no territories, no categories): page renders, legends say so, no JS error.
2. Territory search with no match shows "No territory matches your search."; clearing it brings every row back.
3. Signed-out pages (login) render without the top bar.
4. A category name outside the 4 known ones gets a neutral colour, not a crash.
5. 1280px window: top bar links, band and KPI strip don't wrap or overlap.

---

### Task 1: Territory query

**Files:** Modify `reports/queries.py` (`dashboard_data`); Test `reports/tests.py` (`DashboardDataTests`).

**Interfaces:** Produces `dashboard_data(year)["territories"] = {"labels": [str], "regions": [str], "orders": [int], "sales": [float]}`, largest sales first.

- [ ] Step 1: Change `DashboardDataTests` to feed 5 `run` results (5th: `(["T", "G", "O", "S"], [("Southwest", "North America", 3, Decimal("5.50"))])`) and assert `data["territories"] == {"labels": ["Southwest"], "regions": ["North America"], "orders": [3], "sales": [5.5]}`; `test_year_is_passed_as_parameter` gets 5 results and still checks every call got `[2012]`.
- [ ] Step 2: Run `.venv/Scripts/python.exe manage.py test reports.tests.DashboardDataTests` — Expected: FAIL (`KeyError: 'territories'` / StopIteration-free).
- [ ] Step 3: Add the 5th query to `dashboard_data` (`SELECT t.Name, t.[Group], COUNT(*), SUM(h.SubTotal) FROM Sales.SalesOrderHeader AS h JOIN Sales.SalesTerritory AS t ON t.TerritoryID = h.TerritoryID {where} GROUP BY t.Name, t.[Group] ORDER BY 4 DESC`) and the `territories` key.
- [ ] Step 4: Run the suite — Expected: all pass. Commit.

### Task 2: Base layout, font, login and error pages

**Files:** Create `reports/static/reports/fonts/*` (done: woff2 + OFL.txt); rewrite `app.css`, `base.html`, `registration/login.html`, `403.html`, `reports/db_error.html`, `reports/connection_check.html`; add `search` to `icon.html`; Test `reports/tests.py`.

**Interfaces:** Produces `base.html` blocks `title`, `head`, `band`, `content`; classes `.topbar`, `.band-row`, `.band-sub`, `.subnav`, `.card`, `.card-head`, `.chip`, `.kpi-strip`/`.kpi`, `.chart-row`, `.donut`/`.donut-center`, `.legend`, `.dot.<slug>`, `.table-wrap`, `table.data`, `td.num`, `.share-cell`, `.search`, `.badge`, `.code`, `.banner`, `.empty-state`, `.btn`.

- [ ] Step 1: Tests — rename the login test to `test_login_page_has_no_top_bar` (assert `'class="topbar"'` absent); new `test_current_page_is_marked_in_top_bar` keeps the old regex/count/app.css assertions; new `test_font_is_bundled` asserts `reports/fonts/plus-jakarta-sans-latin-wght-normal.woff2` is found by `django.contrib.staticfiles.finders.find`.
- [ ] Step 2: Run — Expected: login test passes (pin), the others pass or fail only where markup changes (record which).
- [ ] Step 3: Implement the layout and pages.
- [ ] Step 4: Suite green. Browser: login split screen, 403 card on the band. Commit.

### Task 3: Dashboard

**Files:** Modify `reports/views.py` (`dashboard`), `reports/templates/reports/dashboard.html`; Test `reports/tests.py`.

**Interfaces:** Consumes `bars`, `usd_compact`, `territories`. Produces context `top` (first `categories` row or `None`), `territories` (`bars(...)` rows plus `region`, `orders`), `period` ("All years" / "2013" / "2011, partial").

- [ ] Step 1: Tests — `REAL_DASHBOARD` gains territories (`["Southwest", "Canada"]`, regions, orders `[6224, 4067]`, sales `[24184000.0, 16355000.0]`); `test_kpis_are_formatted` also expects "Hi, emp", "Bikes", "Southwest", "6,224"; `test_no_orders_shows_dash_not_error` also asserts `response.context["top"] is None`.
- [ ] Step 2: Run — Expected: FAIL on the new strings.
- [ ] Step 3: Implement view context and template: band greeting + year links; KPI strip; two doughnut cards (Chart.js, cutout 72%, 2px white borders, colour by name, HTML legend with amount + share, centre label); line card (green/yellow, hover band plugin, monotone curves); territory table with search script and empty message. Charts drawn after `document.fonts.ready`.
- [ ] Step 4: Suite green; browser at all years and 2013. Commit.

### Task 4: Report pages

**Files:** `reports/templates/reports/module.html`, `prepared.html`.

- [ ] Step 1: Move title/subtitle/jump links into `{% block band %}`; cards keep the formatted tables and SQL blocks. Existing tests cover codes, numbers and 503.
- [ ] Step 2: Suite green; browser Sales, Customer Profile, Cost. Commit.

### Task 5: Verify

- [ ] Full suite; live check of every page as manager1 and employee1; figures above; screenshots look right at 1280px.
