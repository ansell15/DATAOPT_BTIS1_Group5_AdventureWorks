from functools import wraps

from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied

ROLES = ("Administrator", "Manager", "Supervisor", "Employee")
# Revenue and Loss and Cost show cost and loss figures, so Employee is left out.
FINANCE_ROLES = ("Administrator", "Manager", "Supervisor")


def user_role(user):
    if user.is_superuser:
        return "Administrator"
    group = user.groups.filter(name__in=ROLES).first()
    return group.name if group else None


def role_required(*roles):
    """Checked on the server for every request, so typing the URL can't get around a hidden menu link."""
    def decorator(view):
        @login_required
        @wraps(view)
        def wrapper(request, *args, **kwargs):
            if user_role(request.user) not in roles:
                raise PermissionDenied
            return view(request, *args, **kwargs)
        return wrapper
    return decorator
