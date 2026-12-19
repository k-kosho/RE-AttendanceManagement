import sys
from getpass import getpass

from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError
from django.core.management.base import BaseCommand, CommandError

from accounts.models import User


class Command(BaseCommand):
    help = "Set a user's one-time temporary password through hidden terminal input."

    def handle(self, *args, **options):
        if not sys.stdin.isatty():
            raise CommandError("初期パスワード設定は対話端末から実行してください")

        email = input("対象ユーザーのメールアドレス: ").strip().lower()
        user = User.objects.filter(
            email=email,
            is_active=True,
            deleted_at__isnull=True,
        ).first()
        if user is None:
            raise CommandError("有効なユーザーが見つかりません")
        if not user.attendance_enabled:
            raise CommandError("このアカウントはDjangoの初期パスワード設定対象ではありません")

        password = getpass("個別配布する一時パスワードを入力してください: ")
        confirmation = getpass("一時パスワードをもう一度入力してください: ")
        if password != confirmation:
            raise CommandError("入力したパスワードが一致しません")
        try:
            validate_password(password, user)
        except ValidationError as exc:
            raise CommandError("\n".join(exc.messages)) from exc

        user.set_password(password)
        user.must_change_password = True
        user.password_reset_required = False
        user.save(update_fields=["password", "must_change_password", "password_reset_required"])
        self.stdout.write(self.style.SUCCESS("初回ログイン用パスワードを設定しました"))
