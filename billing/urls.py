from django.urls import path

from . import views

urlpatterns = [
    path("", views.invoice_list, name="invoice_list"),
    path("profile/", views.billing_profile, name="billing_profile"),
    path("<uuid:invoice_id>/download/", views.download_invoice, name="invoice_download"),
]
