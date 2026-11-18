from reports.roles import user_department, user_role


def nav(request):
    """Who is signed in. Menu links use Django's perms; hiding a link is only cosmetic, access_required does the real blocking."""
    if not request.user.is_authenticated:
        return {}
    return {"role": user_role(request.user), "department": user_department(request.user)}
