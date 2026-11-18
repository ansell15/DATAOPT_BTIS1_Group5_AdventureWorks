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
