from io import StringIO

from django.core.management import call_command
from django.test import TestCase

from accounts.models import AdminAllowlist, User


class BootstrapAdminCommandTests(TestCase):
    def test_creates_workspace_only_account_without_a_local_password(self):
        output = StringIO()

        call_command(
            "bootstrap_admin",
            "manager@example.invalid",
            name="初期管理者",
            stdout=output,
        )

        user = User.objects.get(email="manager@example.invalid")
        self.assertFalse(user.has_usable_password())
        self.assertFalse(user.attendance_enabled)
        self.assertTrue(AdminAllowlist.objects.get(user=user).active)
        self.assertNotIn(user.email, output.getvalue())
        self.assertIn("Google Workspace", output.getvalue())

    def test_adds_allowlist_to_dual_role_user_without_disabling_attendance_password(self):
        user = User.objects.create_user(
            email="dual-role@example.invalid",
            password="User-Only-Password-2026!",
            name="兼務利用者",
            attendance_enabled=True,
        )

        call_command("bootstrap_admin", user.email)

        user.refresh_from_db()
        self.assertTrue(user.has_usable_password())
        self.assertTrue(user.check_password("User-Only-Password-2026!"))
        self.assertTrue(user.attendance_enabled)
        self.assertTrue(AdminAllowlist.objects.get(user=user).active)
