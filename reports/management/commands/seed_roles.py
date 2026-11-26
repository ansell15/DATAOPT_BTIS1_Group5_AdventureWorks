import os

from decimal import Decimal

from django.contrib.auth.models import Group, User
from django.core.management.base import BaseCommand, CommandError

from reports.models import KPITarget
from reports.roles import ensure_role_groups, page_permissions

DEMO_USERS = {"admin1": "Administrator", "manager1": "Manager",
              "supervisor1": "Supervisor", "employee1": "Employee"}

# Example departments, named after AdventureWorks' own. Admin can add more in User Management → Groups.
DEPARTMENTS = {
    "Sales and Marketing": ("view_dashboard", "view_sales", "view_customers"),
    "Finance": ("view_revenue_loss", "view_cost"),
    "Production": ("view_dashboard", "view_cost"),
    "Store staff": ("view_dashboard", "view_sales"),
}
# username: (role or None, department). finance1 shows a department adding pages to a role.
DEPARTMENT_USERS = {"marketing1": (None, "Sales and Marketing"), "finance1": ("Employee", "Finance"),
                    "production1": (None, "Production"), "store1": (None, "Store staff")}
# Example KPI targets for the demo, set only when there are none: (figure, year, target).
DEMO_TARGETS = [("total_sales", 2012, Decimal("35000000")), ("total_sales", 2013, Decimal("45000000")),
                ("orders", 2013, Decimal("14000")), ("avg_order_value", 2013, Decimal("3000"))]


class Command(BaseCommand):
    help = ("Create the 4 roles, the example departments, one demo user each (password from DEMO_PASSWORD in .env) "
            "and example KPI targets.")

    def handle(self, *args, **options):
        password = os.environ.get("DEMO_PASSWORD", "")
        if not password:
            raise CommandError("Set DEMO_PASSWORD in .env first.")
        ensure_role_groups()
        for name, codenames in DEPARTMENTS.items():
            group, _ = Group.objects.get_or_create(name=name)
            # Same rule as the roles: fill an empty group, leave one admin has set up alone.
            if not group.permissions.exists():
                group.permissions.set(page_permissions(codenames))
        users = {u: [r] for u, r in DEMO_USERS.items()}
        users.update({u: [g for g in (r, d) if g] for u, (r, d) in DEPARTMENT_USERS.items()})
        for username, groups in users.items():
            user, _ = User.objects.get_or_create(username=username)
            # Django's own admin stays as a fallback for the superuser, and it needs these flags.
            user.is_staff = user.is_superuser = groups == ["Administrator"]
            user.set_password(password)
            user.save()
            user.groups.set(Group.objects.filter(name__in=groups))
            self.stdout.write(f"{username}: {' + '.join(groups)}")
        if not KPITarget.objects.exists():
            for metric, year, target in DEMO_TARGETS:
                KPITarget.objects.create(metric=metric, year=year, target=target)
            self.stdout.write(f"{len(DEMO_TARGETS)} example KPI targets")
