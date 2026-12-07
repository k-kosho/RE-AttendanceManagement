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


class Invoice(models.Model):
    class Status(models.TextChoices):
        ISSUED = "issued", "発行済み"
        FAILED = "failed", "失敗"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="invoices")
    period = models.DateField(help_text="請求対象月の1日")
    sequence = models.PositiveIntegerField()
    version = models.PositiveSmallIntegerField(default=1)
    status = models.CharField(max_length=16, choices=Status.choices, default=Status.ISSUED)
    subtotal = models.DecimalField(max_digits=12, decimal_places=0, default=0)
    tax = models.DecimalField(max_digits=12, decimal_places=0, default=0)
    total = models.DecimalField(max_digits=12, decimal_places=0, default=0)
    calculation_snapshot = models.JSONField(default=dict)
    pdf = models.BinaryField(null=True, blank=True)
    issued_at = models.DateTimeField(auto_now_add=True)
    reissue_of = models.ForeignKey("self", null=True, blank=True, on_delete=models.PROTECT, related_name="reissues")

    class Meta:
        ordering = ["-period", "user__name", "-version"]
        constraints = [
            models.UniqueConstraint(fields=["user", "period", "version"], name="unique_invoice_user_period_version"),
            models.UniqueConstraint(fields=["user", "period"], condition=Q(reissue_of__isnull=True), name="unique_original_invoice_user_period"),
            models.CheckConstraint(condition=Q(sequence__gte=1), name="invoice_sequence_positive"),
            models.CheckConstraint(condition=Q(version__gte=1), name="invoice_version_positive"),
            models.CheckConstraint(condition=Q(subtotal__gte=0), name="invoice_subtotal_nonnegative"),
            models.CheckConstraint(condition=Q(tax__gte=0), name="invoice_tax_nonnegative"),
            models.CheckConstraint(condition=Q(total__gte=0), name="invoice_total_nonnegative"),
        ]
        indexes = [models.Index(fields=["period", "status"], name="invoice_period_status_idx")]
        verbose_name = "請求書"
        verbose_name_plural = "請求書"

    def __str__(self):
        return f"{self.user.name} {self.period:%Y年%m月} v{self.version}"


class BillNotice(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    period = models.DateField()
    channel_id = models.CharField(max_length=80)
    message_ts = models.CharField(max_length=40)
    text = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]
        verbose_name = "請求Slack投稿"
        verbose_name_plural = "請求Slack投稿"
