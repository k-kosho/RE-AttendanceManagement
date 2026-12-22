import uuid

from django.conf import settings
from django.db import models
from django.db.models import F, Q

from projects.models import Project


class Attendance(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="attendances")
    project = models.ForeignKey(Project, on_delete=models.PROTECT, related_name="attendances")
    project_name_snapshot = models.CharField(max_length=160)
    work_content = models.TextField()
    start_at = models.DateTimeField(db_index=True)
    end_at = models.DateTimeField(db_index=True)
    submitted_at = models.DateTimeField(auto_now_add=True)
    submission_key = models.UUIDField(default=uuid.uuid4, unique=True)
    rate_snapshot = models.JSONField(default=dict, blank=True)

    class Meta:
        ordering = ["-start_at"]
        indexes = [models.Index(fields=["user", "start_at", "end_at"], name="attendance_user_interval_idx")]
        constraints = [
            models.CheckConstraint(
                condition=models.Q(end_at__gt=models.F("start_at")), name="attendance_end_after_start"
            )
        ]
        verbose_name = "勤怠"
        verbose_name_plural = "勤怠"

    def __str__(self):
        return f"{self.user} / {self.project_name_snapshot} / {self.start_at:%Y-%m-%d %H:%M}"


class AttendanceDraft(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    user = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="attendance_draft")
    project = models.ForeignKey(Project, null=True, blank=True, on_delete=models.SET_NULL)
    # 既存データに NULL が入り得るため null=True を維持する（データ移行は別対応）。
    work_content = models.TextField(null=True, blank=True)  # noqa: DJ001
    start_at = models.DateTimeField(null=True, blank=True)
    end_at = models.DateTimeField(null=True, blank=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "勤怠一時保存"
        verbose_name_plural = "勤怠一時保存"
        constraints = [
            models.CheckConstraint(
                condition=Q(start_at__isnull=True) | Q(end_at__isnull=True) | Q(end_at__gt=F("start_at")),
                name="attendance_draft_end_after_start",
            ),
        ]

    def __str__(self):
        return f"{self.user} / {self.updated_at:%Y-%m-%d %H:%M}"
