from types import SimpleNamespace
from typing import Any
from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit

from django.contrib.auth import SESSION_KEY
from django.test import TestCase, override_settings
from django.urls import reverse

from accounts.google_workspace import ADMIN_AUTH_SESSION_KEY
from accounts.models import AdminAllowlist, User
from accounts.tests.helpers import force_google_workspace_admin

GOOGLE_SETTINGS = {
    "GOOGLE_WORKSPACE_LOGIN_ENABLED": True,
    "GOOGLE_WORKSPACE_CLIENT_ID": "test-client-id.apps.googleusercontent.com",
    "GOOGLE_WORKSPACE_CLIENT_SECRET": "test-client-secret",
    "GOOGLE_WORKSPACE_REDIRECT_URI": "http://testserver/management/login/google/callback/",
    "GOOGLE_WORKSPACE_HOSTED_DOMAINS": ("example.invalid",),
}


class FakeGoogleFlow:
    code_verifier = "test-code-verifier-with-sufficient-length-for-pkce-1234567890"

    def __init__(self):
        self.credentials = SimpleNamespace(id_token="synthetic-id-token")
        self.fetch_token_args: dict[str, Any] | None = None

    def authorization_url(self, **kwargs):
        self.authorization_parameters = kwargs
        return "https://accounts.google.com/o/oauth2/v2/auth?state=synthetic-state", "synthetic-state"

    def fetch_token(self, **kwargs):
        self.fetch_token_args = kwargs


@override_settings(**GOOGLE_SETTINGS)
class GoogleWorkspaceLoginTests(TestCase):
    def create_admin(
        self,
        email="manager@example.invalid",
        *,
        password=None,
        attendance_enabled=False,
        must_change_password=False,
    ):
        user = User.objects.create_user(
            email=email,
            password=password,
            name="Workspace管理者",
            attendance_enabled=attendance_enabled,
            must_change_password=must_change_password,
        )
        AdminAllowlist.objects.create(user=user, active=True)
        return user

    def start_login(self, *, next_url=None):
        url = reverse("google_workspace_login")
        if next_url:
            url = f"{url}?next={next_url}"
        return self.client.get(url)

    def callback(self, *, state="synthetic-state"):
        return self.client.get(
            reverse("google_workspace_callback"),
            {"code": "synthetic-one-time-code", "state": state},
        )

    def test_real_google_flow_requests_minimal_identity_scopes_and_pkce(self):
        from accounts.google_workspace import build_google_flow

        flow = build_google_flow(autogenerate_code_verifier=True)
        url, state = flow.authorization_url(
            access_type="online",
            prompt="select_account",
            nonce="synthetic-nonce",
            hd="example.invalid",
        )
        parameters = parse_qs(urlsplit(url).query)

        self.assertEqual(parameters["scope"], ["openid email profile"])
        self.assertEqual(parameters["code_challenge_method"], ["S256"])
        self.assertTrue(parameters["code_challenge"])
        self.assertEqual(parameters["state"], [state])
        self.assertEqual(parameters["nonce"], ["synthetic-nonce"])
        self.assertNotIn(GOOGLE_SETTINGS["GOOGLE_WORKSPACE_CLIENT_SECRET"], url)

    def test_management_login_offers_google_only_and_no_local_password_form(self):
        response = self.client.get(reverse("admin_login"))

        self.assertContains(response, "Google Workspaceでログイン")
        self.assertNotContains(response, "password")
        self.assertNotContains(response, reverse("password_reset"))
        self.assertEqual(self.client.post(reverse("admin_login")).status_code, 405)

    @override_settings(GOOGLE_WORKSPACE_LOGIN_ENABLED=False)
    def test_local_login_page_shows_not_configured_and_provider_start_fails_closed(self):
        response = self.client.get(reverse("admin_login"))
        self.assertContains(response, "設定が完了していません")
        self.assertEqual(self.client.get(reverse("google_workspace_login")).status_code, 503)

    @patch("accounts.views.build_google_flow")
    def test_start_creates_state_nonce_pkce_and_saves_safe_next_path(self, build_flow):
        flow = FakeGoogleFlow()
        build_flow.return_value = flow

        response = self.start_login(next_url="/management/operations/")

        self.assertEqual(response.status_code, 302)
        self.assertTrue(response["Location"].startswith("https://accounts.google.com/"))
        self.assertEqual(flow.authorization_parameters["prompt"], "select_account")
        self.assertEqual(flow.authorization_parameters["access_type"], "online")
        self.assertTrue(flow.authorization_parameters["nonce"])
        self.assertEqual(self.client.session["accounts.google_workspace_state"], "synthetic-state")
        self.assertEqual(self.client.session["accounts.google_workspace_code_verifier"], flow.code_verifier)
        self.assertEqual(self.client.session["accounts.google_workspace_next"], "/management/operations/")
        self.assertNotIn(GOOGLE_SETTINGS["GOOGLE_WORKSPACE_CLIENT_SECRET"], response["Location"])

    @patch("accounts.views.verify_google_identity")
    @patch("accounts.views.build_google_flow")
    def test_verified_allowlisted_user_is_linked_and_logged_in(self, build_flow, verify_identity):
        user = self.create_admin()
        flow = FakeGoogleFlow()
        build_flow.return_value = flow
        verify_identity.return_value = {"subject": "google-subject-123", "email": user.email}
        self.start_login(next_url="/management/operations/")

        response = self.callback()

        self.assertRedirects(response, "/management/operations/", fetch_redirect_response=False)
        assert flow.fetch_token_args is not None
        self.assertEqual(flow.fetch_token_args["timeout"], 10)
        self.assertIn("code=synthetic-one-time-code", flow.fetch_token_args["authorization_response"])
        user.refresh_from_db()
        self.assertEqual(user.google_sub, "google-subject-123")
        self.assertEqual(self.client.session.get(SESSION_KEY), str(user.pk))
        self.assertEqual(self.client.session.get(ADMIN_AUTH_SESSION_KEY), "google_workspace")
        self.assertEqual(self.client.get(reverse("management_dashboard")).status_code, 200)

    @patch("accounts.views.verify_google_identity")
    @patch("accounts.views.build_google_flow")
    def test_unlisted_workspace_user_is_denied_without_account_creation(self, build_flow, verify_identity):
        build_flow.return_value = FakeGoogleFlow()
        verify_identity.return_value = {
            "subject": "google-unlisted-subject",
            "email": "not-allowed@example.invalid",
        }
        self.start_login()

        response = self.callback()

        self.assertRedirects(response, "/management/login/?error=1", fetch_redirect_response=False)
        self.assertContains(self.client.get(response["Location"]), "ログインを確認できませんでした")
        self.assertFalse(User.objects.filter(email="not-allowed@example.invalid").exists())
        self.assertNotIn(SESSION_KEY, self.client.session)

    @patch("accounts.views.build_google_flow")
    def test_callback_state_mismatch_is_rejected_before_code_exchange(self, build_flow):
        flow = FakeGoogleFlow()
        build_flow.return_value = flow
        self.start_login()

        response = self.callback(state="attacker-state")

        self.assertRedirects(response, "/management/login/?error=1", fetch_redirect_response=False)
        build_flow.assert_called_once_with(autogenerate_code_verifier=True)
        self.assertIsNone(flow.fetch_token_args)

    def test_local_password_login_for_dual_role_account_does_not_grant_admin_access(self):
        user = self.create_admin(
            email="dual-role@example.invalid",
            password="Local-Test-Password-2026!",
            attendance_enabled=True,
            must_change_password=False,
        )
        force_google_workspace_admin(self.client, user)

        response = self.client.post(
            reverse("user_login"),
            {"username": user.email, "password": "Local-Test-Password-2026!"},
        )

        self.assertRedirects(response, reverse("attendance_form"), fetch_redirect_response=False)
        self.assertNotIn(ADMIN_AUTH_SESSION_KEY, self.client.session)
        self.assertRedirects(
            self.client.get(reverse("management_dashboard")),
            reverse("admin_login"),
            fetch_redirect_response=False,
        )
        self.assertEqual(self.client.get(reverse("attendance_form")).status_code, 200)

    def test_existing_google_subject_binding_cannot_be_reassigned_by_matching_email(self):
        from accounts.google_workspace import get_or_link_allowlisted_admin

        user = self.create_admin()
        user.google_sub = "original-google-subject"
        user.save(update_fields=["google_sub"])

        result = get_or_link_allowlisted_admin(
            subject="different-google-subject",
            email=user.email,
        )

        self.assertIsNone(result)
        user.refresh_from_db()
        self.assertEqual(user.google_sub, "original-google-subject")


