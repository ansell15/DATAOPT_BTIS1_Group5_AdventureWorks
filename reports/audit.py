from django.contrib.auth.signals import user_logged_in, user_logged_out, user_login_failed
from django.dispatch import receiver

from reports.models import AuditLog

# The app's own pages; admin screens are covered by Django's admin history instead.
APP_PAGES = {"dashboard", "sales", "customers", "revenue_loss", "cost", "connection_check", "audit_log"}


def client_ip(request):
    # REMOTE_ADDR only: X-Forwarded-For can be typed by anyone, and this app has no proxy in front.
    return request.META.get("REMOTE_ADDR") if request is not None else None


def record(request, action, user=None, username="", status=None):
    AuditLog.objects.create(
        user=user if user is not None and user.is_authenticated else None,
        username=username or getattr(user, "username", ""), action=action,
        path=request.path[:300] if request is not None else "", status=status, ip=client_ip(request))


@receiver(user_logged_in)
def _logged_in(sender, request, user, **kwargs):
    record(request, "login", user=user)


@receiver(user_logged_out)
def _logged_out(sender, request, user, **kwargs):
    if user is not None:
        record(request, "logout", user=user)


@receiver(user_login_failed)
def _login_failed(sender, credentials, request=None, **kwargs):
    record(request, "login_failed", username=str(credentials.get("username", ""))[:150])


class AuditMiddleware:
    """Logs every 403, and pages opened by signed-in users. Other anonymous visits only reach the login page."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        response = self.get_response(request)
        user = getattr(request, "user", None)
        if response.status_code == 403:
            record(request, "denied", user=user, status=403)
        elif user is None or not user.is_authenticated:
            return response
        elif request.method == "GET" and getattr(request.resolver_match, "url_name", None) in APP_PAGES:
            record(request, "page_view", user=user, status=response.status_code)
        return response
