from django.conf import settings
from django.contrib import admin
from django.contrib.auth import views as auth_views
from django.contrib.staticfiles.views import serve
from django.urls import include, path, re_path
from reports import views

urlpatterns = [
    path("", views.dashboard, name="dashboard"),
    path("connection-check/", views.connection_check, name="connection_check"),
    path("sales/", views.sales, name="sales"),
    path("customers/", views.customers, name="customers"),
    path("revenue-loss/", views.revenue_loss, name="revenue_loss"),
    path("cost/", views.cost, name="cost"),
    path("kpi-targets/", views.kpi_targets, name="kpi_targets"),
    path("kpi-targets/<int:pk>/", views.kpi_targets, name="kpi_target_edit"),
    path("kpi-targets/<int:pk>/delete/", views.kpi_target_delete, name="kpi_target_delete"),
    path("notes/<str:page>/add/", views.note_add, name="note_add"),
    path("notes/<int:pk>/edit/", views.note_edit, name="note_edit"),
    path("notes/<int:pk>/delete/", views.note_delete, name="note_delete"),
    path("saved-views/", views.saved_views, name="saved_views"),
    path("saved-views/<str:page>/add/", views.saved_view_add, name="saved_view_add"),
    path("users/", views.users, name="users"),
    path("users/new/", views.user_edit, name="user_add"),
    path("users/<int:pk>/", views.user_edit, name="user_edit"),
    path("users/<int:pk>/delete/", views.user_delete, name="user_delete"),
    path("access/", views.access, name="access"),
    path("access/departments/add/", views.department_add, name="department_add"),
    path("access/departments/<int:pk>/delete/", views.department_delete, name="department_delete"),
    path("audit-log/", views.audit_log, name="audit_log"),
    # Someone already signed in goes to the dashboard instead of seeing the login form under the top bar.
    path("accounts/login/", auth_views.LoginView.as_view(redirect_authenticated_user=True), name="login"),
    path("accounts/", include("django.contrib.auth.urls")),
    # Django's own admin stays as a fallback for the superuser; the app's Users and Roles pages replace it.
    path("admin/", admin.site.urls),
]

if not settings.DEBUG:
    # runserver only serves CSS, JS and fonts by itself in debug mode. The app runs on one laptop for the demo,
    # so with debug off Django serves them here too instead of needing a separate web server.
    urlpatterns.append(re_path(r"^static/(?P<path>.*)$", serve, {"insecure": True}))
