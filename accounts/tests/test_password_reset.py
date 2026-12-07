from datetime import timedelta
from unittest.mock import patch

from django.conf import settings
from django.contrib.auth.tokens import PasswordResetTokenGenerator, default_token_generator
from django.core import mail
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone
from django.utils.encoding import force_bytes
from django.utils.http import urlsafe_base64_encode

from accounts.models import User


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
        old_session_client = self.client_class()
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

        token_url = self.token_url()
        confirm = self.client.get(token_url)
        self.assertTrue(confirm.context["validlink"])
        response = self.client.post(
            token_url,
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
        second_use = self.client_class().get(token_url)
        self.assertFalse(second_use.context["validlink"])

    def test_unknown_and_known_addresses_have_identical_public_response(self):
        known = self.client.post(
            reverse("password_reset"), {"email": self.user.email}, follow=True
        )
        known_body = known.content
        self.assertEqual(len(mail.outbox), 1)
        mail.outbox.clear()

        unknown = self.client.post(
            reverse("password_reset"),
            {"email": "nobody@example.invalid"},
            follow=True,
        )

        self.assertEqual(unknown.redirect_chain, known.redirect_chain)
        self.assertEqual(unknown.content, known_body)
        self.assertEqual(mail.outbox, [])

    def test_invalid_and_expired_tokens_show_generic_recovery_instructions(self):
        invalid = self.client.get(self.token_url("invalid-token"))
        self.assertFalse(invalid.context["validlink"])
        self.assertContains(invalid, "リンクが無効か、有効期限が切れています")

        token = default_token_generator.make_token(self.user)
        expired_at = timezone.now() + timedelta(seconds=settings.PASSWORD_RESET_TIMEOUT + 1)
        with patch.object(PasswordResetTokenGenerator, "_now", return_value=expired_at):
            expired = self.client.get(self.token_url(token))

        self.assertFalse(expired.context["validlink"])
        self.assertContains(expired, "再設定を申請する")

    def test_password_policy_rejects_numeric_only_value(self):
        token_url = self.token_url()
        self.client.get(token_url)

        response = self.client.post(
            token_url,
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
