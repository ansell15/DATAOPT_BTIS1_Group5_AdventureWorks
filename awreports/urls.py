from django.urls import path
from reports import views

urlpatterns = [
    path("", views.connection_check, name="connection_check"),
]
