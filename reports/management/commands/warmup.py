import time
from functools import partial

from django.core.management.base import BaseCommand, CommandError
from django.db import Error

from reports import queries


class Command(BaseCommand):
    help = ("Run every report query once. After SQL Server has been idle, the first visit to Sales can take "
            "over a minute while it reloads the data; run this before a demo so no page is the slow one.")

    def handle(self, *args, **options):
        steps = [(code, partial(queries.run, sql)) for code, _, _, sql in queries.SALES + queries.CUSTOMERS]
        steps.append(("Dashboard, all years", partial(queries.dashboard_data, None)))
        steps += [(f"Dashboard, {year}", partial(queries.dashboard_data, year)) for year in queries.YEARS]
        started = time.perf_counter()
        for label, step in steps:
            began = time.perf_counter()
            try:
                step()
            except Error as exc:
                raise CommandError(f"{label} failed ({type(exc).__name__}). Is SQL Server running, "
                                   "and is AW_PASSWORD in .env right?") from exc
            self.stdout.write(f"{label}: {time.perf_counter() - began:.1f} s")
        self.stdout.write(self.style.SUCCESS(f"Ready: every page's queries ran in {time.perf_counter() - started:.1f} s."))
