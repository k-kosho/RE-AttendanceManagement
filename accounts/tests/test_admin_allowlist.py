from datetime import date

from django.core.exceptions import ValidationError
from django.test import TestCase
from django.urls import reverse

from accounts.models import AdminAllowlist, User
from accounts.tests.helpers import force_google_workspace_admin
from billing.models import Invoice, InvoicePeriod
from operations.models import AdminExecutionLog


class AdminAllowlistAuthorizationTests(TestCase):
    def create_user(self, email, *, attendance_enabled=True):
        return User.objects.create_user(
            email=email,
            password="test-only-password-123",
            name="テスト利用者",
            attendance_enabled=attendance_enabled,
            must_change_password=False,
        )

    def create_admin(self, email):
        user = self.create_user(email)
        allowlist = AdminAllowlist.objects.create(user=user, active=True)
        return user, allowlist

    def test_active_allowlisted_user_can_access_admin_views(self):
        admin_user, _ = self.create_admin("admin@example.com")
        force_google_workspace_admin(self.client, admin_user)

        self.assertEqual(self.client.get(reverse("management_dashboard")).status_code, 200)
        self.assertEqual(self.client.get("/management/db/").status_code, 200)

    def test_unlisted_and_inactive_allowlist_users_are_denied(self):
        ordinary_user = self.create_user("ordinary@example.com")
        inactive_admin = self.create_user("inactive-admin@example.com")
        AdminAllowlist.objects.create(user=inactive_admin, active=False)

        for user in (ordinary_user, inactive_admin):
            with self.subTest(email=user.email):
                self.client.force_login(user)
                response = self.client.get(reverse("management_dashboard"))
                self.assertRedirects(response, reverse("admin_login"), fetch_redirect_response=False)

    def test_non_admin_cannot_edit_admin_allowlist(self):
        ordinary_user = self.create_user("ordinary@example.com")
        target, allowlist = self.create_admin("target@example.com")
        self.client.force_login(ordinary_user)
        change_url = reverse(
            "management_admin:accounts_adminallowlist_change",
            args=[allowlist.pk],
        )

        response = self.client.post(
            change_url,
            {"user": str(target.pk), "memo": "", "_save": "Save"},
        )

        self.assertEqual(response.status_code, 302)
        allowlist.refresh_from_db()
        self.assertTrue(allowlist.active)
        self.assertFalse(AdminExecutionLog.objects.exists())

    def test_allowlist_revocation_blocks_existing_admin_session_but_keeps_attendance_access(self):
        admin_user, allowlist = self.create_admin("admin@example.com")
        self.create_admin("backup-admin@example.com")
        ordinary_user = self.create_user("ordinary@example.com")
        invoice_period = InvoicePeriod.objects.create(period=date(2026, 11, 1))
        invoice = Invoice.objects.create(
            user=ordinary_user,
            invoice_period=invoice_period,
            sequence=1,
            pdf=b"synthetic-pdf",
        )
        force_google_workspace_admin(self.client, admin_user)

        self.assertEqual(self.client.get(reverse("management_dashboard")).status_code, 200)
        self.assertEqual(self.client.get(reverse("invoice_download", args=[invoice.pk])).status_code, 200)

        allowlist.active = False
        allowlist.save()

        self.assertRedirects(
            self.client.get(reverse("management_dashboard")),
            reverse("admin_login"),
            fetch_redirect_response=False,
        )
        self.assertEqual(self.client.get(reverse("invoice_download", args=[invoice.pk])).status_code, 404)
        self.assertEqual(self.client.get(reverse("attendance_form")).status_code, 200)

    def test_last_active_admin_cannot_disable_or_delete_own_allowlist(self):
        admin_user, allowlist = self.create_admin("admin@example.com")
        force_google_workspace_admin(self.client, admin_user)
        change_url = reverse(
            "management_admin:accounts_adminallowlist_change",
            args=[allowlist.pk],
        )

        response = self.client.post(
            change_url,
            {"user": str(admin_user.pk), "memo": "", "_save": "Save"},
        )
        allowlist.refresh_from_db()
        self.assertEqual(response.status_code, 200)
        self.assertTrue(allowlist.active)
        self.assertContains(response, "最後の有効な管理者は無効化・削除できません")

        delete_url = reverse(
            "management_admin:accounts_adminallowlist_delete",
            args=[allowlist.pk],
        )
        self.assertEqual(self.client.post(delete_url).status_code, 403)
        self.assertTrue(AdminAllowlist.objects.filter(pk=allowlist.pk).exists())

        admin_user.is_active = False
        with self.assertRaises(ValidationError):
            admin_user.save()
        admin_user.refresh_from_db()
        self.assertTrue(admin_user.is_active)

    def test_allowlist_changes_are_written_to_admin_execution_log(self):
        operator, _ = self.create_admin("operator@example.com")
        target, target_allowlist = self.create_admin("target@example.com")
        force_google_workspace_admin(self.client, operator)
        change_url = reverse(
            "management_admin:accounts_adminallowlist_change",
            args=[target_allowlist.pk],
        )

        response = self.client.post(
            change_url,
            {"user": str(target.pk), "memo": "", "_save": "Save"},
        )

        self.assertEqual(response.status_code, 302)
        target_allowlist.refresh_from_db()
        self.assertFalse(target_allowlist.active)
        log = AdminExecutionLog.objects.get(action="管理者許可リスト変更")
        self.assertEqual(log.operator, operator)
        self.assertIn(f"user_id={target.pk}", log.message)
        self.assertNotIn(target.email, log.message)
