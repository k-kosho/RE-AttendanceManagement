from django.shortcuts import get_object_or_404

from .models import Invoice


def invoices_visible_to(user):
    """Return only invoices the requester may read, scoped in the DB query."""
    invoices = Invoice.objects.all()
    if not user.is_authenticated:
        return invoices.none()
    if user.is_admin:
        return invoices
    return invoices.filter(user_id=user.pk)


def get_accessible_invoice_or_404(*, user, invoice_id):
    return get_object_or_404(invoices_visible_to(user), pk=invoice_id)
