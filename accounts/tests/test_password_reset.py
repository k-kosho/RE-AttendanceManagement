from datetime import datetime, timedelta
import re
from unittest.mock import patch

from django.conf import settings
from django.contrib.auth.tokens import PasswordResetTokenGenerator, default_token_generator
from django.core import mail
from django.test import Client, TestCase, override_settings
from django.urls import reverse
from django.utils.encoding import force_bytes
from django.utils.http import urlsafe_base64_encode

from accounts.models import AdminAllowlist, User
from accounts.tests.helpers import force_google_workspace_admin
from operations.models import AdminExecutionLog


@override_settings(
    EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend",
    PASSWORD_RESET_EMAIL_ENABLED=True,
    PASSWORD_RESET_TIMEOUT=60 * 60 * 24,
    DEFAULT_FROM_EMAIL="noreply@example.invalid",
)
class PasswordResetEmailTests(TestCase):
    password = "Existing-Password-For-Test-2026!"
    replacement = "New-Reset-Password-For-Test-2026!"

    def setUp(self):
        self.user = User.objects.create_user(
            email="reset-user@example.invalid",
            password=self.password,
            name="リセット試験ユーザー",
            must_change_password=True,
            password_reset_required=True,
        )

    def token_url(self, token=None):
        uid = urlsafe_base64_encode(force_bytes(self.user.pk))
        token = token or default_token_generator.make_token(self.user)
        return reverse("password_reset_confirm", kwargs={"uidb64": uid, "token": token})

    def test_existing_account_gets_expiring_reset_email_and_can_set_password(self):
        old_session_client = Client()
        old_session_client.force_login(self.user)

        response = self.client.post(
            reverse("password_reset"), {"email": f"  {self.user.email.upper()}  "}
        )

        self.assertRedirects(
            response,
            reverse("password_reset_done"),
            fetch_redirect_response=False,
        )
        self.assertEqual(len(mail.outbox), 1)
        self.assertIn("24時間以内", mail.outbox[0].body)
        self.assertIn("password-reset/", mail.outbox[0].body)

        token_path = re.search(
            r"/password-reset/([^/]+)/([^/\s]+)", mail.outbox[0].body
        )
        self.assertIsNotNone(token_path)
        token_url = f"/password-reset/{token_path.group(1)}/{token_path.group(2)}"
        confirm = self.client.get(token_url, follow=True)
        self.assertTrue(confirm.context["validlink"])
        password_form_url = confirm.request["PATH_INFO"]
        response = self.client.post(
            password_form_url,
            {"new_password1": self.replacement, "new_password2": self.replacement},
        )
        self.assertRedirects(
            response,
            reverse("password_reset_complete"),
            fetch_redirect_response=False,
        )

        self.user.refresh_from_db()
        self.assertTrue(self.user.check_password(self.replacement))
        self.assertFalse(self.user.password_reset_required)
        self.assertFalse(self.user.must_change_password)
        stale_session_response = old_session_client.get(reverse("attendance_form"))
        self.assertIn("/login/", stale_session_response["Location"])

        # A different browser has no token-reuse session and cannot use the
        # original link a second time after the password hash has changed.
        second_use = Client().get(token_url, follow=True)
        self.assertEqual(second_use.status_code, 200)
        self.assertFalse(second_use.context["validlink"])

    def test_unknown_and_known_addresses_have_identical_public_response(self):
        User.objects.create_user(
            email="inactive-reset@example.invalid",
            password=self.password,
            name="無効なリセット対象",
            is_active=False,
        )
        known = self.client.post(
            reverse("password_reset"), {"email": self.user.email}, follow=True
        )
        known_body = known.content
        self.assertEqual(len(mail.outbox), 1)
        mail.outbox.clear()

        inactive = self.client.post(
            reverse("password_reset"),
            {"email": "inactive-reset@example.invalid"},
            follow=True,
        )
        unknown = self.client.post(
            reverse("password_reset"),
            {"email": "nobody@example.invalid"},
            follow=True,
        )

        self.assertEqual(inactive.content, known_body)
        self.assertEqual(unknown.redirect_chain, known.redirect_chain)
        self.assertEqual(unknown.content, known_body)
        self.assertEqual(mail.outbox, [])

    def test_invalid_and_expired_tokens_show_generic_recovery_instructions(self):
        invalid = self.client.get(self.token_url("invalid-token"))
        self.assertFalse(invalid.context["validlink"])
        self.assertContains(invalid, "リンクが無効か、有効期限が切れています")

        token = default_token_generator.make_token(self.user)
        expired_at = datetime.now() + timedelta(seconds=settings.PASSWORD_RESET_TIMEOUT + 1)
        with patch.object(PasswordResetTokenGenerator, "_now", return_value=expired_at):
            expired = self.client.get(self.token_url(token))

        self.assertFalse(expired.context["validlink"])
        self.assertContains(expired, "再設定を申請する")

    def test_password_policy_rejects_numeric_only_value(self):
        token_url = self.token_url()
        confirm = self.client.get(token_url, follow=True)
        password_form_url = confirm.request["PATH_INFO"]

        response = self.client.post(
            password_form_url,
            {"new_password1": "123456789012", "new_password2": "123456789012"},
        )

        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.context["form"].errors)
        self.assertTrue(self.user.check_password(self.password))


