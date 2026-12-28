import uuid

from django.conf import settings
from django.db import models
from django.db.models import Q


class Invoice(models.Model):
    class Status(models.TextChoices):
        ISSUED = "issued", "発行済み・未提出"
        SUBMITTED = "submitted", "提出済み"
        CORRECTION_REQUESTED = "correction_requested", "修正依頼中"
        RECEIVED = "received", "管理者確認済み"
        FAILED = "failed", "生成失敗"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="invoices")
    invoice_period = models.ForeignKey("billing.InvoicePeriod", on_delete=models.PROTECT, related_name="invoices")
    sequence = models.PositiveIntegerField()
    version = models.PositiveSmallIntegerField(default=1)
    status = models.CharField(max_length=32, choices=Status.choices, default=Status.ISSUED)
    subtotal = models.DecimalField(max_digits=12, decimal_places=0, default=0)
    tax = models.DecimalField(max_digits=12, decimal_places=0, default=0)
    total = models.DecimalField(max_digits=12, decimal_places=0, default=0)
    calculation_snapshot = models.JSONField(default=dict)
    pdf = models.BinaryField(null=True, blank=True)
    issued_at = models.DateTimeField(auto_now_add=True)
    submitted_at = models.DateTimeField(null=True, blank=True)
    received_at = models.DateTimeField(null=True, blank=True)
    correction_requested_at = models.DateTimeField(null=True, blank=True)
    correction_requested_by = models.ForeignKey(  # ty: ignore[deprecated]
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="invoice_correction_requests",
    )
    correction_reason = models.TextField(blank=True)
    reissue_of = models.ForeignKey("self", null=True, blank=True, on_delete=models.PROTECT, related_name="reissues")

    class Meta:
        ordering = ["-invoice_period__period", "user__name", "-version"]
        constraints = [
            models.UniqueConstraint(
                fields=["user", "invoice_period", "version"], name="unique_invoice_user_period_version"
            ),
            models.UniqueConstraint(
                fields=["user", "invoice_period"],
                condition=Q(reissue_of__isnull=True),
                name="unique_original_invoice_user_period",
            ),
            models.CheckConstraint(condition=Q(sequence__gte=1), name="invoice_sequence_positive"),
            models.CheckConstraint(condition=Q(version__gte=1), name="invoice_version_positive"),
            models.CheckConstraint(condition=Q(subtotal__gte=0), name="invoice_subtotal_nonnegative"),
            models.CheckConstraint(condition=Q(tax__gte=0), name="invoice_tax_nonnegative"),
            models.CheckConstraint(condition=Q(total__gte=0), name="invoice_total_nonnegative"),
        ]
        indexes = [models.Index(fields=["invoice_period", "status"], name="invoice_period_status_idx")]
        verbose_name = "請求書"
        verbose_name_plural = "請求書"

    def __str__(self):
        return f"{self.user.name} {self.period:%Y年%m月} v{self.version}"

    @property
    def period(self):
        """Keep the existing display API while the database uses InvoicePeriod."""
        return self.invoice_period.period
