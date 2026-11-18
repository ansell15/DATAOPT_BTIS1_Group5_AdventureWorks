from django.contrib import admin
from django.contrib.auth import views as auth_views
from django.urls import include, path
from reports import views

urlpatterns = [
    path("", views.dashboard, name="dashboard"),
    path("connection-check/", views.connection_check, name="connection_check"),
    path("sales/", views.sales, name="sales"),
    path("customers/", views.customers, name="customers"),
    path("revenue-loss/", views.revenue_loss, name="revenue_loss"),
    path("cost/", views.cost, name="cost"),
    path("audit-log/", views.audit_log, name="audit_log"),
    # Someone already signed in goes to the dashboard instead of seeing the login form under the top bar.
    path("accounts/login/", auth_views.LoginView.as_view(redirect_authenticated_user=True), name="login"),
    path("accounts/", include("django.contrib.auth.urls")),
    path("admin/", admin.site.urls),
]
