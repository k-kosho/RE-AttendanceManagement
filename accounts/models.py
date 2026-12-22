import uuid

from django.conf import settings
from django.contrib.auth.base_user import AbstractBaseUser
from django.contrib.auth.models import PermissionsMixin
from django.core.exceptions import ValidationError
from django.db import models, transaction
from django.utils import timezone
from django.utils.crypto import salted_hmac

from .managers import UserManager


def _ensure_another_active_admin(*, exclude_allowlist_id=None, exclude_user_id=None, lock=False):
    queryset = AdminAllowlist.objects.filter(
        active=True,
        user__is_active=True,
        user__deleted_at__isnull=True,
    )
    if lock:
        active_admins = list(queryset.order_by("pk").select_for_update().values_list("pk", "user_id"))
    else:
        active_admins = list(queryset.values_list("pk", "user_id"))
    remaining_admins = [
        (allowlist_id, user_id)
        for allowlist_id, user_id in active_admins
        if allowlist_id != exclude_allowlist_id and user_id != exclude_user_id
    ]
    if not remaining_admins:
        raise ValidationError("最後の有効な管理者は無効化・削除できません")


def has_other_active_admin(*, exclude_allowlist_id=None, exclude_user_id=None):
    queryset = AdminAllowlist.objects.filter(
        active=True,
        user__is_active=True,
        user__deleted_at__isnull=True,
    )
    if exclude_allowlist_id is not None:
        queryset = queryset.exclude(pk=exclude_allowlist_id)
    if exclude_user_id is not None:
        queryset = queryset.exclude(user_id=exclude_user_id)
    return queryset.exists()


class User(AbstractBaseUser, PermissionsMixin):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)  # ty: ignore[incompatible-attribute-override]
    email = models.EmailField(unique=True)
    google_sub = models.CharField(max_length=255, blank=True, default="")
    name = models.CharField("氏名", max_length=120)
    attendance_enabled = models.BooleanField("勤怠利用可", default=True)
    is_active = models.BooleanField(default=True)
    is_staff = models.BooleanField(default=False)
    slack_user_id = models.CharField(max_length=32, blank=True)
    legacy_id = models.CharField(max_length=120, blank=True, db_index=True)
    password_reset_required = models.BooleanField(default=False)
    must_change_password = models.BooleanField(default=True)
    deleted_at = models.DateTimeField(null=True, blank=True)
    date_joined = models.DateTimeField(default=timezone.now)

    objects = UserManager()
    USERNAME_FIELD = "email"
    REQUIRED_FIELDS = ["name"]

    class Meta:
        ordering = ["name", "email"]
        verbose_name = "ユーザー"
        verbose_name_plural = "ユーザー"
        constraints = [
            models.UniqueConstraint(
                fields=["legacy_id"], condition=~models.Q(legacy_id=""), name="unique_legacy_user_id"
            ),
            models.UniqueConstraint(
                fields=["google_sub"], condition=~models.Q(google_sub=""), name="unique_google_workspace_sub"
            ),
        ]

    def save(self, *args, **kwargs):
        self.email = self.email.strip().lower()
        with transaction.atomic():
            if self.pk and (not self.is_active or self.deleted_at is not None):
                was_active_admin = AdminAllowlist.objects.filter(
                    user_id=self.pk,
                    active=True,
                    user__is_active=True,
                    user__deleted_at__isnull=True,
                ).exists()
                if was_active_admin:
                    _ensure_another_active_admin(exclude_user_id=self.pk, lock=True)
            super().save(*args, **kwargs)

    def clean(self):
        super().clean()
        if not self.pk or (self.is_active and self.deleted_at is None):
            return
        was_active_admin = AdminAllowlist.objects.filter(
            user_id=self.pk,
            active=True,
            user__is_active=True,
            user__deleted_at__isnull=True,
        ).exists()
        if was_active_admin:
            _ensure_another_active_admin(exclude_user_id=self.pk)

    @transaction.atomic
    def delete(self, *args, **kwargs):
        was_active_admin = AdminAllowlist.objects.filter(
            user_id=self.pk,
            active=True,
            user__is_active=True,
            user__deleted_at__isnull=True,
        ).exists()
        if was_active_admin:
            _ensure_another_active_admin(exclude_user_id=self.pk, lock=True)
        return super().delete(*args, **kwargs)

    @property
    def is_admin(self):
        return (
            self.is_active
            and self.deleted_at is None
            and AdminAllowlist.objects.filter(user_id=self.pk, active=True).exists()
        )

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

    def _account_session_auth_hash(self, secret):
        account_state = "|".join(
            (
                self.password,
                "password-change-required" if self.must_change_password else "password-current",
                "active" if self.is_active else "inactive",
                "deleted" if self.deleted_at is not None else "present",
                "attendance-enabled" if self.attendance_enabled else "attendance-disabled",
            )
        )
        return salted_hmac(
            "accounts.User.get_session_auth_hash",
            account_state,
            secret=secret,
            algorithm="sha256",
        ).hexdigest()

    def get_session_auth_hash(self):
        """Invalidate sessions when password or account access changes."""
        return self._account_session_auth_hash(settings.SECRET_KEY)

    def get_session_auth_fallback_hash(self):
        for fallback_secret in settings.SECRET_KEY_FALLBACKS:
            yield self._account_session_auth_hash(fallback_secret)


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

    @transaction.atomic
    def save(self, *args, **kwargs):
        current = None
        if self.pk:
            current = type(self).objects.filter(pk=self.pk).select_related("user").first()
        current_is_admin = bool(
            current and current.active and current.user.is_active and current.user.deleted_at is None
        )
        resulting_user_is_admin = self.user.is_active and self.user.deleted_at is None
        if current_is_admin and not (self.active and resulting_user_is_admin):
            _ensure_another_active_admin(exclude_allowlist_id=self.pk, lock=True)
        self.user.is_staff = self.active
        self.user.save(update_fields=["is_staff"])
        super().save(*args, **kwargs)

    def clean(self):
        super().clean()
        if not self.pk:
            return
        current = type(self).objects.filter(pk=self.pk).select_related("user").first()
        if not current:
            return
        current_is_admin = current.active and current.user.is_active and current.user.deleted_at is None
        resulting_user_is_admin = self.user.is_active and self.user.deleted_at is None
        if current_is_admin and not (self.active and resulting_user_is_admin):
            _ensure_another_active_admin(exclude_allowlist_id=self.pk)

    @transaction.atomic
    def delete(self, *args, **kwargs):
        if self.active and self.user.is_active and self.user.deleted_at is None:
            _ensure_another_active_admin(exclude_allowlist_id=self.pk, lock=True)
        self.user.is_staff = False
        self.user.save(update_fields=["is_staff"])
        return super().delete(*args, **kwargs)


class LoginThrottle(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    email_digest = models.CharField(max_length=64, unique=True)
    failures = models.PositiveSmallIntegerField(default=0)
    blocked_until = models.DateTimeField(null=True, blank=True)
    updated_at = models.DateTimeField(auto_now=True, db_index=True)

    class Meta:
        verbose_name = "ログイン試行制限"
        verbose_name_plural = "ログイン試行制限"

    def __str__(self):
        return f"{self.email_digest} ({self.failures}回)"
