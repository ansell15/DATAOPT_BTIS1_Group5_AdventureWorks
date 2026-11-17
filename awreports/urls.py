from django.contrib import admin
from django.urls import include, path
from reports import views

urlpatterns = [
    path("", views.connection_check, name="connection_check"),
    path("accounts/", include("django.contrib.auth.urls")),
    path("admin/", admin.site.urls),
]
