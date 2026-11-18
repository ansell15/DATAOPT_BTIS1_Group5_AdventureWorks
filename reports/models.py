from django.db import models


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
        ]


class AuditLog(models.Model):
    """Who did what, when, from where. Written by reports.audit; read on the Audit log page; never edited."""

    ACTIONS = [("login", "Signed in"), ("login_failed", "Failed sign-in"), ("logout", "Signed out"),
               ("page_view", "Opened page"), ("denied", "Access denied")]
    time = models.DateTimeField(auto_now_add=True, db_index=True)
    # Kept when the user is deleted; username stays as typed, also for failed sign-ins.
    user = models.ForeignKey("auth.User", null=True, blank=True, on_delete=models.SET_NULL)
    username = models.CharField(max_length=150, blank=True)
    action = models.CharField(max_length=20, choices=ACTIONS, db_index=True)
    path = models.CharField(max_length=300, blank=True)
    status = models.PositiveSmallIntegerField(null=True, blank=True)
    ip = models.GenericIPAddressField(null=True, blank=True)

    class Meta:
        ordering = ["-time", "-id"]
        default_permissions = ("view",)
