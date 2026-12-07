import uuid

from django.contrib.auth.base_user import AbstractBaseUser
from django.contrib.auth.models import PermissionsMixin
from django.db import models
from django.utils import timezone

from .managers import UserManager


class User(AbstractBaseUser, PermissionsMixin):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    email = models.EmailField(unique=True)
    name = models.CharField("氏名", max_length=120)
    attendance_enabled = models.BooleanField("勤怠利用可", default=True)
    is_active = models.BooleanField(default=True)
    is_staff = models.BooleanField(default=False)
    slack_user_id = models.CharField(max_length=32, blank=True)
    legacy_id = models.CharField(max_length=120, blank=True, db_index=True)
    password_reset_required = models.BooleanField(default=False)
    deleted_at = models.DateTimeField(null=True, blank=True)
    date_joined = models.DateTimeField(default=timezone.now)

    objects = UserManager()
    USERNAME_FIELD = "email"
    REQUIRED_FIELDS = ["name"]

    class Meta:
        ordering = ["name", "email"]
        verbose_name = "ユーザー"
        verbose_name_plural = "ユーザー"
        constraints = [models.UniqueConstraint(fields=["legacy_id"], condition=~models.Q(legacy_id=""), name="unique_legacy_user_id")]

    def save(self, *args, **kwargs):
        self.email = self.email.strip().lower()
        super().save(*args, **kwargs)

    @property
    def is_admin(self):
        return self.is_active and self.deleted_at is None and hasattr(self, "admin_allowlist") and self.admin_allowlist.active

    @property
    def can_use_attendance(self):
        return self.is_active and self.deleted_at is None and self.attendance_enabled

    def has_perm(self, perm, obj=None):
        return bool(self.is_active and self.is_admin)

    def has_module_perms(self, app_label):
        return bool(self.is_active and self.is_admin)

    def __str__(self):
        return f"{self.name} <{self.email}>"

    def get_full_name(self):
        return self.name

    def get_short_name(self):
        return self.name


class AdminAllowlist(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    user = models.OneToOneField(User, on_delete=models.CASCADE, related_name="admin_allowlist")
    active = models.BooleanField(default=True)
    memo = models.CharField(max_length=250, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = "管理者許可"
        verbose_name_plural = "管理者許可"

    def __str__(self):
        return f"{self.user.email} ({'有効' if self.active else '無効'})"

    def save(self, *args, **kwargs):
        self.user.is_staff = self.active
        self.user.save(update_fields=["is_staff"])
        super().save(*args, **kwargs)


class LoginThrottle(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    email_digest = models.CharField(max_length=64, unique=True)
    failures = models.PositiveSmallIntegerField(default=0)
    blocked_until = models.DateTimeField(null=True, blank=True)
    updated_at = models.DateTimeField(auto_now=True, db_index=True)

    class Meta:
        verbose_name = "ログイン試行制限"
        verbose_name_plural = "ログイン試行制限"
