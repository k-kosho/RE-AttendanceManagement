from django.core.management.base import BaseCommand, CommandError
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError

from accounts.models import AdminAllowlist, User


class Command(BaseCommand):
    help = "Create or enable the first management account. Provide the password through a prompt."

    def add_arguments(self, parser):
        parser.add_argument("email")
        parser.add_argument("--name", default="システム管理者")

    def handle(self, *args, **options):
        email = options["email"].strip().lower()
        user = User.objects.filter(email=email).first()
        if user is None:
            password = self.stdin.readline().rstrip("\n") if not self.stdin.isatty() else None
            if password is None:
                from getpass import getpass
                password = getpass("初期パスワード (12文字以上): ")
            if len(password) < 12:
                raise CommandError("パスワードは12文字以上にしてください")
            candidate = User(email=email, full_name=options["name"])
            try:
                validate_password(password, candidate)
            except ValidationError as exc:
                raise CommandError("\n".join(exc.messages)) from exc
            user = User.objects.create_user(email=email, password=password, full_name=options["name"], attendance_enabled=False)
        allowlist, _ = AdminAllowlist.objects.update_or_create(user=user, defaults={"active": True, "memo": "初期セットアップ"})
        self.stdout.write(self.style.SUCCESS(f"管理者を有効にしました: {allowlist.user.email}"))