@override_settings(**GOOGLE_SETTINGS)
class GoogleWorkspaceIdentityValidationTests(TestCase):
    @patch("accounts.google_workspace.id_token.verify_oauth2_token")
    def test_token_audience_nonce_email_verification_and_workspace_domain_are_checked(self, verify_token):
        from accounts.google_workspace import GoogleWorkspaceAuthError, verify_google_identity

        claims = {
            "sub": "google-subject-456",
            "email": "manager@example.invalid",
            "email_verified": True,
            "hd": "example.invalid",
            "nonce": "expected-nonce",
        }
        verify_token.return_value = claims
        self.assertEqual(
            verify_google_identity("synthetic-id-token", expected_nonce="expected-nonce"),
            {"subject": "google-subject-456", "email": "manager@example.invalid"},
        )
        self.assertEqual(
            verify_token.call_args.kwargs["audience"],
            GOOGLE_SETTINGS["GOOGLE_WORKSPACE_CLIENT_ID"],
        )

        for invalid_claims, nonce in (
            ({**claims, "email_verified": False}, "expected-nonce"),
            ({**claims, "hd": "outside.invalid"}, "expected-nonce"),
            (claims, "different-nonce"),
        ):
            with self.subTest(nonce=nonce, claims=invalid_claims):
                verify_token.return_value = invalid_claims
                with self.assertRaises(GoogleWorkspaceAuthError):
                    verify_google_identity("synthetic-id-token", expected_nonce=nonce)
