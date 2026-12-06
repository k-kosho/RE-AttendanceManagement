from django.urls import path

from . import views

urlpatterns = [
    path("invoices/", views.invoice_action, name="invoice_action"),
    path("invoices/archive/", views.invoice_archive, name="invoice_archive"),
    path("slack/reactions/", views.reaction_status, name="reaction_status"),
    path("slack/remind/", views.remind_user, name="remind_user"),
    path("slack/remind-all/", views.remind_all, name="remind_all"),
]
