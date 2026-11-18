from functools import wraps

from django.contrib.auth.decorators import login_required
from django.contrib.auth.models import Group, Permission
from django.core.exceptions import PermissionDenied

ROLES = ("Administrator", "Manager", "Supervisor", "Employee")

_EVERYONE = ("view_dashboard", "view_sales", "view_customers")
# Revenue and Loss and Cost show cost and loss figures, so Employee is left out.
_FINANCE = _EVERYONE + ("view_revenue_loss", "view_cost")
ROLE_PERMS = {
    "Administrator": _FINANCE + ("view_auditlog",),
    "Manager": _FINANCE,
    "Supervisor": _FINANCE,
    "Employee": _EVERYONE,
}


def page_permissions(codenames):
    return Permission.objects.filter(content_type__app_label="reports", codename__in=codenames)


def ensure_role_groups():
    """Give a role group its default pages when it has none (new, or made before page permissions
    existed). A group with any permissions is left alone, so changes made in User Management survive migrate."""
    for name, codenames in ROLE_PERMS.items():
        group = Group.objects.filter(name=name).first() or Group.objects.create(name=name)
        if not group.permissions.exists():
            group.permissions.set(page_permissions(codenames))


def user_role(user):
    if user.is_superuser:
        return "Administrator"
    group = user.groups.filter(name__in=ROLES).first()
    return group.name if group else None


def user_department(user):
    """Any group that isn't one of the 4 roles is a department made in User Management."""
    group = user.groups.exclude(name__in=ROLES).order_by("name").first()
    return group.name if group else None


def access_required(perm):
    """Checked on the server for every request, so typing the URL can't get around a hidden menu link."""
    def decorator(view):
        @login_required
        @wraps(view)
        def wrapper(request, *args, **kwargs):
            if not request.user.has_perm(perm):
                raise PermissionDenied
            return view(request, *args, **kwargs)
        return wrapper
    return decorator
