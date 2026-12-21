from django.contrib.auth.base_user import BaseUserManager


class UserManager(BaseUserManager):
    use_in_migrations = True

    def _create_user(self, email, password, **extra_fields):
        if not email:
            raise ValueError("メールアドレスは必須です")
        email = self.normalize_email(email).strip().lower()
        user = self.model(email=email, **extra_fields)
        user.set_password(password)
        user.save(using=self._db)
        return user

    def create_user(self, email, password=None, **extra_fields):
        extra_fields.setdefault("is_staff", False)
        extra_fields.setdefault("is_superuser", False)
        extra_fields.setdefault(
            "must_change_password", extra_fields.get("attendance_enabled", True)
        )
        return self._create_user(email, password, **extra_fields)

    def create_superuser(self, email, password, **extra_fields):
        extra_fields.setdefault("is_staff", True)
        extra_fields.setdefault("is_superuser", True)
        extra_fields.setdefault("attendance_enabled", False)
        extra_fields.setdefault("must_change_password", False)
        if not extra_fields["is_staff"] or not extra_fields["is_superuser"]:
            raise ValueError("スーパーユーザーにはis_staff/is_superuserが必要です")
        return self._create_user(email, password, **extra_fields)
