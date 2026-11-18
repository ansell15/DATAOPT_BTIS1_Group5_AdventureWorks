# AdventureWorks Data Analytics and Reporting System

DATAOPT BTIS1 Group 5. A Django app that reads the AdventureWorks2019 database (SQL Server) and shows
4 report modules (Sales, Customer Profile, Revenue and Loss, Cost) and a dashboard, behind a login with
4 roles and admin-made departments, with an audit log. AdventureWorks is read only: the app connects as the `aw_app` login, which can't write.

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

```bat
py -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
python manage.py migrate
python manage.py seed_roles
python manage.py test reports
python manage.py runserver
```

Open http://127.0.0.1:8000/ and sign in as `admin1`, `manager1`, `supervisor1` or `employee1`, or a
department user: `marketing1`, `finance1`, `production1` or `store1`.

After pulling new code, run `python manage.py migrate` before `runserver`: it adds the audit log table
and gives the 4 roles their page permissions.

Before a demo, run `python manage.py warmup`. After SQL Server has been idle, the first visit to Sales
can take over a minute while SQL Server reloads the data; warmup runs every page's queries once and
prints how long each took, so no page is slow in front of the reviewer.

## Roles

| Page | Administrator | Manager | Supervisor | Employee |
|---|---|---|---|---|
| Dashboard, Sales, Customer Profile | View | View | View | View |
| Revenue and Loss, Cost | View | View | View | 403 (blocked on the server) |
| User Management (`/admin/`) | View, Edit, Delete | No access | No access | No access |
| Audit log | View | No access | No access | No access |

## Departments

Each page has its own permission (`reports.view_sales` and so on). Roles and departments are both groups
holding those permissions, and a user can open a page if any of their groups allows it. In User
Management → Groups, the Administrator can add a department, tick its pages and add people to it.
`seed_roles` creates 4 examples: Sales and Marketing (`marketing1`), Finance (`finance1`, also an
Employee), Production (`production1`) and Store staff (`store1`).

## Audit log

`/audit-log/` lists every sign-in, failed sign-in, sign-out, page opened and 403, with user, page,
result, IP address and time, plus the changes made in User Management.

## Where things are

- `reports/queries.py`: every SQL query the app runs (S1 to S3, C1 to C4, dashboard).
- `reports/roles.py`: the 4 roles' default pages and the `access_required` rule that returns 403.
- `reports/audit.py`: the sign-in receivers and the middleware that write the audit log.
- `reports/sql/`: prepared Revenue and Loss (RL1 to RL5) and Cost (Co1 to Co7) queries.
- `awreports/routers.py`: keeps Django's own tables in SQLite, never in AdventureWorks.
