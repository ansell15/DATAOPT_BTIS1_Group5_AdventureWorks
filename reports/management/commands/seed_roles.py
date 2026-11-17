import os

from django.contrib.auth.models import Group, User
from django.core.management.base import BaseCommand, CommandError

from reports.roles import ROLES

DEMO_USERS = {"admin1": "Administrator", "manager1": "Manager",
              "supervisor1": "Supervisor", "employee1": "Employee"}


class Command(BaseCommand):
    help = "Create the 4 role groups and one demo user per role (password from DEMO_PASSWORD in .env)."

    def handle(self, *args, **options):
        password = os.environ.get("DEMO_PASSWORD", "")
        if not password:
            raise CommandError("Set DEMO_PASSWORD in .env first.")
        for name in ROLES:
            Group.objects.get_or_create(name=name)
        for username, role in DEMO_USERS.items():
            user, _ = User.objects.get_or_create(username=username)
            # Django admin is the User Management page, and it needs these flags.
            user.is_staff = user.is_superuser = role == "Administrator"
            user.set_password(password)
            user.save()
            user.groups.set([Group.objects.get(name=role)])
            self.stdout.write(f"{username}: {role}")
