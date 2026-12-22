import uuid

from django.conf import settings
from django.db import models, transaction
from django.db.models import F, Q
from django.utils import timezone


class AdminExecutionLog(models.Model):
    class Status(models.TextChoices):
        RUNNING = "running", "実行中"
        SUCCESS = "success", "成功"
        PARTIAL = "partial", "一部失敗"
        FAILED = "failed", "失敗"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    operator = models.ForeignKey(  # ty: ignore[deprecated]
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, related_name="admin_logs"
    )
    action = models.CharField(max_length=80)
    period = models.DateField(null=True, blank=True)
    status = models.CharField(max_length=16, choices=Status.choices, default=Status.RUNNING)
    message = models.TextField(blank=True)
    started_at = models.DateTimeField(auto_now_add=True)
    finished_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-started_at"]
        verbose_name = "管理操作ログ"
        verbose_name_plural = "管理操作ログ"
        constraints = [
            models.CheckConstraint(
                condition=Q(finished_at__isnull=True) | Q(finished_at__gte=F("started_at")),
                name="admin_log_finish_after_start",
            ),
        ]

    def __str__(self):
        return f"{self.action} / {self.status} / {self.started_at:%Y-%m-%d %H:%M}"

    @classmethod
    @transaction.atomic
    def record_completed(cls, **kwargs):
        """Create a completed log without violating finish-after-start ordering."""
        entry = cls.objects.create(finished_at=None, **kwargs)
        entry.finished_at = timezone.now()
        entry.save(update_fields=["finished_at"])
        return entry


class AdminBatchLock(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    name = models.CharField(max_length=40, default="invoice_batch", unique=True)
    locked_until = models.DateTimeField(null=True, blank=True)
    owner = models.ForeignKey(  # ty: ignore[deprecated]
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True
    )

    class Meta:
        verbose_name = "一括処理ロック"
        verbose_name_plural = "一括処理ロック"

    def __str__(self):
        return self.name
