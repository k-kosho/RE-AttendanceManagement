from django.urls import path

from . import views

urlpatterns = [
    path("", views.attendance_form, name="attendance_form"),
    path("history/", views.history, name="attendance_history"),
    path("summary/", views.monthly_summary, name="monthly_summary"),
]
