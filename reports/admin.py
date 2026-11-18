from django.contrib import admin
from django.contrib.auth.admin import GroupAdmin
from django.contrib.auth.models import Group, Permission


class DepartmentGroupAdmin(GroupAdmin):
    """User Management → Groups is where roles and departments are made. Only the app's page
    permissions are offered, so ticking what a department may open is clear."""

    def formfield_for_manytomany(self, db_field, request=None, **kwargs):
        if db_field.name == "permissions":
            kwargs["queryset"] = Permission.objects.filter(content_type__app_label="reports").order_by("name")
        return super().formfield_for_manytomany(db_field, request, **kwargs)


admin.site.unregister(Group)
admin.site.register(Group, DepartmentGroupAdmin)
