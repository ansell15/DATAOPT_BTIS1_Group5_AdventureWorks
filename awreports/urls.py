from django.contrib import admin
from django.urls import include, path
from reports import views

urlpatterns = [
    path("", views.dashboard, name="dashboard"),
    path("connection-check/", views.connection_check, name="connection_check"),
    path("sales/", views.sales, name="sales"),
    path("customers/", views.customers, name="customers"),
    path("revenue-loss/", views.revenue_loss, name="revenue_loss"),
    path("cost/", views.cost, name="cost"),
    path("accounts/", include("django.contrib.auth.urls")),
    path("admin/", admin.site.urls),
]
