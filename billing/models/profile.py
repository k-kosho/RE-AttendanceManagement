import uuid

from django.conf import settings
from django.db import models
from django.db.models import Q


class UserBillingProfile(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    user = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="billing_profile")
    legal_name = models.CharField(max_length=160, blank=True)
    postal_code = models.CharField(max_length=20, blank=True)
    address = models.TextField(blank=True)
    phone_number = models.CharField(max_length=40, blank=True)
    bank_name = models.CharField(max_length=120, blank=True)
    branch_name = models.CharField(max_length=120, blank=True)
    account_type = models.CharField(max_length=40, blank=True)
    account_number = models.CharField(max_length=40, blank=True)
    account_holder = models.CharField(max_length=120, blank=True)
    is_invoice_registered = models.BooleanField(default=False)
    invoice_registration_number = models.CharField(max_length=20, blank=True)
    next_invoice_sequence = models.PositiveIntegerField(default=1)

    class Meta:
        verbose_name = "請求情報"
        verbose_name_plural = "請求情報"
        constraints = [
            models.CheckConstraint(condition=Q(next_invoice_sequence__gte=1), name="billing_next_sequence_positive"),
        ]

    def __str__(self):
        return f"請求情報: {self.user}"
