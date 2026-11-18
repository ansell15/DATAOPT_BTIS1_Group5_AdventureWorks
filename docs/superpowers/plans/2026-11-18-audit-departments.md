# Audit Logs and Department Access Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Page access by permission (roles and admin-made departments), plus an audit log of sign-ins, page views and 403s with an Audit log page.

**Architecture:** An unmanaged `ReportAccess` model carries one custom permission per page; roles and departments are Django Groups holding those permissions; `access_required(perm)` replaces `role_required`. A post_migrate handler gives the 4 role groups their permissions on first creation. `AuditLog` rows come from auth signals and a middleware.

**Tech Stack:** Django 5.2, SQLite (default DB), existing templates/CSS.

**Spec:** `docs/superpowers/specs/2026-11-18-audit-departments-design.md`

## Global Constraints
- The 4 roles keep today's access: Employee = dashboard, sales, customers; Manager and Supervisor add revenue and loss, cost; Administrator everything.
- Nothing migrates to AdventureWorks (router unchanged); new tables live in `default`.
- IP comes from `REMOTE_ADDR` only.
- Tests keep `databases = {"default"}`; all 51 existing tests stay green (edited only where they named `role_required`/`FINANCE_ROLES`).

## Review Focus
1. A group created by `make_user(role=...)` in tests or by hand before migrate must still end up with its permissions (post_migrate on creation only).
2. admin edits to a role's permissions must survive the next `migrate` (never overwrite existing groups).
3. Static files, the admin's own pages and anonymous requests must not flood the log; 403s are logged even on admin pages.
4. A failed sign-in for a username that doesn't exist logs without crashing (user = None).
5. Department-only users (no role) see the right menu links and a 403 page that names their department.

---

### Task 1: Permission-based access and departments

**Files:**
- Create: `reports/models.py` (ReportAccess), `reports/apps.py` (ReportsConfig, post_migrate), `reports/admin.py` (Group form limited to app permissions), `reports/migrations/0001_initial.py`
- Modify: `reports/roles.py`, `reports/views.py`, `reports/context_processors.py`, `reports/templates/base.html`, `reports/templates/403.html`, `reports/management/commands/seed_roles.py`, `reports/tests.py`

**Interfaces:**
- Produces: `PAGE_PERMS = {"dashboard": "reports.view_dashboard", ...}`; `ROLE_PERMS: dict[str, tuple[str, ...]]` (codenames); `access_required(perm: str)`; `user_role(user) -> str | None` (unchanged); `user_department(user) -> str | None`; `DEPARTMENTS: dict[str, tuple[str, ...]]`.

- [ ] Step 1: Tests (fail first): `test_role_groups_get_page_permissions` (Employee has view_sales, lacks view_cost; Manager has view_cost); `test_department_user_opens_only_granted_pages` (group "Store staff" with view_dashboard+view_sales: /sales/ 200, /customers/ 403); `test_department_adds_to_role` (Employee + group with view_cost → /cost/ 200); `test_existing_group_permissions_not_overwritten_on_migrate` (remove view_sales from Employee, call `ensure_role_groups()`, still absent); `test_seed_creates_departments` (store1 department "Store staff", finance1 role Employee + department Finance, opens /cost/); `test_topbar_shows_department`; `test_403_names_department`; `test_group_admin_lists_only_page_permissions`.
- [ ] Step 2: Run `python manage.py test reports` → new tests fail.
- [ ] Step 3: Implement; probe view in tests switches to `access_required("reports.view_cost")`.
- [ ] Step 4: Run `python manage.py makemigrations reports` then `python manage.py test reports` → all pass.
- [ ] Step 5: Commit `feat: page permissions for roles and departments; admin can create departments`.

### Task 2: Audit log

**Files:**
- Create: `reports/audit.py` (signal receivers, `AuditMiddleware`, `client_ip`), `reports/templates/reports/audit_log.html`, migration for AuditLog
- Modify: `reports/models.py` (AuditLog), `awreports/settings.py` (middleware after AuthenticationMiddleware), `awreports/urls.py` (`audit-log/`), `reports/views.py` (`audit_log`), `base.html` (nav link when `perms.reports.view_auditlog`), `reports/tests.py`

**Interfaces:**
- Consumes: `access_required`.
- Produces: `AuditLog(time, user, username, action, path, status, ip)`, actions `login, login_failed, logout, page_view, denied`.

- [ ] Step 1: Tests (fail first): login logs `login` with IP; wrong password logs `login_failed` with the typed username and user None; unknown username logs too; logout logs `logout`; opening /sales/ logs `page_view` 200; employee on /cost/ logs `denied` 403; static and anonymous requests not logged; /audit-log/ 200 for admin, 403 for manager; filter by action shows only that action; page lists admin LogEntry changes.
- [ ] Step 2: Run tests → fail.
- [ ] Step 3: Implement.
- [ ] Step 4: makemigrations, run whole suite → pass.
- [ ] Step 5: Commit `feat: audit log of sign-ins, page views and 403s, with an Audit log page`.
