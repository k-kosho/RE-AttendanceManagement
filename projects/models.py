import uuid

from django.conf import settings
from django.db import models


class Project(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    name = models.CharField(max_length=160, unique=True)
    hourly_wage = models.DecimalField(max_digits=10, decimal_places=2)
    active = models.BooleanField(default=True)
    available_to_all = models.BooleanField(default=False)
    legacy_id = models.CharField(max_length=120, blank=True, db_index=True)
    users = models.ManyToManyField(
        settings.AUTH_USER_MODEL, through="ProjectAssignment", related_name="projects", blank=True
    )

    class Meta:
        ordering = ["name"]
        verbose_name = "PJ"
        verbose_name_plural = "PJ"
        constraints = [
            models.CheckConstraint(condition=models.Q(hourly_wage__gte=0), name="project_hourly_wage_nonnegative"),
            models.UniqueConstraint(
                fields=["legacy_id"], condition=~models.Q(legacy_id=""), name="unique_legacy_project_id"
            ),
        ]

    def __str__(self):
        return self.name


class ProjectAssignment(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    project = models.ForeignKey(Project, on_delete=models.CASCADE, related_name="assignments")
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="project_assignments")

    class Meta:
        constraints = [models.UniqueConstraint(fields=["project", "user"], name="unique_project_user_assignment")]
        verbose_name = "PJ割当"
        verbose_name_plural = "PJ割当"

    def __str__(self):
        return f"{self.user} — {self.project}"


class WageUpgrade(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="wage_upgrades")
    project = models.ForeignKey(Project, on_delete=models.PROTECT, related_name="wage_upgrades")
    increment = models.DecimalField(max_digits=10, decimal_places=2)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["user", "project"], name="unique_user_project_wage_upgrade"),
            models.CheckConstraint(condition=models.Q(increment__gte=0), name="wage_upgrade_increment_nonnegative"),
        ]
        verbose_name = "時給増分"
        verbose_name_plural = "時給増分"

    def __str__(self):
        return f"{self.user} / {self.project}: +{self.increment}円"


class RoleAllowance(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    name = models.CharField(max_length=120)
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="role_allowances")
    hourly_price = models.DecimalField(max_digits=10, decimal_places=2)
    deleted_at = models.DateTimeField(null=True, blank=True)
    legacy_id = models.CharField(max_length=120, blank=True, db_index=True)

    class Meta:
        ordering = ["user__name", "name"]
        verbose_name = "役職手当"
        verbose_name_plural = "役職手当"
        constraints = [
            models.UniqueConstraint(
                fields=["legacy_id"], condition=~models.Q(legacy_id=""), name="unique_legacy_allowance_id"
            ),
            models.CheckConstraint(condition=models.Q(hourly_price__gte=0), name="role_allowance_price_nonnegative"),
        ]

    def __str__(self):
        return f"{self.user} / {self.name}"

    @property
    def active(self):
        return self.deleted_at is None