@override_settings(
    PASSWORD_RESET_EMAIL_ENABLED=False,
    EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend",
)
class PasswordResetWithoutMailTests(TestCase):
    def test_known_and_unknown_addresses_get_same_success_response_without_sending(self):
        User.objects.create_user(
            email="offline-reset@example.invalid",
            password="Existing-Password-For-Test-2026!",
            name="メール無効テスト",
        )

        known = self.client.post(
            reverse("password_reset"),
            {"email": "offline-reset@example.invalid"},
            follow=True,
        )
        unknown = self.client.post(
            reverse("password_reset"),
            {"email": "unknown@example.invalid"},
            follow=True,
        )

        self.assertEqual(known.redirect_chain, unknown.redirect_chain)
        self.assertEqual(known.content, unknown.content)
        self.assertEqual(mail.outbox, [])


class AdminManagedPasswordResetTests(TestCase):
    temporary_password = "Operator-Temporary-Password-2026!"

    def setUp(self):
        self.operator = User.objects.create_user(
            email="operator@example.invalid",
            password="Operator-Existing-Password-2026!",
            name="管理者テスト",
            must_change_password=False,
        )
        AdminAllowlist.objects.create(user=self.operator, active=True)
        self.target = User.objects.create_user(
            email="target@example.invalid",
            password="Target-Existing-Password-2026!",
            name="対象ユーザー",
            must_change_password=False,
        )
        self.admin_client = Client()
        force_google_workspace_admin(self.admin_client, self.operator)
        self.reset_url = reverse(
            "management_admin:accounts_user_reset_password",
            args=[self.target.pk],
        )

    def test_admin_reset_records_identity_check_without_logging_password(self):
        target_client = Client()
        target_client.force_login(self.target)

        change_page = self.admin_client.get(
            reverse("management_admin:accounts_user_change", args=[self.target.pk])
        )
        self.assertContains(change_page, self.reset_url)

        response = self.admin_client.post(
            self.reset_url,
            {
                "verification_method": "in_person",
                "identity_verified": "on",
                "password1": self.temporary_password,
                "password2": self.temporary_password,
            },
        )

        self.assertRedirects(
            response,
            reverse("management_admin:accounts_user_change", args=[self.target.pk]),
            fetch_redirect_response=False,
        )
        self.assertIn("no-store", response["Cache-Control"])
        self.target.refresh_from_db()
        self.assertTrue(self.target.check_password(self.temporary_password))
        self.assertTrue(self.target.must_change_password)
        self.assertFalse(self.target.password_reset_required)

        audit = AdminExecutionLog.objects.get(action="利用者パスワード初期化")
        self.assertEqual(audit.operator, self.operator)
        self.assertEqual(audit.status, AdminExecutionLog.Status.SUCCESS)
        self.assertIn(f"target_user_id={self.target.pk}", audit.message)
        self.assertIn("identity_verified=true", audit.message)
        self.assertIn("verification_method=in_person", audit.message)
        self.assertNotIn(self.target.email, audit.message)
        self.assertNotIn(self.temporary_password, audit.message)

        stale_session = target_client.get(reverse("attendance_form"))
        self.assertIn("/login/", stale_session["Location"])
        target_client.post(
            reverse("user_login"),
            {"username": self.target.email, "password": self.temporary_password},
        )
        forced_change = target_client.get(reverse("attendance_form"))
        self.assertEqual(
            forced_change["Location"], reverse("initial_password_change")
        )

    def test_admin_reset_requires_identity_confirmation_and_password_policy(self):
        invalid = self.admin_client.post(
            self.reset_url,
            {
                "verification_method": "approved_secondary",
                "password1": self.temporary_password,
                "password2": self.temporary_password,
            },
        )
        self.assertEqual(invalid.status_code, 200)
        self.assertFalse(AdminExecutionLog.objects.exists())

        weak = self.admin_client.post(
            self.reset_url,
            {
                "verification_method": "approved_secondary",
                "identity_verified": "on",
                "password1": "123456789012",
                "password2": "123456789012",
            },
        )
        self.assertEqual(weak.status_code, 200)
        self.assertTrue(weak.context["form"].errors)
        self.assertFalse(AdminExecutionLog.objects.exists())
        self.target.refresh_from_db()
        self.assertFalse(self.target.check_password("123456789012"))

    def test_workspace_only_admin_cannot_be_given_a_local_temporary_password(self):
        workspace_admin = User.objects.create_user(
            email="workspace-admin@example.invalid",
            password=None,
            name="Workspace専用管理者",
            attendance_enabled=False,
            must_change_password=False,
        )
        AdminAllowlist.objects.create(user=workspace_admin, active=True)
        response = self.admin_client.get(
            reverse(
                "management_admin:accounts_user_reset_password",
                args=[workspace_admin.pk],
            )
        )
        self.assertEqual(response.status_code, 404)

    def test_operator_cannot_reset_their_own_password_through_admin_flow(self):
        response = self.admin_client.get(
            reverse(
                "management_admin:accounts_user_reset_password",
                args=[self.operator.pk],
            )
        )
        self.assertEqual(response.status_code, 403)
        self.assertFalse(AdminExecutionLog.objects.exists())
