# AdventureWorks Data Analytics and Reporting System

DATAOPT BTIS1 Group 5. A Django app that reads the AdventureWorks2019 database (SQL Server) live and shows a
dashboard and 4 report modules (Sales, Customer Profile, Revenue and Loss, Cost), each with key figures, charts,
filterable tables and CSV and PNG downloads. Access is role-based (4 roles plus admin-made departments), and
an audit log records sign-ins, pages opened, denials, downloads and changes. AdventureWorks is read only: the
app connects as the `aw_app` login, which can't write.

## Live site

Published on Microsoft Azure: **https://group5-adventureworks.azurewebsites.net**

- The website runs on Azure App Service (Linux, Python 3.12) and starts with `startup.sh`, which sets up the
  app's own SQLite database and runs gunicorn.
- AdventureWorks2019 is hosted on Azure SQL Database (serverless). The app still reads it only through the
  read-only `aw_app` login. The database pauses after an hour without use, so the first page after a pause can
  take about a minute to load.
- Settings come from the App Service configuration: `DJANGO_ALLOWED_HOSTS`, `DJANGO_SECRET_KEY`,
  `DJANGO_DB_PATH`, `AW_HOST`, `AW_NAME`, `AW_USER`, `AW_PASSWORD` and `DEMO_PASSWORD`.
- Demo sign-ins are the same usernames as below; the password is shared with the instructor separately.

## Setup (Windows)

Needs Python 3.13, SQL Server with AdventureWorks2019 restored, ODBC Driver 18 for SQL Server, and the
read only `aw_app` login (`01_create_readonly_login.sql`).

```bat
copy .env.example .env
notepad .env
```

Fill in `AW_PASSWORD` (the aw_app password) and `DEMO_PASSWORD` (password for the demo users).
`AW_HOST` is your SQL Server instance. On the same machine, `lpc:<COMPUTER-NAME>\<INSTANCE>` connects
instantly; `localhost\<INSTANCE>` can take about 9 seconds per connection when SQL Server Browser is off.
Debug mode is off unless `.env` has `DJANGO_DEBUG=1`.

```bat
py -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
python manage.py migrate
python manage.py seed_roles
python manage.py test reports
python manage.py warmup
python manage.py runserver
```

Open http://127.0.0.1:8000/ and sign in as `admin1`, `manager1`, `supervisor1` or `employee1`, or a
department user: `marketing1`, `finance1`, `production1` or `store1`.

After pulling new code, run `python manage.py migrate` before `runserver`: it adds new tables and gives
the 4 roles the permissions of any new feature.

Before a demo, run `python manage.py warmup`. After SQL Server has been idle, the first visit to a page
can take over a minute while SQL Server reloads the data; warmup runs every page's queries once and
prints how long each took, so no page is slow in front of the reviewer.

## Pages

| Page | What it shows |
|---|---|
| Dashboard | Total sales, orders, average order value and top category (with KPI target progress), customer type and product category charts, monthly sales, and a scrollable sales-by-territory table |
| Sales | S1 monthly sales by channel, S2 territory and category, S3 salespeople, S4 seasonality |
| Customer Profile | C1 individuals vs stores, C2 repeat buyers, C3 spend by income, C4 location |
| Revenue and Loss | RL1 gross, discounts and net sales, RL2 lines sold below cost, RL3 reconciliation, RL4 shortfall by product, RL5 special offers |
| Cost | Co1 planned vs actual cost, Co2 scrap, Co3 vendor rejection, Co4 cost history, Co5 freight, Co6 cost by location, Co7 quantities still to receive |
| KPI targets | Targets for total sales, orders and average order value per year, with live progress |
| User management | Add, edit, deactivate and delete users; set each one's role and departments and password |
| Roles and access | The RBAC matrix (tick what each role and department may do) and departments |
| Audit log | Every sign-in, failed sign-in, sign-out, page opened, 403, download and change |
| My saved views | Each user's own named views (page and year) |

Every report page has the Year filter (all years or 2011 to 2014) in its frozen header, a chart per query
with a PNG download, and a table per query that scrolls, can be searched and filtered, and downloads as CSV
(all rows, for the chosen year). Each table can show the SQL behind it.

## Roles (default RBAC matrix)

| Permission | Administrator | Manager | Supervisor | Employee |
|---|---|---|---|---|
| Dashboard, Sales, Customer Profile | View | View | View | View |
| Revenue and Loss, Cost | View | View | View | 403 (blocked on the server) |
| KPI targets | View, Add, Edit, Delete | View, Add, Edit | View | No access |
| Report notes | View, Add, Edit, Delete | View, Add, Edit, Delete | View, Add, Edit | View |
| Saved views (own only) | View, Add, Edit, Delete | View, Add, Edit, Delete | View, Add, Edit, Delete | View, Add, Edit, Delete |
| User management, Roles and access, Audit log | Yes | No access | No access | No access |

The Administrator can change any of this on the Roles and access page; every page checks the permission on
the server before running a query, so typing an address can't get around a hidden menu link.

## Departments

Each page and action has its own permission (`reports.view_sales`, `reports.add_kpitarget` and so on). Roles
and departments are both groups holding those permissions, and a user can do something if any of their groups
allows it. `seed_roles` creates 4 example departments: Sales and Marketing (`marketing1`), Finance
(`finance1`, also an Employee), Production (`production1`) and Store staff (`store1`).

## Where things are

- `reports/queries.py`: every SQL query the app runs, and the Year filter that limits dated tables to one year.
- `reports/sql/`: Teves' Revenue and Loss (RL1 to RL5) and Cost (Co1 to Co7) queries, run as written.
- `reports/pages.py`: each report page's charts, key figures and plain column names.
- `reports/views.py`: the pages, CSV downloads, notes, saved views, KPI targets, users and access.
- `reports/roles.py`: the default RBAC matrix and the `access_required` rule that returns 403.
- `reports/audit.py`: the sign-in receivers and the middleware that write the audit log.
- `reports/static/reports/app.js`: charts, PNG downloads, table search and filters.
- `awreports/routers.py`: keeps Django's own tables in SQLite, never in AdventureWorks.
