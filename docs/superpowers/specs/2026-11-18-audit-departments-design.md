# Audit logs and department access: design

## Why
Sir Bob's PR1 comments asked for audit logs (required) and RBAC that covers more than the 4 roles: store people, employees and departments, with an admin who can give different people different capabilities. Both go into PR2 (due Nov 21, 2026).

## Goals
- Access is granted by page permission, not by a hard-coded role list.
- admin1 can create a department in User Management, tick which pages it opens, and add people, with no code change.
- A person can have a role (level) and a department (area); they may open a page if either grants it.
- Every sign-in, failed sign-in, sign-out, page opened and 403 is recorded with who, what, when and IP, and admin1 can read it on an Audit log page.

## Non-goals and anti-goals
- No row-level limits (store staff do not get only their own store's rows).
- No export of the log, no editing or deleting log entries from the app.
- The 4 existing roles must keep exactly today's access; breaking a demo account is a failure.

## Approaches
1. **Django permissions on groups (chosen).** One custom permission per page on an unmanaged model; roles and departments are both Groups. Uses the built-in User Management screens, little new code.
2. Separate Department model with its own page list: duplicates what Groups and permissions already do.
3. Row-level scoping per store: far bigger, not asked for.

## Decisions
- Permissions (app `reports`, unmanaged model `ReportAccess`): `view_dashboard`, `view_sales`, `view_customers`, `view_revenue_loss`, `view_cost`. The Audit log page uses `reports.view_auditlog` (the AuditLog model's default view permission).
- Role grants, filled after migrate into any role group that has no permissions; a group with permissions is never overwritten:
  - Administrator: all of the above plus `view_auditlog` (admin1 is also a superuser).
  - Manager, Supervisor: dashboard, sales, customers, revenue and loss, cost.
  - Employee: dashboard, sales, customers.
- `/connection-check/` needs `view_dashboard`. `/` sends a user without the dashboard to their first allowed page; a user with no pages gets the 403.
- Any group whose name is not one of the 4 roles is a department. The top bar shows "Role · Department", the department alone, or "No role".
- `seed_roles` also creates example departments and one demo user each (password from DEMO_PASSWORD):
  - Sales and Marketing (dashboard, sales, customers): `marketing1`, department only.
  - Finance (revenue and loss, cost): `finance1`, Employee + Finance, showing a department adding access.
  - Production (dashboard, cost): `production1`, department only.
  - Store staff (dashboard, sales): `store1`, department only.
- User Management's group page lists only the app's page permissions, so ticking them is clear.
- AuditLog fields: time, user (nullable), username, action (login, login_failed, logout, page_view, denied), path, status code, IP (REMOTE_ADDR only; X-Forwarded-For is not trusted).
- Sign-ins and sign-outs come from Django's auth signals; page views and 403s from a middleware that logs signed-in requests to the app's named pages, and every 403.
- Audit log page `/audit-log/`: newest first, 50 per page, filters by username and action; a second card lists User Management changes from Django's own admin history.
- The 403 page names the person's role or department.

## Left to the builder
Markup and wording on the new page, test names, and migration layout.
