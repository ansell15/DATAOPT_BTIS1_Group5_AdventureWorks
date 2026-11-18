# Navy dashboard redesign

Approved by Ansell on 2026-11-18 ("Build it") after an inline mockup. It replaces the light-look restyle on the same
branch. Ansell found that one "too basic, typical AI website". The reference is a Dribbble HR dashboard shot:
navy top bar and header band, overlapping KPI strip, donut charts, smooth line chart and a data table.

## Why
The PR2 screenshots and the live demo should look like a designed product, not a template.

## Goals
- Top navigation bar instead of the sidebar: our own "AW" mark, the page links, and the user with their role and
  log out on the right.
- A navy header band under the bar:
  - Dashboard: "Hi, <username>", and the year links on the right.
  - Other pages: the page title, and their jump links on the right.
- Dashboard:
  - A white KPI strip overlapping the band with total sales, orders, average order value, and the top category's share.
  - Customer-type donut and category donut, each with a centre label and a legend that lists amount and share.
  - Smooth monthly line chart with a hover band.
  - New "Sales by territory" table with a client-side search box.
- Login as a split screen: navy brand panel and the form.
- Font: Plus Jakarta Sans, bundled in `static/reports/fonts/` together with its OFL licence (fontsource 5.2.8).
- Colours, validated with the dataviz checker:
  - Online and Individual: green `#1baf7a`.
  - Reseller and Store: yellow `#eda100`.
  - Categories:
    - Bikes: violet `#6250d6`
    - Components: orange `#eb6834`
    - Clothing: blue `#2a78d6`
    - Accessories: magenta `#e87ba4`
  - Colour follows the name, never the rank.

## Non-goals
"vs last month" deltas (2011 and 2014 are partial years, so the comparisons would mislead), notifications, global
search, per-card filters, dark mode, and a phone layout.

## Anti-goals
- Copying Humanline's name or logo.
- Anything loaded from the internet at demo time.
- A figure that doesn't match SQL.

## Approaches
- **Chosen:** keep server-rendered Django templates and one stylesheet. Use Chart.js (already vendored) for the
  donuts and the line chart, with HTML legends that carry the numbers.
- Rejected: a CSS framework or a JS frontend. They're more to install and learn, and the look comes from the
  layout, font and colours, not a framework.

## Decisions
- New query: sales by territory (`Sales.SalesOrderHeader` joined to `Sales.SalesTerritory`), with the same year filter.
  On 2026-11-18 its 10 rows summed to 109,846,381.40 and 31,465 orders.
- Donuts are used despite the dataviz skill's preference for bars. Ansell asked for this look. The ui-ux-pro-max
  chart guidance allows donuts for 5 or fewer parts with one dominant part. Every value is printed in the legend, so
  colour is never the only cue.
- Kept from the earlier restyle: the formatting helpers in `reports/views.py`, the database-error fix, and the tests.
