from functools import wraps

from django.contrib.auth.decorators import login_required
from django.contrib.auth.models import Group, Permission
from django.core.exceptions import PermissionDenied

ROLES = ("Administrator", "Manager", "Supervisor", "Employee")

# Each feature's permissions, in the order the Roles and access page lists them.
FEATURES = {
    "pages": ("view_dashboard", "view_sales", "view_customers", "view_revenue_loss", "view_cost"),
    "kpi": ("view_kpitarget", "add_kpitarget", "change_kpitarget", "delete_kpitarget"),
    "notes": ("view_reportnote", "add_reportnote", "change_reportnote", "delete_reportnote"),
    "audit": ("view_auditlog",),
    "users": ("manage_users", "manage_access"),
}
_EVERYONE = ("view_dashboard", "view_sales", "view_customers")
_ALL = {name: perms for name, perms in FEATURES.items()}
# The RBAC matrix from the reports. Revenue and Loss and Cost show cost and loss figures, so Employee is left out.
ROLE_DEFAULTS = {
    "Administrator": _ALL,
    "Manager": {"pages": FEATURES["pages"], "kpi": ("view_kpitarget", "add_kpitarget", "change_kpitarget"),
                "notes": FEATURES["notes"]},
    "Supervisor": {"pages": FEATURES["pages"], "kpi": ("view_kpitarget",),
                   "notes": ("view_reportnote", "add_reportnote", "change_reportnote")},
    "Employee": {"pages": _EVERYONE, "notes": ("view_reportnote",)},
}
ROLE_PERMS = {role: tuple(p for perms in features.values() for p in perms) for role, features in ROLE_DEFAULTS.items()}


def page_permissions(codenames):
    return Permission.objects.filter(content_type__app_label="reports", codename__in=codenames)


def ensure_role_groups():
    """Give each role its default permissions for any feature it has none of (a new role, or a feature added
    after the role was made). A feature the role already has some permissions for is left alone, so changes
    made on the Roles and access page survive migrate."""
    for name, features in ROLE_DEFAULTS.items():
        group = Group.objects.filter(name=name).first() or Group.objects.create(name=name)
        held = set(group.permissions.filter(content_type__app_label="reports").values_list("codename", flat=True))
        for feature, codenames in FEATURES.items():
            if not held & set(codenames) and features.get(feature):
                group.permissions.add(*page_permissions(features[feature]))


def user_role(user):
    if user.is_superuser:
        return "Administrator"
    group = user.groups.filter(name__in=ROLES).first()
    return group.name if group else None


def user_department(user):
    """Any group that isn't one of the 4 roles is a department made on the Roles and access page."""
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
