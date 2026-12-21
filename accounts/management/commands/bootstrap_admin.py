from django.core.management.base import BaseCommand, CommandError

from accounts.models import AdminAllowlist, User


class Command(BaseCommand):
    help = "Create or enable the first Google Workspace management account."

    def add_arguments(self, parser):
        parser.add_argument("email")
        parser.add_argument("--name", default="システム管理者")

    def handle(self, *args, **options):
        email = options["email"].strip().lower()
        user = User.objects.filter(email=email).first()
        if user is None:
            user = User.objects.create_user(
                email=email,
                password=None,
                name=options["name"],
                attendance_enabled=False,
            )
        elif not user.is_active or user.deleted_at is not None:
            raise CommandError("有効なアカウントのみ管理者へ登録できます")
        elif not user.attendance_enabled:
            # Workspace-only administrators do not get a local Django password.
            user.set_unusable_password()
            user.password_reset_required = False
            user.save(update_fields=["password", "password_reset_required"])

        AdminAllowlist.objects.update_or_create(
            user=user,
            defaults={"active": True, "memo": "初期セットアップ"},
        )
        self.stdout.write(self.style.SUCCESS("Google Workspace管理者を有効にしました"))
