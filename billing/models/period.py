import uuid

from django.conf import settings
from django.db import models


class InvoicePeriod(models.Model):
    """A billing month and its submission window configuration."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    period = models.DateField(unique=True, help_text="請求対象月の1日")
    submission_deadline = models.DateTimeField(null=True, blank=True)
    created_by = models.ForeignKey(  # ty: ignore[deprecated]
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="created_invoice_periods",
    )
    updated_by = models.ForeignKey(  # ty: ignore[deprecated]
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="updated_invoice_periods",
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-period"]
        verbose_name = "請求対象期間"
        verbose_name_plural = "請求対象期間"

    def __str__(self):
        return self.period.strftime("%Y年%m月")
