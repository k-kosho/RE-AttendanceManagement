from django.urls import path

from . import views

app_name = "api"

urlpatterns = [
    path("health/", views.health, name="health"),
    path("auth/csrf/", views.csrf_token, name="csrf_token"),
]
