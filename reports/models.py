from django.conf import settings
from django.db import models

YEARS = (2011, 2012, 2013, 2014)
# Pages that can hold notes and saved views, in menu order.
PAGES = [("dashboard", "Dashboard"), ("sales", "Sales"), ("customers", "Customer Profile"),
         ("revenue_loss", "Revenue and Loss"), ("cost", "Cost")]


class ReportAccess(models.Model):
    """No table: it only holds one permission per page, which roles and departments (Groups) are given."""

    class Meta:
        managed = False
        default_permissions = ()
        permissions = [
            ("view_dashboard", "Can open Dashboard"),
            ("view_sales", "Can open Sales"),
            ("view_customers", "Can open Customer Profile"),
            ("view_revenue_loss", "Can open Revenue and Loss"),
            ("view_cost", "Can open Cost"),
            ("manage_users", "Can manage users"),
            ("manage_access", "Can manage roles and departments"),
        ]


class AuditLog(models.Model):
    """Who did what, when, from where. Written by reports.audit; read on the Audit log page; never edited."""

    ACTIONS = [("login", "Signed in"), ("login_failed", "Failed sign-in"), ("logout", "Signed out"),
               ("page_view", "Opened page"), ("denied", "Access denied"), ("export", "Downloaded data"),
               ("change", "Made a change")]
    time = models.DateTimeField(auto_now_add=True, db_index=True)
    # Kept when the user is deleted; username stays as typed, also for failed sign-ins.
    user = models.ForeignKey("auth.User", null=True, blank=True, on_delete=models.SET_NULL)
    username = models.CharField(max_length=150, blank=True)
    action = models.CharField(max_length=20, choices=ACTIONS, db_index=True)
    path = models.CharField(max_length=300, blank=True)
    status = models.PositiveSmallIntegerField(null=True, blank=True)
    ip = models.GenericIPAddressField(null=True, blank=True)
    # What changed or was downloaded, e.g. "Added user cashier2 (Employee)".
    detail = models.CharField(max_length=300, blank=True)

    class Meta:
        ordering = ["-time", "-id"]
        default_permissions = ("view",)


class KPITarget(models.Model):
    """A goal for one dashboard figure in one year (or all years). The dashboard shows progress against it."""

    METRICS = [("total_sales", "Total sales (USD)"), ("orders", "Orders"),
               ("avg_order_value", "Average order value (USD)")]
    metric = models.CharField(max_length=20, choices=METRICS)
    # Blank means all years together.
    year = models.PositiveSmallIntegerField(null=True, blank=True, choices=[(y, str(y)) for y in YEARS])
    target = models.DecimalField(max_digits=18, decimal_places=2)
    updated_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["metric", "year"]
        constraints = [models.UniqueConstraint(
            fields=["metric", "year"], name="one_target_per_metric_and_year", nulls_distinct=False,
            violation_error_message="There is already a target for this figure and year. Edit that one instead.")]

    def __str__(self):
        return f"{self.get_metric_display()} · {self.year or 'All years'}"


class ReportNote(models.Model):
    """A comment on a report page, e.g. what a manager concluded from a chart."""

    page = models.CharField(max_length=20, choices=PAGES)
    text = models.TextField(max_length=1000)
    author = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-created_at", "-id"]


class SavedFilter(models.Model):
    """A user's named view of a page (its year filter). Each user sees and changes only their own."""

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="saved_filters")
    page = models.CharField(max_length=20, choices=PAGES)
    name = models.CharField(max_length=60)
    year = models.PositiveSmallIntegerField(null=True, blank=True, choices=[(y, str(y)) for y in YEARS])
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["page", "name"]
        default_permissions = ()
        constraints = [models.UniqueConstraint(fields=["user", "page", "name"], name="unique_saved_view_name")]

    def __str__(self):
        return self.name

    @property
    def query(self):
        return f"?year={self.year}" if self.year else "?"
