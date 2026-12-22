import logging
import re

from django.conf import settings
from django.contrib.sessions.models import Session
from django.test import Client, TestCase, override_settings
from django.urls import reverse

from accounts.models import User
from config.logging import SafeLogFilter


@override_settings(
    SESSION_COOKIE_AGE=60 * 60 * 12,
    SESSION_COOKIE_HTTPONLY=True,
    SESSION_COOKIE_SAMESITE="Lax",
    SESSION_COOKIE_SECURE=True,
    CSRF_COOKIE_HTTPONLY=True,
    CSRF_COOKIE_SAMESITE="Lax",
    CSRF_COOKIE_SECURE=True,
)
class WebSecurityTests(TestCase):
    password = "a-strong-test-password"

    def setUp(self):
        self.user = User.objects.create_user(
            email="secure-user@example.com",
            password=self.password,
            name="セキュリティ確認用",
            must_change_password=False,
        )
        self.login_url = reverse("user_login")

    def test_csrf_protection_rejects_post_without_token(self):
        client = Client(enforce_csrf_checks=True)

        response = client.post(
            self.login_url,
            {"username": self.user.email, "password": self.password},
        )

        self.assertEqual(response.status_code, 403)
        self.assertFalse(Session.objects.exists())

    def test_csrf_and_session_cookies_have_secure_attributes(self):
        client = Client(enforce_csrf_checks=True)
        page = client.get(self.login_url, secure=True)
        csrf_cookie = page.cookies[settings.CSRF_COOKIE_NAME]
        self.assertTrue(csrf_cookie["httponly"])
        self.assertTrue(csrf_cookie["secure"])
        self.assertEqual(csrf_cookie["samesite"], "Lax")

        match = re.search(rb'name="csrfmiddlewaretoken" value="([^"]+)"', page.content)
        self.assertIsNotNone(match)
        assert match is not None
        token = match.group(1).decode()
        response = client.post(
            self.login_url,
            {
                "username": self.user.email,
                "password": self.password,
                "csrfmiddlewaretoken": token,
            },
            secure=True,
            HTTP_REFERER="https://testserver/login/",
        )

        self.assertEqual(response.status_code, 302)
        session_cookie = response.cookies[settings.SESSION_COOKIE_NAME]
        self.assertTrue(session_cookie["httponly"])
        self.assertTrue(session_cookie["secure"])
        self.assertEqual(session_cookie["samesite"], "Lax")
        self.assertEqual(int(session_cookie["max-age"]), settings.SESSION_COOKIE_AGE)
        self.assertTrue(Session.objects.filter(session_key=session_cookie.value).exists())

    def test_password_change_invalidates_existing_session_on_next_request(self):
        client = Client()
        login_response = client.post(
            self.login_url,
            {"username": self.user.email, "password": self.password},
        )
        session_key = login_response.cookies[settings.SESSION_COOKIE_NAME].value
        self.assertTrue(Session.objects.filter(session_key=session_key).exists())

        self.user.set_password("a-different-strong-test-password")
        self.user.save(update_fields=["password"])
        response = client.get(reverse("attendance_form"))

        self.assertEqual(response.status_code, 302)
        self.assertIn("/login/", response["Location"])
        self.assertFalse(Session.objects.filter(session_key=session_key).exists())

    def test_account_deactivation_denies_existing_session_on_next_request(self):
        client = Client()
        login_response = client.post(
            self.login_url,
            {"username": self.user.email, "password": self.password},
        )
        session_key = login_response.cookies[settings.SESSION_COOKIE_NAME].value
        self.assertTrue(Session.objects.filter(session_key=session_key).exists())

        self.user.is_active = False
        self.user.save(update_fields=["is_active"])
        response = client.get(reverse("attendance_form"))

        self.assertEqual(response.status_code, 302)
        self.assertIn("/login/", response["Location"])
        self.assertFalse(Session.objects.filter(session_key=session_key).exists())

    def test_log_filter_redacts_email_reset_url_and_query_parameters(self):
        record = logging.LogRecord(
            "security-test",
            logging.WARNING,
            __file__,
            1,
            "email=%s reset=%s query=%s",
            (
                "private.person@example.com",
                "https://example.invalid/password-reset/abc123/reset-token/",
                "https://example.invalid/action?session=private-value",
            ),
            None,
        )

        self.assertTrue(SafeLogFilter().filter(record))
        safe_message = record.getMessage()
        self.assertNotIn("private.person@example.com", safe_message)
        self.assertNotIn("abc123", safe_message)
        self.assertNotIn("reset-token", safe_message)
        self.assertNotIn("private-value", safe_message)
        self.assertIn("[redacted]", safe_message)
