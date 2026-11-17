from reports.roles import FINANCE_ROLES, user_role


def nav(request):
    """Which menu links to show. Hiding a link is only cosmetic; role_required does the real blocking."""
    if not request.user.is_authenticated:
        return {}
    role = user_role(request.user)
    return {"role": role, "can_view_finance": role in FINANCE_ROLES}
