from datetime import timedelta

from django.conf import settings
from django.contrib.auth.hashers import identify_hasher
from django.contrib.sessions.models import Session
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from accounts.models import LoginThrottle, User


class UserAuthenticationTests(TestCase):
    password = "a-strong-test-password"

    def setUp(self):
        self.user = User.objects.create_user(
            email="intern@example.com",
            password=self.password,
            name="テスト利用者",
            must_change_password=False,
        )
        self.login_url = reverse("user_login")

    def login(self, *, email="intern@example.com", password=None):
        return self.client.post(
            self.login_url,
            {"username": email, "password": password or self.password},
        )

    def error_message(self, response):
        return str(response.context["form"].non_field_errors()[0])

    def test_password_is_stored_with_django_adaptive_hasher(self):
        self.assertNotEqual(self.user.password, self.password)
        self.assertEqual(identify_hasher(self.user.password).algorithm, "pbkdf2_sha256")
        self.assertTrue(self.user.check_password(self.password))

    @override_settings(SESSION_COOKIE_SECURE=True)
    def test_normalized_email_authenticates_and_creates_secure_database_session(self):
        response = self.login(email="  INTERN@EXAMPLE.COM  ")

        self.assertRedirects(response, reverse("attendance_form"), fetch_redirect_response=False)
        session_cookie = response.cookies[settings.SESSION_COOKIE_NAME]
        self.assertTrue(session_cookie["httponly"])
        self.assertTrue(session_cookie["secure"])
        self.assertEqual(session_cookie["samesite"], "Lax")

        session_key = session_cookie.value
        session = Session.objects.get(session_key=session_key).get_decoded()
        self.assertEqual(session.get("_auth_user_id"), str(self.user.pk))
        self.assertNotIn(self.password, response.content.decode())

    def test_wrong_password_and_unknown_account_have_same_generic_message(self):
        wrong_password = self.login(password="incorrect-test-password")
        unknown_user = self.login(email="unknown@example.com")

        self.assertEqual(self.error_message(wrong_password), self.error_message(unknown_user))
        self.assertEqual(
            self.error_message(wrong_password),
            "メールアドレスまたはパスワードを確認してください",
        )
        self.assertNotIn("_auth_user_id", self.client.session)

    def test_inactive_deleted_and_attendance_disabled_accounts_are_denied_generically(self):
        inactive = User.objects.create_user(
            email="inactive@example.com",
            password=self.password,
            name="無効アカウント",
            is_active=False,
            must_change_password=False,
        )
        deleted = User.objects.create_user(
            email="deleted@example.com",
            password=self.password,
            name="削除済みアカウント",
            deleted_at=timezone.now(),
            must_change_password=False,
        )
        admin_only = User.objects.create_user(
            email="admin-only@example.com",
            password=self.password,
            name="管理者専用アカウント",
            attendance_enabled=False,
            must_change_password=False,
        )

        responses = [
            self.login(email=inactive.email),
            self.login(email=deleted.email),
            self.login(email=admin_only.email),
        ]

        self.assertEqual(
            [self.error_message(response) for response in responses],
            ["メールアドレスまたはパスワードを確認してください"] * 3,
        )
        self.assertNotIn("_auth_user_id", self.client.session)

    def test_logout_invalidates_database_session(self):
        login_response = self.login()
        session_key = login_response.cookies[settings.SESSION_COOKIE_NAME].value
        self.assertTrue(Session.objects.filter(session_key=session_key).exists())

        response = self.client.post(reverse("logout"))

        self.assertRedirects(response, self.login_url, fetch_redirect_response=False)
        self.assertFalse(Session.objects.filter(session_key=session_key).exists())
        self.assertNotIn("_auth_user_id", self.client.session)

    def test_five_password_failures_apply_temporary_email_throttle(self):
        for _ in range(5):
            self.login(password="incorrect-test-password")

        throttle = LoginThrottle.objects.get()
        self.assertEqual(throttle.failures, 5)
        blocked_until = throttle.blocked_until
        self.assertIsNotNone(blocked_until)
        assert blocked_until is not None
        self.assertGreater(blocked_until, timezone.now())
        self.assertLessEqual(blocked_until, timezone.now() + timedelta(minutes=15, seconds=1))

        blocked = self.login()
        self.assertContains(blocked, "ログイン試行が多いため")
        self.assertNotIn("_auth_user_id", self.client.session)
