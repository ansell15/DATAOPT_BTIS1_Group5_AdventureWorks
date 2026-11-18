# UI restyle design: light look

Approved by Ansell on 2026-11-18 (picked option A, light, from two mockups). Short design for a small change.

## Why
The PR2 app works but looks plain: default Arial, flat boxes, raw numbers ("31465"), chunky default
charts. Its screenshots go into the Progress Report 2 PDF (due Nov 21) and the live demo, so it should look
like a finished product.

## Goals
- One light look on every page: sidebar, login, dashboard, Sales, Customer Profile, Revenue and Loss,
  Cost, 403, database error, connection check.
- Sidebar: brand mark, an icon per link, the current page highlighted, user and role at the bottom.
- Dashboard:
  - Year filter as one-click buttons. They're links with `?year=`, and the parameter stays the same.
  - KPI row:
    - Total sales: large and short ($109.85M), with the exact figure under it (109,846,381.40 USD, the SSMS check figure).
    - Orders, with separators (31,465).
    - Average order value: total ÷ orders. No new query.
  - Monthly line chart: thinner lines, a vertical hover line, and one hover readout that lists both series.
  - Category chart: ranked horizontal bars with the amount and share on each.
  - Customer type: a split bar instead of the doughnut, with the share printed inside and a legend under it.
- Sales and Customer Profile tables:
  - Numbers with separators, aligned right.
  - Amounts to 2 decimals.
  - Years and IDs keep their plain form.

## Non-goals
Dark mode, a phone layout, new queries, new pages, changes to the data or access rules.

## Anti-goals
- Anything that needs the internet at demo time (CDN fonts or CSS frameworks).
- Changing a figure. Every number shown must still match SQL.
- Losing the text the tests and the report rely on ("Sign in", "database unavailable", "checked on the server").

## Approaches
- **Chosen: one hand-written stylesheet** (`reports/static/reports/app.css`) built on colour variables,
  with small inline SVG icons. It works offline, adds nothing to install, and gives a custom look.
- Rejected: Bootstrap or Tailwind from a CDN. These need the internet at the demo and look generic.
- Rejected: vendoring a CSS framework. That's far more code than 9 templates need.
- Look: **light** (picked) over dark. The screenshots go into a white PDF and onto a projector.

## Decisions
- Colours come from the dataviz skill's validated palette:
  - Blue `#2a78d6` is Online and Individual.
  - Orange `#eb6834` is Reseller and Store.
  - Online orders are the individuals' orders and reseller orders are the stores' orders, so one colour per
    pair keeps the meaning the same across charts.
  - Category bars are one series, so they're all blue.
- Fonts come from the system font stack: Segoe UI on Windows.
- Number formatting and the bar and share maths live in small Python helpers in `reports/views.py`.
  This keeps the templates simple and lets the helpers be tested.
- Bug fix included: the views catch `django.db.Error` instead of `DatabaseError`. A SQL login failure raises
  `InterfaceError`, which isn't a `DatabaseError`, so it showed Django's yellow debug page instead of the
  friendly "database unavailable" page. This was seen on 2026-11-18.
- Report follow-up: the PR2 tab's Dashboard section says "doughnut chart". Change it to "split bar".

## Left to the builder
Exact spacing, icon drawings, and chart tick density, as long as labels never overlap or get clipped.
